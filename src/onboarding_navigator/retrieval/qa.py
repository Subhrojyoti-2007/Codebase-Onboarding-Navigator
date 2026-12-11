"""'Where is X Handled?' Hybrid GraphRAG Q&A Engine with 1-2 Hop Graph Expansion & Citation Verification."""

from __future__ import annotations

import re
from typing import Any

import networkx as nx

from onboarding_navigator.models import (
    AskResponse,
    Citation,
    GraphExpansionNode,
    QueryDecomposition,
    SearchHit,
)
from onboarding_navigator.providers.llm import LLMClient
from onboarding_navigator.retrieval.architecture_map import build_github_permalink
from onboarding_navigator.retrieval.search import HybridSearchService
from onboarding_navigator.storage.graph_store import GraphStore
from onboarding_navigator.storage.job_store import JobStore

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|/[\w\-./:{}$]+")
_CITATION_RE = re.compile(r"([A-Za-z0-9_.\-/]+\.[A-Za-z0-9]+):(\d+)(?:-(\d+))?")

_STOPWORDS = {
    "where", "is", "are", "was", "were", "the", "in", "of", "to", "and", "or",
    "for", "how", "what", "which", "does", "do", "a", "an", "on", "with", "by",
    "from", "handled", "enforced", "validated", "implemented", "used", "called",
}

_SYNONYM_EXPANSIONS: dict[str, list[str]] = {
    "rate": ["rateLimit", "throttle", "429", "limiter", "middleware"],
    "limit": ["rateLimit", "limiter", "429", "quota"],
    "api": ["route", "endpoint", "header", "x-api-key", "middleware"],
    "key": ["apiKey", "secret", "token", "header"],
    "auth": ["jwt", "session", "verify", "middleware", "token", "oauth"],
    "stripe": ["webhook", "signature", "billing", "STRIPE_WEBHOOK_SECRET"],
    "webhook": ["signature", "secret", "post", "verify"],
    "database": ["model", "table", "query", "schema", "session"],
    "db": ["model", "table", "query", "sql"],
    "error": ["exception", "catch", "status", "400", "401", "429", "500"],
}


def decompose_query(raw_query: str) -> QueryDecomposition:
    """Extract technical keywords, expand domain synonyms, and classify intent."""
    low = raw_query.lower()
    if any(p in low for p in ("trace", "flow", "how does", "end-to-end", "sequence", "lifecycle", "pass through")):
        intent = "trace_flow"
    elif any(p in low for p in ("architecture", "overview", "domains", "subsystems", "modules")):
        intent = "explain_architecture"
    else:
        intent = "locate_logic"

    keywords: list[str] = []
    expanded: list[str] = []
    for m in _TOKEN_RE.finditer(raw_query):
        tok = m.group(0)
        if tok.lower() in _STOPWORDS:
            continue
        if tok not in keywords:
            keywords.append(tok)
        for syn in _SYNONYM_EXPANSIONS.get(tok.lower(), []):
            if syn not in expanded and syn not in keywords:
                expanded.append(syn)

    return QueryDecomposition(
        raw_query=raw_query,
        intent=intent,
        keywords=keywords,
        expanded_terms=expanded[:10],
    )


def expand_graph_neighborhood(
    graph: nx.DiGraph,
    seed_files: list[str],
    file_summaries: dict[str, Any],
    max_hops: int = 2,
    max_nodes: int = 10,
) -> list[GraphExpansionNode]:
    """Traverse 1-2 hops upstream & downstream in the Knowledge Graph from top retrieved files."""
    if not seed_files or graph.number_of_nodes() == 0:
        return []

    seed_set = set(seed_files)
    visited = set(seed_set)
    expanded: list[GraphExpansionNode] = []
    frontier = list(seed_files)

    for hop in range(1, max_hops + 1):
        next_frontier: list[str] = []
        for fpath in frontier:
            node_id = f"file:{fpath}"
            if node_id not in graph:
                continue

            # Upstream callers / wiring files (e.g., gateway.ts / server.ts registering middleware)
            for src, _, attrs in graph.in_edges(node_id, data=True):
                if graph.nodes[src].get("kind") != "File":
                    continue
                ekind = str(attrs.get("kind", ""))
                if ekind not in {"IMPORTS", "CALLS", "EXTENDS", "IMPLEMENTS"}:
                    continue
                up_path = graph.nodes[src]["path"]
                if up_path not in visited:
                    visited.add(up_path)
                    next_frontier.append(up_path)
                    roles = graph.nodes[src].get("roles", [])
                    expanded.append(
                        GraphExpansionNode(
                            file_path=up_path,
                            hop=hop,
                            relation=f"upstream_{ekind.lower()}",
                            via_file=fpath,
                            role=roles[0] if roles else "wiring",
                            summary=file_summaries.get(up_path, {}).get("responsibility", ""),
                        )
                    )

            # Downstream callees / dependencies
            for _, tgt, attrs in graph.out_edges(node_id, data=True):
                if graph.nodes[tgt].get("kind") != "File":
                    continue
                ekind = str(attrs.get("kind", ""))
                if ekind not in {"IMPORTS", "CALLS", "EXTENDS", "IMPLEMENTS"}:
                    continue
                dn_path = graph.nodes[tgt]["path"]
                if dn_path not in visited:
                    visited.add(dn_path)
                    next_frontier.append(dn_path)
                    roles = graph.nodes[tgt].get("roles", [])
                    expanded.append(
                        GraphExpansionNode(
                            file_path=dn_path,
                            hop=hop,
                            relation=f"downstream_{ekind.lower()}",
                            via_file=fpath,
                            role=roles[0] if roles else "dependency",
                            summary=file_summaries.get(dn_path, {}).get("responsibility", ""),
                        )
                    )
                if len(expanded) >= max_nodes:
                    return expanded
        frontier = next_frontier
    return expanded


