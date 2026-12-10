"""Tests for Stage 3: Code Knowledge Graph Construction & Keystone Metrics."""

from __future__ import annotations

from pathlib import Path

from onboarding_navigator.pipeline.stage1_acquire import scan_and_filter_workspace
from onboarding_navigator.pipeline.stage2_ast import parse_repository
from onboarding_navigator.pipeline.stage3_graph import build_knowledge_graph

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"


def test_knowledge_graph_nodes_edges_and_centralities() -> None:
    acq = scan_and_filter_workspace(
        workspace=FIXTURE_REPO,
        repo_name="acme/sample-repo",
        acquisition_method="local_path",
        commit_sha=None,
        churn_map={},
    )
    parsed = parse_repository(acq)
    graph, summary = build_knowledge_graph(acq, parsed)

    assert summary.node_count > 10
    assert summary.edge_count > 10
    assert "Repository" in summary.node_counts_by_kind
    assert "File" in summary.node_counts_by_kind
    assert "Symbol" in summary.node_counts_by_kind
    assert summary.edge_counts_by_kind.get("IMPORTS", 0) >= 5
    assert summary.edge_counts_by_kind.get("EXPOSES_ROUTE", 0) >= 3
    assert summary.edge_counts_by_kind.get("READS_TABLE", 0) >= 1

    # Foundational utility: src/utils/logger.ts is imported by main, gateway, session, stripe_webhook
    top_foundational = [m.file_path for m in summary.keystone_report.foundational_pagerank[:3]]
    assert "src/utils/logger.ts" in top_foundational

    # Orchestrator: src/api/gateway.ts imports auth, billing, logger
    top_orch = [m.file_path for m in summary.keystone_report.orchestrators_out_degree[:3]]
    assert "src/api/gateway.ts" in top_orch

    # Bridge: gateway.ts or session.ts lies on shortest paths between main.ts and logger.ts/billing
    top_bridges = [m.file_path for m in summary.keystone_report.bridges_betweenness[:4]]
    assert "src/api/gateway.ts" in top_bridges
    assert graph.has_edge("file:src/api/gateway.ts", "file:src/auth/session.ts")
