"""FastAPI server for the Codebase Onboarding Navigator pipeline."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from onboarding_navigator.config import Settings
from onboarding_navigator.models import IngestRequest, JobRecord, SearchResponse
from onboarding_navigator.pipeline.orchestrator import IngestionOrchestrator
from onboarding_navigator.retrieval.search import HybridSearchService


class SearchQueryRequest(BaseModel):
    query: str
    top_k: int = 8
    domain_filter: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    orchestrator = IngestionOrchestrator(cfg)
    search_service = HybridSearchService(
        embedder=orchestrator.embedding_client,
        vector_store=orchestrator.vector_store,
        lexical_store=orchestrator.lexical_store,
        graph_store=orchestrator.graph_store,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await orchestrator.start_worker()
        try:
            yield
        finally:
            await orchestrator.stop_worker()

    app = FastAPI(
        title="Codebase Onboarding Navigator",
        version="0.1.0",
        description="5-stage async repository ingestion, AST knowledge graph, summarization, and dual indexing.",
        lifespan=lifespan,
    )
    app.state.orchestrator = orchestrator
    app.state.search_service = search_service

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/auth/github/login")
    async def github_oauth_login(state: str = "nav_oauth") -> dict[str, str]:
        try:
            url = orchestrator.github_client.get_oauth_authorize_url(state=state)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"authorize_url": url}

    @app.get("/auth/github/callback")
    async def github_oauth_callback(code: str = Query(...)) -> dict[str, Any]:
        try:
            token_data = await orchestrator.github_client.exchange_oauth_code(code)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "token_type": token_data.get("token_type"),
            "scope": token_data.get("scope"),
            "has_access_token": bool(token_data.get("access_token")),
        }

    @app.post("/ingest", response_model=JobRecord, status_code=202)
    async def ingest_repo(request: IngestRequest) -> JobRecord:
        return await orchestrator.enqueue(request)

    @app.get("/jobs", response_model=list[JobRecord])
    async def list_jobs(limit: int = 50) -> list[JobRecord]:
        return orchestrator.job_store.list_jobs(limit=limit)

    @app.get("/jobs/{job_id}", response_model=JobRecord)
    async def get_job(job_id: str) -> JobRecord:
        job = orchestrator.job_store.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return job

    @app.get("/repos/{repo_id:path}/graph")
    async def get_repo_graph(repo_id: str) -> dict[str, Any]:
        summary = orchestrator.graph_store.load_summary(repo_id)
        if summary is None:
            raise HTTPException(status_code=404, detail="Repository graph not found")
        subgraph = orchestrator.graph_store.export_file_subgraph(repo_id)
        return {
            "summary": summary.model_dump(),
            "file_graph": subgraph,
        }

    @app.get("/repos/{repo_id:path}/domains")
    async def get_repo_domains(repo_id: str) -> dict[str, Any]:
        data = orchestrator.job_store.load_artifact(repo_id, "summarization")
        if data is None:
            raise HTTPException(status_code=404, detail="Summarization artifact not found")
        return data

    @app.post("/repos/{repo_id:path}/search", response_model=SearchResponse)
    async def search_repo(repo_id: str, body: SearchQueryRequest) -> SearchResponse:
        return await search_service.search(
            repo_id=repo_id,
            query=body.query,
            top_k=body.top_k,
            domain_filter=body.domain_filter,
        )

    return app


app = create_app()
