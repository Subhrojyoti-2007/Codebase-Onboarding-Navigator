"""Knowledge graph persistence and neighborhood query helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import networkx as nx

from onboarding_navigator.models import KnowledgeGraphSummary


class GraphStore:
    """Stores and loads the NetworkX Code Knowledge Graph and summary metrics."""

    def __init__(self, data_dir: Path) -> None:
        self.graphs_dir = data_dir / "graphs"
        self.graphs_dir.mkdir(parents=True, exist_ok=True)

    def _repo_dir(self, repo_id: str) -> Path:
        safe = repo_id.replace("/", "__").replace("\\", "__").replace(":", "_")
        path = self.graphs_dir / safe
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_graph(
        self,
        repo_id: str,
        graph: nx.DiGraph,
        summary: KnowledgeGraphSummary,
    ) -> Path:
        repo_dir = self._repo_dir(repo_id)
        data = nx.node_link_data(graph, edges="edges")
        graph_path = repo_dir / "knowledge_graph.json"
        graph_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        summary_path = repo_dir / "graph_summary.json"
        summary_path.write_text(summary.model_dump_json(indent=2), encoding="utf-8")
        return graph_path

    def load_graph(self, repo_id: str) -> nx.DiGraph | None:
        graph_path = self._repo_dir(repo_id) / "knowledge_graph.json"
        if not graph_path.exists():
            return None
        raw = json.loads(graph_path.read_text(encoding="utf-8"))
        return nx.node_link_graph(raw, directed=True, multigraph=False, edges="edges")

    def load_summary(self, repo_id: str) -> KnowledgeGraphSummary | None:
        summary_path = self._repo_dir(repo_id) / "graph_summary.json"
        if not summary_path.exists():
            return None
        return KnowledgeGraphSummary.model_validate_json(
            summary_path.read_text(encoding="utf-8")
        )

    def get_file_neighbors(
        self,
        repo_id: str,
        file_path: str,
        max_neighbors: int = 10,
    ) -> list[str]:
        graph = self.load_graph(repo_id)
        if graph is None:
            return []
        node_id = f"file:{file_path}"
        if node_id not in graph:
            return []
        related: list[str] = []
        for _, target, attrs in graph.out_edges(node_id, data=True):
            kind = attrs.get("kind", "")
            if kind in {"IMPORTS", "CALLS", "EXPOSES_ROUTE", "READS_TABLE"}:
                related.append(f"-> ({kind}) {target}")
        for source, _, attrs in graph.in_edges(node_id, data=True):
            kind = attrs.get("kind", "")
            if kind in {"IMPORTS", "CALLS"}:
                related.append(f"<- ({kind}) {source}")
        return related[:max_neighbors]

    def export_file_subgraph(self, repo_id: str) -> dict[str, Any]:
        graph = self.load_graph(repo_id)
        if graph is None:
            return {"nodes": [], "edges": []}
        nodes = [
            {"id": nid, **attrs}
            for nid, attrs in graph.nodes(data=True)
            if attrs.get("kind") == "File"
        ]
        edges = [
            {"source": u, "target": v, **attrs}
            for u, v, attrs in graph.edges(data=True)
            if graph.nodes[u].get("kind") == "File"
            and graph.nodes[v].get("kind") == "File"
        ]
        return {"nodes": nodes, "edges": edges}
