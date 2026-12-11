"""Stage 3: Code Knowledge Graph Construction & Keystone Centrality Metrics."""

from __future__ import annotations

from pathlib import PurePosixPath

import networkx as nx

from onboarding_navigator.models import (
    AcquisitionResult,
    FileMetrics,
    GraphEdgeKind,
    GraphNodeKind,
    KeystoneReport,
    KnowledgeGraphSummary,
    ParseResult,
)


def _compute_pagerank(graph: nx.DiGraph, alpha: float = 0.85, max_iter: int = 100, tol: float = 1e-6) -> dict[str, float]:
    """Compute PageRank without requiring scipy."""
    try:
        return nx.pagerank(graph, alpha=alpha, max_iter=max_iter, tol=tol)
    except ModuleNotFoundError:
        nodes = list(graph.nodes())
        n = len(nodes)
        if n == 0:
            return {}
        rank = {node: 1.0 / n for node in nodes}
        out_deg = {node: graph.out_degree(node) for node in nodes}
        for _ in range(max_iter):
            dangling_sum = alpha * sum(rank[node] for node in nodes if out_deg[node] == 0) / n
            new_rank: dict[str, float] = {}
            diff = 0.0
            for node in nodes:
                in_sum = sum(
                    rank[pred] / out_deg[pred]
                    for pred in graph.predecessors(node)
                    if out_deg[pred] > 0
                )
                val = (1.0 - alpha) / n + dangling_sum + alpha * in_sum
                new_rank[node] = val
                diff += abs(val - rank[node])
            rank = new_rank
            if diff < n * tol:
                break
        return rank


