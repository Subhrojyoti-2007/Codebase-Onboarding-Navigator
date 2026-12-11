"""Hybrid Search (Reciprocal Rank Fusion over Semantic Vector + Lexical BM25 + Graph Context)."""

from __future__ import annotations

from typing import Any

from onboarding_navigator.models import SearchHit, SearchResponse
from onboarding_navigator.providers.embeddings import EmbeddingClient
from onboarding_navigator.storage.graph_store import GraphStore
from onboarding_navigator.storage.job_store import JobStore
from onboarding_navigator.storage.lexical_store import LexicalStore
from onboarding_navigator.storage.vector_store import VectorStore


class HybridSearchService:
    """Queries both VectorStore and LexicalStore, fusing ranks with RRF and graph neighbors."""

    def __init__(
        self,
        embedder: EmbeddingClient,
        vector_store: VectorStore,
        lexical_store: LexicalStore,
        graph_store: GraphStore,
        job_store: JobStore | None = None,
    ) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        self.lexical_store = lexical_store
        self.graph_store = graph_store
        self.job_store = job_store

    async def search(
        self,
        repo_id: str,
        query: str,
        top_k: int = 8,
        domain_filter: str | None = None,
        rrf_k: int = 60,
    ) -> SearchResponse:
        force_provider: str | None = None
        if self.job_store is not None:
            stats = self.job_store.load_artifact(repo_id, "index_stats")
            if isinstance(stats, dict) and stats.get("embedding_provider"):
                force_provider = str(stats["embedding_provider"])

        q_vecs = await self.embedder.embed_texts([query], force_provider=force_provider)
        q_vec = q_vecs[0] if q_vecs else []

        candidate_k = max(top_k * 3, 20)
        vec_hits = (
            self.vector_store.search(
                repo_id=repo_id,
                query_vector=q_vec,
                top_k=candidate_k,
                domain_filter=domain_filter,
            )
            if q_vec
            else []
        )
        lex_hits = self.lexical_store.search(
            repo_id=repo_id,
            query=query,
            top_k=candidate_k,
            domain_filter=domain_filter,
        )

        merged: dict[str, dict[str, Any]] = {}
        for rank, item in enumerate(vec_hits, start=1):
            cid = item["chunk_id"]
            entry = merged.setdefault(cid, {**item, "rrf": 0.0, "vec_rank": None, "lex_rank": None})
            entry["rrf"] += 1.0 / (rrf_k + rank)
            entry["vec_rank"] = rank

        for rank, item in enumerate(lex_hits, start=1):
            cid = item["chunk_id"]
            entry = merged.setdefault(cid, {**item, "rrf": 0.0, "vec_rank": None, "lex_rank": None})
            # Slightly prioritize exact lexical hits for identifier queries
            entry["rrf"] += 1.25 / (rrf_k + rank)
            entry["lex_rank"] = rank

        ranked = sorted(merged.values(), key=lambda x: x["rrf"], reverse=True)[:top_k]

        hits: list[SearchHit] = []
        for item in ranked:
            neighbors = self.graph_store.get_file_neighbors(repo_id, item["file_path"])
            hits.append(
                SearchHit(
                    chunk_id=item["chunk_id"],
                    file_path=item["file_path"],
                    symbol_name=item.get("symbol_name"),
                    symbol_kind=item.get("symbol_kind"),
                    domain_name=item.get("domain_name", "Core"),
                    start_line=item["start_line"],
                    end_line=item["end_line"],
                    score=round(float(item["rrf"]), 6),
                    vector_rank=item["vec_rank"],
                    lexical_rank=item["lex_rank"],
                    file_summary=item.get("file_summary", ""),
                    snippet=item["code_text"],
                    graph_neighbors=neighbors,
                )
            )

        return SearchResponse(repo_id=repo_id, query=query, hits=hits)
