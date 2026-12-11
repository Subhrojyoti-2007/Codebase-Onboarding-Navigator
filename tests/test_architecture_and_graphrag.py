"""Tests for Interactive 3-Level Architecture Map, Walkthroughs, File Connections, and Hybrid GraphRAG Q&A."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from onboarding_navigator.api.app import create_app
from onboarding_navigator.config import Settings
from onboarding_navigator.models import AcquisitionMode, IngestRequest, JobStatus
from onboarding_navigator.retrieval.qa import decompose_query, verify_citations

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"


def test_query_decomposition_and_citation_verification() -> None:
    dec = decompose_query("Where is rate limiting enforced for API keys?")
    assert dec.intent == "locate_logic"
    assert "rate" in dec.keywords
    assert "429" in dec.expanded_terms or "rateLimit" in dec.expanded_terms

    dec_trace = decompose_query("How does an incoming request flow through the gateway?")
    assert dec_trace.intent == "trace_flow"

    # Citation verifier must verify valid ranges and flag hallucinated files/lines
    cites = verify_citations(
        raw_text="See `src/billing/stripe_webhook.ts:5-11` and `fake/missing.ts:10-20` and `src/main.ts:1-999`.",
        retrieved_chunks=[],
        file_line_counts={"src/billing/stripe_webhook.ts": 18, "src/main.ts": 8},
        repo_id="acme/sample-repo",
        commit_sha="deadbeef",
    )
    by_path = {c.file_path: c for c in cites}
    assert by_path["src/billing/stripe_webhook.ts"].verified is True
    assert (
        by_path["src/billing/stripe_webhook.ts"].github_url
        == "https://github.com/acme/sample-repo/blob/deadbeef/src/billing/stripe_webhook.ts#L5-L11"
    )
    assert by_path["fake/missing.ts"].verified is False
    assert by_path["src/main.ts"].verified is False
    assert by_path["src/main.ts"].end_line == 8


def test_architecture_map_walkthroughs_connections_and_ask_e2e(tmp_path: Path) -> None:
    settings = Settings(
        NAV_DATA_DIR=tmp_path / "data",
        NAV_EPHEMERAL_ROOT=tmp_path / "ws",
        NAV_LLM_PROVIDER="offline",
        NAV_EMBEDDING_PROVIDER="offline",
        NAV_VECTOR_BACKEND="sqlite_numpy",
    )
    app = create_app(settings)
    with TestClient(app) as client:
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

        # 1. Architecture Map (3 levels)
        map_resp = client.get("/repos/sample_repo/architecture-map")
        assert map_resp.status_code == 200
        amap = map_resp.json()
        assert 4 <= len(amap["domains"]) <= 8
        assert len(amap["modules"]) >= 4
        assert len(amap["files"]) >= 10
        assert any(ep["kind"] == "http_route" for ep in amap["entry_points"])
        assert any(ep["kind"] == "main_entrypoint" for ep in amap["entry_points"])

        # 2. Guided Walkthroughs
        wt_resp = client.get("/repos/sample_repo/walkthroughs")
        assert wt_resp.status_code == 200
        wts = wt_resp.json()
        assert len(wts) >= 2
        assert wts[0]["mermaid_sequence"].startswith("sequenceDiagram")

        # 3. File Connection Panel + 2-hop Blast Radius
        conn_resp = client.get(
            "/repos/sample_repo/file-connections",
            params={"file_path": "src/billing/stripe_webhook.ts"},
        )
        assert conn_resp.status_code == 200
        conn = conn_resp.json()
        upstream_files = {u["file_path"] for u in conn["upstream_callers"]}
        downstream_files = {d["file_path"] for d in conn["downstream_internal"]}
        assert "src/api/gateway.ts" in upstream_files
        assert "src/utils/logger.ts" in downstream_files
        # 2-hop blast radius should reach src/main.ts via src/api/gateway.ts
        assert "src/main.ts" in conn["blast_radius_upstream"]
        assert conn["mermaid_sequence"].startswith("sequenceDiagram")

        # 4. Hybrid GraphRAG Q&A ("Where is X Handled?")
        ask_resp = client.post(
            "/repos/sample_repo/ask",
            json={"query": "Where is STRIPE_WEBHOOK_SECRET validated?", "top_k": 5},
        )
        assert ask_resp.status_code == 200
        ask = ask_resp.json()
        assert ask["decomposition"]["intent"] == "locate_logic"
        assert "STRIPE_WEBHOOK_SECRET" in ask["decomposition"]["keywords"]
        assert any(
            c["file_path"] == "src/billing/stripe_webhook.ts" and c["verified"] is True
            for c in ask["citations"]
        )
        # Graph expansion must surface the upstream wiring file src/api/gateway.ts
        expanded_files = {n["file_path"] for n in ask["graph_expanded_nodes"]}
        assert "src/api/gateway.ts" in expanded_files