def verify_citations(
    raw_text: str,
    retrieved_chunks: list[SearchHit],
    file_line_counts: dict[str, int],
    repo_id: str,
    commit_sha: str | None,
) -> list[Citation]:
    """Post-check every inline citation `(file_path:start-end)` against the actual repo index."""
    citations: list[Citation] = []
    seen: set[tuple[str, int, int]] = set()

    for m in _CITATION_RE.finditer(raw_text):
        fpath = m.group(1)
        start = int(m.group(2))
        end = int(m.group(3) or m.group(2))
        if fpath not in file_line_counts:
            # Try suffix match in case LLM omitted leading folder, otherwise mark unverified
            matches = [p for p in file_line_counts if p.endswith("/" + fpath) or p == fpath]
            if len(matches) == 1:
                fpath = matches[0]
            else:
                key = (fpath, start, end)
                if key not in seen:
                    seen.add(key)
                    citations.append(
                        Citation(
                            file_path=fpath,
                            start_line=start,
                            end_line=end,
                            verified=False,
                        )
                    )
                continue

        max_lines = max(1, file_line_counts[fpath])
        is_valid = 1 <= start <= end <= max_lines
        clamped_start = max(1, min(start, max_lines))
        clamped_end = max(clamped_start, min(end, max_lines))
        key = (fpath, clamped_start, clamped_end)
        if key not in seen:
            seen.add(key)
            matching_chunk = next(
                (c for c in retrieved_chunks if c.file_path == fpath and c.start_line <= clamped_start <= c.end_line),
                None,
            )
            citations.append(
                Citation(
                    file_path=fpath,
                    start_line=clamped_start,
                    end_line=clamped_end,
                    symbol_name=matching_chunk.symbol_name if matching_chunk else None,
                    verified=is_valid,
                    github_url=build_github_permalink(
                        repo_id, commit_sha, fpath, clamped_start, clamped_end
                    ),
                )
            )

    # Ensure top retrieved hits are always represented as verified citations if LLM omitted inline citations
    if not any(c.verified for c in citations):
        for hit in retrieved_chunks[:3]:
            if hit.file_path in file_line_counts:
                key = (hit.file_path, hit.start_line, hit.end_line)
                if key not in seen:
                    seen.add(key)
                    citations.append(
                        Citation(
                            file_path=hit.file_path,
                            start_line=hit.start_line,
                            end_line=hit.end_line,
                            symbol_name=hit.symbol_name,
                            verified=True,
                            github_url=build_github_permalink(
                                repo_id, commit_sha, hit.file_path, hit.start_line, hit.end_line
                            ),
                        )
                    )
    return citations


