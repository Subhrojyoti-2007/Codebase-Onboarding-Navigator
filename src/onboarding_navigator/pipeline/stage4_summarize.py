"""Stage 4: Bottom-Up Hierarchical Summarization (File -> Directory -> Louvain Domains)."""

from __future__ import annotations

import asyncio
from pathlib import Path, PurePosixPath
from typing import Any

import community as community_louvain
import networkx as nx

from onboarding_navigator.config import Settings
from onboarding_navigator.models import (
    AcquisitionResult,
    ArchitectureDomain,
    DirectorySummary,
    FileSummary,
    GraphEdgeKind,
    GraphNodeKind,
    ParseResult,
    SummarizationResult,
)
from onboarding_navigator.providers.llm import LLMClient, parse_json_safe


def _heuristic_file_summary(
    rel_path: str,
    code_text: str,
    fp: Any | None,
    graph: nx.DiGraph,
    sha256: str,
) -> FileSummary:
    """Deterministic fallback summary derived from AST definitions, routes, imports, and graph role."""
    fnode = f"file:{rel_path}"
    roles = graph.nodes[fnode].get("roles", []) if fnode in graph else []
    defs = fp.definitions if fp else []
    top_syms = [d.name for d in defs if d.parent_symbol is None][:8]
    routes = [d.qualified_name for d in defs if d.route_path]
    models = [d.name for d in defs if d.kind.value == "db_model"]
    imports = [imp.raw_specifier for imp in (fp.imports if fp else [])][:6]

    doc_snippets = [d.docstring for d in defs if d.docstring]
    if routes:
        resp = f"Exposes HTTP routes ({', '.join(routes[:3])}) in {rel_path}."
    elif models:
        resp = f"Defines database models ({', '.join(models[:3])}) in {rel_path}."
    elif doc_snippets:
        resp = doc_snippets[0]
    elif top_syms:
        resp = f"Implements {', '.join(top_syms[:4])} in {rel_path}."
    else:
        resp = f"Configuration or supporting module at {rel_path}."

    if roles:
        resp += f" Graph role: {', '.join(roles)}."

    io_parts: list[str] = []
    if imports:
        io_parts.append(f"Depends on {', '.join(imports[:4])}")
    if top_syms:
        io_parts.append(f"Exports/defines {', '.join(top_syms[:4])}")
    inputs_outputs = "; ".join(io_parts) if io_parts else "Standalone module."

    side_effects_list: list[str] = []
    if fp:
        for ref in fp.references:
            if ref.edge_kind == "READS_TABLE":
                side_effects_list.append(f"queries table {ref.target_name}")
            elif ref.edge_kind == "EXPOSES_ROUTE":
                side_effects_list.append(f"registers endpoint {ref.target_name}")
        if any(lit in code_text for lit in ("os.environ", "process.env", "os.Getenv")):
            side_effects_list.append("reads environment variables")
        if any(tok in code_text for tok in ("fetch(", "axios", "httpx", "requests.")):
            side_effects_list.append("performs outbound HTTP calls")
    side_effects = (
        ", ".join(dict.fromkeys(side_effects_list))
        if side_effects_list
        else "No major external I/O detected."
    )

    return FileSummary(
        file_path=rel_path,
        responsibility=resp,
        inputs_outputs=inputs_outputs,
        side_effects=side_effects,
        key_symbols=top_syms,
        content_hash=sha256,
        model_used="offline-heuristic",
    )


async def _summarize_single_file(
    rel_path: str,
    workspace: Path,
    sha256: str,
    fp: Any | None,
    graph: nx.DiGraph,
    llm: LLMClient,
    sem: asyncio.Semaphore,
    cache: dict[str, FileSummary],
) -> FileSummary:
    if sha256 in cache:
        cached = cache[sha256]
        return cached.model_copy(update={"file_path": rel_path})

    code_text = (workspace / rel_path).read_text(encoding="utf-8", errors="replace")
    if llm.is_offline:
        summary = _heuristic_file_summary(rel_path, code_text, fp, graph, sha256)
        cache[sha256] = summary
        return summary

    defs_preview = "\n".join(
        f"- {d.kind.value}: {d.signature}" for d in (fp.definitions[:20] if fp else [])
    )
    prompt = (
        f"File: {rel_path}\n"
        f"Extracted symbols:\n{defs_preview or '(none)'}\n\n"
        f"Source excerpt:\n```\n{code_text[:6000]}\n```\n\n"
        "Return strict JSON with keys: responsibility (string), inputs_outputs (string), "
        "side_effects (string), key_symbols (array of strings)."
    )
    async with sem:
        try:
            raw, model_name = await llm.complete(
                system_prompt="You are a concise software architecture analyst.",
                user_prompt=prompt,
                tier="fast",
                json_mode=True,
            )
            parsed = parse_json_safe(raw)
            if parsed and "responsibility" in parsed:
                summary = FileSummary(
                    file_path=rel_path,
                    responsibility=str(parsed.get("responsibility", "")),
                    inputs_outputs=str(parsed.get("inputs_outputs", "")),
                    side_effects=str(parsed.get("side_effects", "")),
                    key_symbols=[str(s) for s in parsed.get("key_symbols", [])[:10]],
                    content_hash=sha256,
                    model_used=model_name,
                )
                cache[sha256] = summary
                return summary
        except Exception:
            pass

    summary = _heuristic_file_summary(rel_path, code_text, fp, graph, sha256)
    cache[sha256] = summary
    return summary


