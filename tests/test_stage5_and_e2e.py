"""Tests for Stage 5 Dual Indexing, Hybrid Search, and End-to-End FastAPI Pipeline."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from onboarding_navigator.api.app import create_app
from onboarding_navigator.config import Settings
from onboarding_navigator.models import AcquisitionMode, IngestRequest, JobStatus
from onboarding_navigator.pipeline.orchestrator import IngestionOrchestrator
from onboarding_navigator.pipeline.stage5_index import chunk_file_by_ast_boundaries
from onboarding_navigator.retrieval.search import HybridSearchService

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"


def test_ast_boundary_chunking_never_splits_functions() -> None:
    code = (FIXTURE_REPO / "src/billing/stripe_webhook.ts").read_text(encoding="utf-8")
    from onboarding_navigator.pipeline.stage1_acquire import scan_and_filter_workspace
    from onboarding_navigator.pipeline.stage2_ast import parse_repository

    acq = scan_and_filter_workspace(FIXTURE_REPO, "acme/sample-repo", "local_path", None, {})
    parsed = parse_repository(acq)
    fp = parsed.files["src/billing/stripe_webhook.ts"]

    chunks = chunk_file_by_ast_boundaries(
        repo_id="acme/sample-repo",
        file_path="src/billing/stripe_webhook.ts",
        code_text=code,
        domain_name="Billing & Webhooks",
        file_summary="Validates Stripe webhook signatures.",
        definitions=fp.definitions,
        identifiers=fp.identifiers,
        route_strings=fp.route_strings,
        string_literals=fp.string_literals,
    )
    fn_chunks = [c for c in chunks if c.symbol_name == "validateStripeSignature"]
    assert len(fn_chunks) == 1
    assert "STRIPE_WEBHOOK_SECRET" in fn_chunks[0].code_text
    assert fn_chunks[0].code_text.strip().endswith("}")
    assert "Domain: Billing & Webhooks" in fn_chunks[0].header_text


@pytest.mark.asyncio
async def test_e2e_pipeline_and_stripe_secret_query(tmp_path: Path) -> None:
    settings = Settings(
        NAV_DATA_DIR=tmp_path / "data",
        NAV_EPHEMERAL_ROOT=tmp_path / "ws",
        NAV_LLM_PROVIDER="offline",
        NAV_EMBEDDING_PROVIDER="offline",
        NAV_VECTOR_BACKEND="sqlite_numpy",
    )
    orchestrator = IngestionOrchestrator(settings)
    job = await orchestrator.run_now(
        IngestRequest(
            repo_url=str(FIXTURE_REPO),
            acquisition_mode=AcquisitionMode.LOCAL_PATH,
            include_churn=False,
        )
    )
    assert job.status == JobStatus.COMPLETED
    assert len(job.timings) == 5
    assert job.stats["domains"] >= 4

    search_svc = HybridSearchService(
        embedder=orchestrator.embedding_client,
        vector_store=orchestrator.vector_store,
        lexical_store=orchestrator.lexical_store,
        graph_store=orchestrator.graph_store,
    )
    resp = await search_svc.search(
        repo_id="sample_repo",
        query="where is STRIPE_WEBHOOK_SECRET validated?",
        top_k=5,
    )
    assert resp.hits
    top_hit = resp.hits[0]
    assert top_hit.file_path == "src/billing/stripe_webhook.ts"
    assert top_hit.lexical_rank == 1
    assert "STRIPE_WEBHOOK_SECRET" in top_hit.snippet


def test_fastapi_endpoints_with_sync_e2e(tmp_path: Path) -> None:
    settings = Settings(
        NAV_DATA_DIR=tmp_path / "data",
        NAV_EPHEMERAL_ROOT=tmp_path / "ws",
        NAV_LLM_PROVIDER="offline",
        NAV_EMBEDDING_PROVIDER="offline",
        NAV_VECTOR_BACKEND="sqlite_numpy",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/health").json() == {"status": "ok"}

        # Run ingestion directly via orchestrator and query via HTTP endpoints
        import asyncio

        job = asyncio.run(
            app.state.orchestrator.run_now(
                IngestRequest(
                    repo_url=str(FIXTURE_REPO),
                    acquisition_mode=AcquisitionMode.LOCAL_PATH,
                    include_churn=False,
                )
            )
        )
        assert job.status == JobStatus.COMPLETED

        job_resp = client.get(f"/jobs/{job.job_id}")
        assert job_resp.status_code == 200
        assert job_resp.json()["status"] == "COMPLETED"

        graph_resp = client.get("/repos/sample_repo/graph")
        assert graph_resp.status_code == 200
        assert graph_resp.json()["summary"]["node_count"] > 0

        domains_resp = client.get("/repos/sample_repo/domains")
        assert domains_resp.status_code == 200
        assert 4 <= len(domains_resp.json()["domains"]) <= 8

        assert client.get("/repos/sample_repo/acquisition").status_code == 200
        assert client.get("/repos/sample_repo/ast").status_code == 200
        idx_resp = client.get("/repos/sample_repo/index")
        assert idx_resp.status_code == 200
        assert idx_resp.json()["stats"]["total_chunks"] > 0
        assert len(idx_resp.json()["chunks"]) > 0

        search_resp = client.post(
            "/repos/sample_repo/search",
            json={"query": "where is STRIPE_WEBHOOK_SECRET validated?", "top_k": 3},
        )
        assert search_resp.status_code == 200
        hits = search_resp.json()["hits"]
        assert hits[0]["file_path"] == "src/billing/stripe_webhook.ts"


def test_async_worker_queue_via_fastapi_ingest(tmp_path: Path) -> None:
    import time

    settings = Settings(
        NAV_DATA_DIR=tmp_path / "data",
        NAV_EPHEMERAL_ROOT=tmp_path / "ws",
        NAV_LLM_PROVIDER="offline",
        NAV_EMBEDDING_PROVIDER="offline",
        NAV_VECTOR_BACKEND="sqlite_numpy",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        resp = client.post(
            "/ingest",
            json={
                "repo_url": str(FIXTURE_REPO),
                "acquisition_mode": "local_path",
                "include_churn": False,
            },
        )
        assert resp.status_code == 202
        job_id = resp.json()["job_id"]

        final = None
        for _ in range(50):
            r = client.get(f"/jobs/{job_id}")
            assert r.status_code == 200
            final = r.json()
            if final["status"] in {"COMPLETED", "FAILED"}:
                break
            time.sleep(0.1)

        assert final is not None
        assert final["status"] == "COMPLETED"
        assert final["progress_pct"] == 100
        assert len(final["timings"]) == 5