class HybridGraphRAGService:
    """Executes Query Decomposition -> RRF Hybrid Retrieval -> 1-2 Hop Graph Expansion -> Grounded Synthesis & Citation Verification."""

    def __init__(
        self,
        search_service: HybridSearchService,
        graph_store: GraphStore,
        job_store: JobStore,
        llm_client: LLMClient,
    ) -> None:
        self.search_service = search_service
        self.graph_store = graph_store
        self.job_store = job_store
        self.llm_client = llm_client

    async def ask(self, repo_id: str, query: str, top_k: int = 6) -> AskResponse:
        # 1. Query Decomposition
        decomp = decompose_query(query)
        augmented_query = " ".join([query] + decomp.expanded_terms[:4])

        # 2. Hybrid Retrieval (Vector + BM25 -> RRF)
        search_resp = await self.search_service.search(
            repo_id=repo_id,
            query=augmented_query,
            top_k=max(top_k, 6),
        )
        retrieved = search_resp.hits

        # 3. Graph Expansion (1-2 hops from top retrieved symbols/files)
        acq = self.job_store.load_artifact(repo_id, "acquisition") or {}
        dom = self.job_store.load_artifact(repo_id, "summarization") or {}
        file_summaries = dom.get("file_summaries", {})
        file_line_counts = {
            f["rel_path"]: int(f.get("line_count", 1))
            for f in acq.get("files", [])
        }
        commit_sha = acq.get("commit_sha")

        graph = self.graph_store.load_graph(repo_id) or nx.DiGraph()
        seed_files = list(dict.fromkeys(h.file_path for h in retrieved[:3]))
        expanded_nodes = expand_graph_neighborhood(
            graph=graph,
            seed_files=seed_files,
            file_summaries=file_summaries,
            max_hops=2,
            max_nodes=12,
        )

        # Pull chunks for graph-expanded wiring files so grounded synthesis sees them
        wiring_chunks: list[dict[str, Any]] = []
        if expanded_nodes:
            all_docs = self.search_service.lexical_store.list_repo_chunks(repo_id, limit=500)
            exp_paths = {n.file_path for n in expanded_nodes[:5]}
            for doc in all_docs:
                if doc["file_path"] in exp_paths:
                    wiring_chunks.append(doc)
                    if len(wiring_chunks) >= 5:
                        break

        # 4. Grounded Synthesis
        model_used = "offline-synthesizer"
        answer = ""

        if not self.llm_client.is_offline and retrieved:
            ctx_blocks = []
            for h in retrieved[:6]:
                ctx_blocks.append(
                    f"[RETRIEVED] {h.file_path}:{h.start_line}-{h.end_line} "
                    f"(symbol={h.symbol_name}, domain={h.domain_name})\n"
                    f"Summary: {h.file_summary}\n```\n{h.snippet[:1200]}\n```"
                )
            for n in expanded_nodes[:6]:
                ctx_blocks.append(
                    f"[GRAPH_HOP_{n.hop}] {n.file_path} ({n.relation} via {n.via_file}) — {n.summary}"
                )
            for wc in wiring_chunks[:4]:
                ctx_blocks.append(
                    f"[WIRING_CODE] {wc['file_path']}:{wc['start_line']}-{wc['end_line']}\n"
                    f"```\n{wc['code_text'][:800]}\n```"
                )

            prompt = (
                f"Developer Question: {query}\n"
                f"Intent: {decomp.intent} | Keywords: {decomp.keywords}\n\n"
                f"Context:\n" + "\n\n".join(ctx_blocks) + "\n\n"
                "Answer concisely using ONLY the provided context. "
                "Cite exact code locations inline as `file_path:start_line-end_line`. "
                "Explicitly mention any upstream wiring/registration files found via graph expansion."
            )
            raw_ans, llm_model = await self.llm_client.complete(
                system_prompt=(
                    "You are a grounded codebase Q&A assistant. Never invent file paths or line numbers. "
                    "Always cite exact `path:start-end` from the provided context."
                ),
                user_prompt=prompt,
                tier="smart",
            )
            if raw_ans.strip():
                answer = raw_ans.strip()
                model_used = llm_model

        if not answer:
            answer = self._synthesize_offline(decomp, retrieved, expanded_nodes, file_line_counts)

        # 5. Citation Verification Post-Check
        citations = verify_citations(
            raw_text=answer,
            retrieved_chunks=retrieved,
            file_line_counts=file_line_counts,
            repo_id=repo_id,
            commit_sha=commit_sha,
        )

        return AskResponse(
            repo_id=repo_id,
            decomposition=decomp,
            answer=answer,
            citations=citations,
            retrieved_chunks=retrieved[:top_k],
            graph_expanded_nodes=expanded_nodes,
            model_used=model_used,
        )

    @staticmethod
    def _synthesize_offline(
        decomp: QueryDecomposition,
        retrieved: list[SearchHit],
        expanded: list[GraphExpansionNode],
        file_line_counts: dict[str, int],
    ) -> str:
        if not retrieved:
            return (
                f"No matching code chunks were found for `{decomp.raw_query}` "
                f"(keywords: {', '.join(decomp.keywords) or 'none'})."
            )

        primary = retrieved[0]
        parts = [
            f"Primary logic is implemented in `{primary.file_path}:{primary.start_line}-{primary.end_line}`"
            + (f" (`{primary.symbol_name}`)" if primary.symbol_name else "")
            + (f" within the **{primary.domain_name}** domain." if primary.domain_name else ".")
        ]
        if primary.file_summary:
            parts.append(primary.file_summary)

        secondary = [
            f"`{h.file_path}:{h.start_line}-{h.end_line}` ({h.symbol_name or 'module'})"
            for h in retrieved[1:3]
        ]
        if secondary:
            parts.append("Related code locations: " + ", ".join(secondary) + ".")

        upstream_wiring = [n for n in expanded if n.relation.startswith("upstream_")]
        if upstream_wiring:
            w_desc = ", ".join(
                f"`{n.file_path}:1-{min(20, file_line_counts.get(n.file_path, 1))}` ({n.relation} -> {n.via_file})"
                for n in upstream_wiring[:3]
            )
            parts.append(f"Graph expansion (1-2 hops) identified upstream wiring/callers: {w_desc}.")

        downstream_deps = [n for n in expanded if n.relation.startswith("downstream_")]
        if downstream_deps:
            d_desc = ", ".join(
                f"`{n.file_path}:1-{min(20, file_line_counts.get(n.file_path, 1))}`"
                for n in downstream_deps[:3]
            )
            parts.append(f"Downstream dependencies: {d_desc}.")

        return " ".join(parts)