def _build_undirected_file_graph(
    acquisition: AcquisitionResult, graph: nx.DiGraph
) -> nx.Graph:
    """Create undirected weighted graph of files for Louvain community detection."""
    ug = nx.Graph()
    files = [af.rel_path for af in acquisition.files]
    for f in files:
        ug.add_node(f)

    # Strong weight for AST dependency edges
    for u, v, attrs in graph.edges(data=True):
        if (
            graph.nodes[u].get("kind") == GraphNodeKind.FILE.value
            and graph.nodes[v].get("kind") == GraphNodeKind.FILE.value
            and attrs.get("kind")
            in {
                GraphEdgeKind.IMPORTS.value,
                GraphEdgeKind.CALLS.value,
                GraphEdgeKind.EXTENDS.value,
                GraphEdgeKind.IMPLEMENTS.value,
            }
        ):
            up = graph.nodes[u]["path"]
            vp = graph.nodes[v]["path"]
            if up != vp:
                w = ug[up][vp]["weight"] + 3.0 if ug.has_edge(up, vp) else 3.0
                ug.add_edge(up, vp, weight=w)

    # Light co-directory affinity so isolated files group with siblings
    by_dir: dict[str, list[str]] = {}
    for f in files:
        parent = PurePosixPath(f).parent.as_posix()
        by_dir.setdefault(parent, []).append(f)
    for siblings in by_dir.values():
        for i in range(len(siblings) - 1):
            a, b = siblings[i], siblings[i + 1]
            if not ug.has_edge(a, b):
                ug.add_edge(a, b, weight=0.5)

    return ug


def _cluster_into_domains(
    ug: nx.Graph,
    min_domains: int = 4,
    max_domains: int = 8,
) -> dict[int, list[str]]:
    """Run Louvain community detection and normalize cluster count into [min_domains, max_domains]."""
    nodes = list(ug.nodes())
    if not nodes:
        return {}
    if len(nodes) <= min_domains:
        return {i: [n] for i, n in enumerate(nodes)}

    best_partition: dict[str, int] = {}
    best_diff = 999
    for res in (0.6, 0.9, 1.0, 1.25, 1.5, 2.0, 2.5):
        part = community_louvain.best_partition(ug, weight="weight", resolution=res, random_state=42)
        n_comm = len(set(part.values()))
        if min_domains <= n_comm <= max_domains:
            best_partition = part
            break
        diff = min(abs(n_comm - min_domains), abs(n_comm - max_domains))
        if diff < best_diff:
            best_diff = diff
            best_partition = part

    clusters: dict[int, list[str]] = {}
    for node, cid in best_partition.items():
        clusters.setdefault(cid, []).append(node)

    # Merge smallest clusters if > max_domains
    while len(clusters) > max_domains:
        sorted_cids = sorted(clusters.keys(), key=lambda c: len(clusters[c]))
        smallest_cid = sorted_cids[0]
        smallest_nodes = clusters.pop(smallest_cid)
        # Find strongest connected cluster
        best_target = sorted_cids[1]
        best_weight = -1.0
        for target_cid in sorted_cids[1:]:
            w = sum(
                ug[u][v].get("weight", 1.0)
                for u in smallest_nodes
                for v in clusters[target_cid]
                if ug.has_edge(u, v)
            )
            if w > best_weight:
                best_weight = w
                best_target = target_cid
        clusters[best_target].extend(smallest_nodes)

    # Split largest clusters if < min_domains and enough nodes exist
    next_cid = (max(clusters.keys()) + 1) if clusters else 0
    while len(clusters) < min_domains and sum(len(v) for v in clusters.values()) >= min_domains:
        largest_cid = max(clusters.keys(), key=lambda c: len(clusters[c]))
        members = clusters[largest_cid]
        if len(members) <= 1:
            break
        # Group by top-level directory or split in half
        by_top: dict[str, list[str]] = {}
        for m in members:
            top = PurePosixPath(m).parts[0] if len(PurePosixPath(m).parts) > 1 else "root"
            by_top.setdefault(top, []).append(m)
        if len(by_top) > 1:
            sorted_groups = sorted(by_top.values(), key=len)
            moved = sorted_groups[0]
            clusters[largest_cid] = [m for m in members if m not in moved]
            clusters[next_cid] = moved
            next_cid += 1
        else:
            mid = len(members) // 2
            clusters[largest_cid] = members[:mid]
            clusters[next_cid] = members[mid:]
            next_cid += 1

    # Re-index 0..k-1
    return {idx: sorted(members) for idx, (_, members) in enumerate(clusters.items())}


