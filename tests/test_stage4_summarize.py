"""Tests for Stage 4: Bottom-Up Hierarchical Summarization & Louvain Domain Clustering."""

from __future__ import annotations

from pathlib import Path

import pytest

from onboarding_navigator.config import Settings
from onboarding_navigator.pipeline.stage1_acquire import scan_and_filter_workspace
from onboarding_navigator.pipeline.stage2_ast import parse_repository
from onboarding_navigator.pipeline.stage3_graph import build_knowledge_graph
from onboarding_navigator.pipeline.stage4_summarize import summarize_repository
from onboarding_navigator.providers.llm import LLMClient

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"


@pytest.mark.asyncio
async def test_bottom_up_summarization_and_domain_clustering(tmp_path: Path) -> None:
    settings = Settings(
        NAV_DATA_DIR=tmp_path / "data",
        NAV_EPHEMERAL_ROOT=tmp_path / "ws",
        NAV_LLM_PROVIDER="offline",
    )
    acq = scan_and_filter_workspace(
        workspace=FIXTURE_REPO,
        repo_name="acme/sample-repo",
        acquisition_method="local_path",
        commit_sha=None,
        churn_map={},
    )
    parsed = parse_repository(acq)
    graph, _ = build_knowledge_graph(acq, parsed)

    res = await summarize_repository(
        acquisition=acq,
        parse_result=parsed,
        graph=graph,
        settings=settings,
        llm=LLMClient(settings),
    )

    # Every file & directory including "." must be summarized
    assert len(res.file_summaries) == len(acq.files)
    assert "." in res.directory_summaries
    assert "src/billing" in res.directory_summaries
    assert "backend" in res.directory_summaries

    # Architecture level clusters into 4-8 domains
    assert 4 <= len(res.domains) <= 8
    covered_files = {f for d in res.domains for f in d.files}
    assert covered_files == {af.rel_path for af in acq.files}
    assert res.architecture_overview