def build_knowledge_graph(
    acquisition: AcquisitionResult,
    parse_result: ParseResult,
) -> tuple[nx.DiGraph, KnowledgeGraphSummary]:
    """Build the directed Code Knowledge Graph and compute centrality/keystone metrics."""
    graph = nx.DiGraph()
    repo_id = f"repo:{acquisition.repo_name}"
    graph.add_node(
        repo_id,
        kind=GraphNodeKind.REPOSITORY.value,
        name=acquisition.repo_name,
        commit_sha=acquisition.commit_sha or "",
    )

    acq_by_path = {f.rel_path: f for f in acquisition.files}
    added_dirs: set[str] = set()

    def ensure_dir_chain(dir_path: str) -> str:
        if not dir_path or dir_path == ".":
            return repo_id
        dir_node = f"dir:{dir_path}"
        if dir_node not in added_dirs:
            parent_str = PurePosixPath(dir_path).parent.as_posix()
            parent_node = ensure_dir_chain(parent_str)
            graph.add_node(
                dir_node,
                kind=GraphNodeKind.DIRECTORY.value,
                name=PurePosixPath(dir_path).name,
                path=dir_path,
            )
            graph.add_edge(parent_node, dir_node, kind=GraphEdgeKind.CONTAINS.value)
            added_dirs.add(dir_node)
        return dir_node

    # 1. Add File and Symbol nodes + CONTAINS hierarchy
    for af in acquisition.files:
        parent_dir = PurePosixPath(af.rel_path).parent.as_posix()
        parent_node = ensure_dir_chain(parent_dir)
        file_node = f"file:{af.rel_path}"
        graph.add_node(
            file_node,
            kind=GraphNodeKind.FILE.value,
            path=af.rel_path,
            language=af.language,
            line_count=af.line_count,
            churn_commits=af.churn.commit_count,
            is_hot=af.churn.is_hot,
        )
        graph.add_edge(parent_node, file_node, kind=GraphEdgeKind.CONTAINS.value)

        fp = parse_result.files.get(af.rel_path)
        if fp is None:
            continue
        for sym in fp.definitions:
            sym_node = f"symbol:{sym.symbol_id}"
            graph.add_node(
                sym_node,
                kind=GraphNodeKind.SYMBOL.value,
                name=sym.name,
                qualified_name=sym.qualified_name,
                symbol_kind=sym.kind.value,
                file_path=af.rel_path,
                start_line=sym.start_line,
                end_line=sym.end_line,
                signature=sym.signature,
            )
            graph.add_edge(file_node, sym_node, kind=GraphEdgeKind.CONTAINS.value)

    # 2. Add semantic dependency edges (IMPORTS, CALLS, EXTENDS, IMPLEMENTS, EXPOSES_ROUTE, READS_TABLE)
    for fp in parse_result.files.values():
        src_file_node = f"file:{fp.file_path}"
        for ref in fp.references:
            ekind = ref.edge_kind
            src_node = (
                f"symbol:{fp.file_path}::{ref.source_symbol}"
                if ref.source_symbol and f"symbol:{fp.file_path}::{ref.source_symbol}" in graph
                else src_file_node
            )
            if ekind == GraphEdgeKind.IMPORTS.value and ref.target_file:
                tgt_file_node = f"file:{ref.target_file}"
                if tgt_file_node in graph and tgt_file_node != src_file_node:
                    graph.add_edge(
                        src_file_node,
                        tgt_file_node,
                        kind=GraphEdgeKind.IMPORTS.value,
                        specifier=ref.target_name,
                    )
            elif ekind in {
                GraphEdgeKind.CALLS.value,
                GraphEdgeKind.EXTENDS.value,
                GraphEdgeKind.IMPLEMENTS.value,
            }:
                if ref.target_file:
                    tgt_file_node = f"file:{ref.target_file}"
                    tgt_sym_node = (
                        f"symbol:{ref.target_file}::{ref.target_symbol}"
                        if ref.target_symbol
                        else None
                    )
                    target = (
                        tgt_sym_node
                        if tgt_sym_node and tgt_sym_node in graph
                        else tgt_file_node
                    )
                    if target in graph and target != src_node:
                        graph.add_edge(src_node, target, kind=ekind, line=ref.line)
                    # Mirror cross-file dependency at file level for graph metrics
                    if tgt_file_node in graph and tgt_file_node != src_file_node:
                        if not graph.has_edge(src_file_node, tgt_file_node):
                            graph.add_edge(
                                src_file_node,
                                tgt_file_node,
                                kind=ekind,
                                inferred_from_symbol=True,
                            )
            elif ekind == GraphEdgeKind.EXPOSES_ROUTE.value:
                route_node = f"route:{ref.target_name}"
                if route_node not in graph:
                    graph.add_node(
                        route_node,
                        kind=GraphNodeKind.ROUTE.value,
                        route=ref.target_name,
                    )
                graph.add_edge(
                    src_node,
                    route_node,
                    kind=GraphEdgeKind.EXPOSES_ROUTE.value,
                    line=ref.line,
                )
                if src_node != src_file_node:
                    graph.add_edge(
                        src_file_node,
                        route_node,
                        kind=GraphEdgeKind.EXPOSES_ROUTE.value,
                    )
            elif ekind == GraphEdgeKind.READS_TABLE.value:
                table_node = f"table:{ref.target_name}"
                if table_node not in graph:
                    graph.add_node(
                        table_node,
                        kind=GraphNodeKind.TABLE.value,
                        table=ref.target_name,
                    )
                graph.add_edge(
                    src_node,
                    table_node,
                    kind=GraphEdgeKind.READS_TABLE.value,
                    line=ref.line,
                )
                if src_node != src_file_node:
                    graph.add_edge(
                        src_file_node,
                        table_node,
                        kind=GraphEdgeKind.READS_TABLE.value,
                    )

    # 3. Build file-only dependency subgraph for centrality metrics
    dep_graph = nx.DiGraph()
    for af in acquisition.files:
        dep_graph.add_node(af.rel_path)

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
            u_path = graph.nodes[u]["path"]
            v_path = graph.nodes[v]["path"]
            if u_path != v_path:
                dep_graph.add_edge(u_path, v_path)

    n_files = dep_graph.number_of_nodes()
    if n_files > 0 and dep_graph.number_of_edges() > 0:
        # PageRank on `u -> v` (u imports v) naturally propagates rank to imported foundational utilities
        pagerank_scores = _compute_pagerank(dep_graph, alpha=0.85)
        betweenness_scores = nx.betweenness_centrality(dep_graph, normalized=True)
    else:
        pagerank_scores = {f: 0.0 for f in dep_graph.nodes}
        betweenness_scores = {f: 0.0 for f in dep_graph.nodes}

    metrics_list: list[FileMetrics] = []
    for fpath in dep_graph.nodes:
        in_deg = int(dep_graph.in_degree(fpath))
        out_deg = int(dep_graph.out_degree(fpath))
        pr = round(float(pagerank_scores.get(fpath, 0.0)), 6)
        bw = round(float(betweenness_scores.get(fpath, 0.0)), 6)
        af = acq_by_path.get(fpath)
        churn_commits = af.churn.commit_count if af else 0
        is_hot = af.churn.is_hot if af else False

        roles: list[str] = []
        if in_deg >= 2:
            roles.append("foundational_utility")
        if out_deg >= 2:
            roles.append("orchestrator_entry_point")
        if bw > 0.0:
            roles.append("bridge_module")
        if is_hot:
            roles.append("hot_file")

        # Annotate file node in main graph
        fnode = f"file:{fpath}"
        graph.nodes[fnode]["in_degree"] = in_deg
        graph.nodes[fnode]["out_degree"] = out_deg
        graph.nodes[fnode]["pagerank"] = pr
        graph.nodes[fnode]["betweenness"] = bw
        graph.nodes[fnode]["roles"] = roles

        metrics_list.append(
            FileMetrics(
                file_path=fpath,
                in_degree=in_deg,
                out_degree=out_deg,
                pagerank=pr,
                betweenness=bw,
                churn_commits=churn_commits,
                is_hot=is_hot,
                roles=roles,
            )
        )

    keystone_report = KeystoneReport(
        foundational_pagerank=sorted(
            metrics_list, key=lambda m: (m.pagerank, m.in_degree), reverse=True
        )[:10],
        orchestrators_out_degree=sorted(
            metrics_list, key=lambda m: (m.out_degree, -m.in_degree), reverse=True
        )[:10],
        bridges_betweenness=sorted(
            [m for m in metrics_list if m.betweenness > 0] or metrics_list,
            key=lambda m: m.betweenness,
            reverse=True,
        )[:10],
        hot_files=sorted(
            [m for m in metrics_list if m.is_hot],
            key=lambda m: m.churn_commits,
            reverse=True,
        )[:10],
    )

    node_counts: dict[str, int] = {}
    for _, attrs in graph.nodes(data=True):
        k = str(attrs.get("kind", "Unknown"))
        node_counts[k] = node_counts.get(k, 0) + 1

    edge_counts: dict[str, int] = {}
    for _, _, attrs in graph.edges(data=True):
        k = str(attrs.get("kind", "Unknown"))
        edge_counts[k] = edge_counts.get(k, 0) + 1

    summary = KnowledgeGraphSummary(
        repo_name=acquisition.repo_name,
        node_count=graph.number_of_nodes(),
        edge_count=graph.number_of_edges(),
        node_counts_by_kind=node_counts,
        edge_counts_by_kind=edge_counts,
        keystone_report=keystone_report,
    )
    return graph, summary