def _infer_domain_label(
    files: list[str],
    file_summaries: dict[str, FileSummary],
    parse_result: ParseResult,
) -> str:
    """Derive a clean human-readable domain name from directories, symbols, and routes."""
    tokens: list[str] = []
    for f in files:
        parts = PurePosixPath(f).parts
        tokens.extend(p.lower() for p in parts[:-1] if p.lower() not in {"src", "app", "lib", "pkg", "internal"})
        tokens.append(PurePosixPath(f).stem.lower())
        fp = parse_result.files.get(f)
        if fp:
            for r in fp.route_strings:
                tokens.extend(seg.lower() for seg in r.strip("/").split("/") if seg)
    joined = " ".join(tokens)

    keyword_labels = [
        (("auth", "oauth", "jwt", "session", "login", "token", "permission"), "Authentication & Access"),
        (("billing", "stripe", "payment", "invoice", "webhook", "checkout", "subscription"), "Billing & Webhooks"),
        (("route", "api", "controller", "endpoint", "gateway", "server", "router", "http"), "API & Routing Layer"),
        (("worker", "queue", "job", "celery", "async", "task", "cron"), "Worker Queue & Jobs"),
        (("db", "model", "schema", "migration", "sql", "repo", "store", "database"), "Data Models & Persistence"),
        (("ui", "component", "page", "view", "tsx", "jsx", "frontend", "react"), "Frontend UI"),
        (("config", "settings", "env", "util", "helper", "common", "shared", "types"), "Core Utilities & Config"),
    ]
    best_label: str | None = None
    best_score = 0
    for kws, label in keyword_labels:
        score = sum(joined.count(kw) for kw in kws)
        if score > best_score:
            best_score = score
            best_label = label
    if best_label is not None:
        return best_label

    # Fallback to most common directory name
    dir_counts: dict[str, int] = {}
    for f in files:
        parts = PurePosixPath(f).parts
        d = parts[-2] if len(parts) >= 2 else PurePosixPath(f).stem
        dir_counts[d] = dir_counts.get(d, 0) + 1
    top_dir = max(dir_counts, key=lambda k: dir_counts[k])
    return top_dir.replace("_", " ").replace("-", " ").title()


async def summarize_repository(
    acquisition: AcquisitionResult,
    parse_result: ParseResult,
    graph: nx.DiGraph,
    settings: Settings,
    llm: LLMClient,
) -> SummarizationResult:
    """Stage 4 entry point: bottom-up file -> directory -> Louvain domain summarization."""
    workspace = Path(acquisition.workspace_path)
    sem = asyncio.Semaphore(settings.summary_concurrency)
    cache: dict[str, FileSummary] = {}

    # 1. File / Symbol level (concurrent fast model)
    tasks = [
        _summarize_single_file(
            rel_path=af.rel_path,
            workspace=workspace,
            sha256=af.sha256,
            fp=parse_result.files.get(af.rel_path),
            graph=graph,
            llm=llm,
            sem=sem,
            cache=cache,
        )
        for af in acquisition.files
    ]
    file_summary_list = await asyncio.gather(*tasks)
    file_summaries = {fs.file_path: fs for fs in file_summary_list}

    # 2. Directory / Module level (bottom-up post-order traversal)
    dir_children_files: dict[str, list[str]] = {}
    dir_children_dirs: dict[str, set[str]] = {}
    all_dirs: set[str] = {"."}

    for af in acquisition.files:
        p = PurePosixPath(af.rel_path).parent
        p_str = "." if str(p) == "." else p.as_posix()
        dir_children_files.setdefault(p_str, []).append(af.rel_path)
        curr = p
        while str(curr) != ".":
            curr_str = curr.as_posix()
            all_dirs.add(curr_str)
            parent = curr.parent
            parent_str = "." if str(parent) == "." else parent.as_posix()
            all_dirs.add(parent_str)
            dir_children_dirs.setdefault(parent_str, set()).add(curr_str)
            curr = parent

    # Sort deepest directories first for bottom-up roll-up
    sorted_dirs = sorted(
        all_dirs,
        key=lambda d: (0 if d == "." else len(PurePosixPath(d).parts)),
        reverse=True,
    )

    directory_summaries: dict[str, DirectorySummary] = {}
    for d in sorted_dirs:
        c_files = sorted(dir_children_files.get(d, []))
        c_dirs = sorted(dir_children_dirs.get(d, set()))
        if llm.is_offline:
            file_notes = [file_summaries[f].responsibility for f in c_files[:5] if f in file_summaries]
            dir_notes = [directory_summaries[sd].role for sd in c_dirs[:4] if sd in directory_summaries]
            combined = "; ".join(file_notes + dir_notes)
            role = (
                f"Subsystem '{d}' ({len(c_files)} files, {len(c_dirs)} subdirs): {combined[:280]}"
                if combined
                else f"Directory '{d}'."
            )
            model_used = "offline-heuristic"
        else:
            lines = [f"File {f}: {file_summaries[f].responsibility}" for f in c_files[:15] if f in file_summaries]
            lines.extend(
                f"Subdir {sd}: {directory_summaries[sd].role}" for sd in c_dirs[:10] if sd in directory_summaries
            )
            prompt = (
                f"Directory: {d}\nChildren:\n" + "\n".join(lines)
                + "\n\nSummarize this subsystem's architectural role in 2 concise sentences."
            )
            async with sem:
                try:
                    role, model_used = await llm.complete(
                        system_prompt="You summarize software subsystems concisely.",
                        user_prompt=prompt,
                        tier="fast",
                    )
                    role = role.strip()
                except Exception:
                    role = f"Subsystem '{d}' containing {len(c_files)} files."
                    model_used = "offline-heuristic"

        directory_summaries[d] = DirectorySummary(
            dir_path=d,
            role=role,
            child_files=c_files,
            child_dirs=c_dirs,
            model_used=model_used,
        )

    # 3. Architecture level: Louvain community detection (4-8 domains) + LLM refinement
    ug = _build_undirected_file_graph(acquisition, graph)
    clusters = _cluster_into_domains(
        ug,
        min_domains=settings.target_domain_min,
        max_domains=settings.target_domain_max,
    )

    domains: list[ArchitectureDomain] = []
    used_names: dict[str, int] = {}
    for idx, files in clusters.items():
        raw_name = _infer_domain_label(files, file_summaries, parse_result)
        count = used_names.get(raw_name, 0) + 1
        used_names[raw_name] = count
        name = raw_name if count == 1 else f"{raw_name} ({count})"

        keystones = sorted(
            files,
            key=lambda f: float(graph.nodes.get(f"file:{f}", {}).get("pagerank", 0.0)),
            reverse=True,
        )[:3]
        routes = sorted(
            {
                r
                for f in files
                for r in (parse_result.files[f].route_strings if f in parse_result.files else [])
            }
        )
        desc = " ".join(
            file_summaries[f].responsibility for f in keystones if f in file_summaries
        )[:400]

        if not llm.is_offline:
            summary_lines = "\n".join(
                f"- {f}: {file_summaries[f].responsibility}" for f in files[:15] if f in file_summaries
            )
            try:
                raw, _ = await llm.complete(
                    system_prompt="You refine software architecture domain clusters.",
                    user_prompt=(
                        f"Cluster #{idx + 1} files:\n{summary_lines}\n"
                        f"Keystones: {keystones}\nRoutes: {routes}\n"
                        "Return JSON with keys: name (2-4 words like 'Auth' or 'Billing & Webhooks') "
                        "and description (2 sentences)."
                    ),
                    tier="smart",
                    json_mode=True,
                )
                parsed = parse_json_safe(raw)
                if parsed and parsed.get("name"):
                    name = str(parsed["name"])
                    desc = str(parsed.get("description", desc))
            except Exception:
                pass

        domains.append(
            ArchitectureDomain(
                domain_id=f"domain-{idx + 1}",
                name=name,
                description=desc or f"Architectural domain covering {len(files)} files.",
                files=files,
                keystone_files=keystones,
                exposed_routes=routes,
            )
        )

    overview = (
        f"{acquisition.repo_name} comprises {len(acquisition.files)} source files "
        f"organized into {len(domains)} architectural domains: "
        + ", ".join(d.name for d in domains)
        + "."
    )
    if not llm.is_offline and domains:
        try:
            dom_text = "\n".join(f"- {d.name}: {d.description}" for d in domains)
            ov, _ = await llm.complete(
                system_prompt="You write crisp architecture overviews for onboarding engineers.",
                user_prompt=f"Repository: {acquisition.repo_name}\nDomains:\n{dom_text}\nWrite a 3-sentence overview.",
                tier="smart",
            )
            if ov.strip():
                overview = ov.strip()
        except Exception:
            pass

    return SummarizationResult(
        repo_name=acquisition.repo_name,
        file_summaries=file_summaries,
        directory_summaries=directory_summaries,
        domains=domains,
        architecture_overview=overview,
    )
