"""FastAPI server for the Codebase Onboarding Navigator pipeline."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from onboarding_navigator.api.ui import DASHBOARD_HTML
from onboarding_navigator.config import Settings
from onboarding_navigator.models import (
    ArchitectureMapResponse,
    AskRequest,
    AskResponse,
    AuthLoginRequest,
    AuthGitHubTokenRequest,
    AuthRegisterRequest,
    AuthResponse,
    AuthUser,
    FileConnectionPanel,
    GuidedWalkthrough,
    IngestRequest,
    JobRecord,
    SearchResponse,
)
from onboarding_navigator.pipeline.orchestrator import IngestionOrchestrator
from onboarding_navigator.retrieval.architecture_map import (
    build_architecture_map,
    build_file_connections,
    build_guided_walkthroughs,
)
from onboarding_navigator.retrieval.qa import HybridGraphRAGService
from onboarding_navigator.retrieval.search import HybridSearchService
from onboarding_navigator.storage.auth_store import AuthStore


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
        job_store=orchestrator.job_store,
    )
    qa_service = HybridGraphRAGService(
        search_service=search_service,
        graph_store=orchestrator.graph_store,
        job_store=orchestrator.job_store,
        llm_client=orchestrator.llm_client,
    )
    auth_store = AuthStore(cfg.data_dir)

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
    app.state.qa_service = qa_service
    app.state.auth_store = auth_store
    app.state.oauth_tokens: dict[str, str] = {}
    app.state.oauth_next_urls: dict[str, str] = {}

    def _extract_auth_token(request: Request) -> str:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()
        return request.headers.get("x-auth-token", "").strip()

    def _safe_next_url(next_url: str | None) -> str:
        if not next_url:
            return "/"
        parsed = urlparse(next_url)
        if not parsed.scheme and next_url.startswith("/"):
            return next_url
        if parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost"}:
            return next_url
        return "/"

    @app.get("/", response_class=HTMLResponse)
    async def dashboard() -> HTMLResponse:
        return HTMLResponse(DASHBOARD_HTML)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/auth/register", response_model=AuthResponse, status_code=201)
    async def auth_register(body: AuthRegisterRequest) -> AuthResponse:
        try:
            user_dict = auth_store.register_local_user(
                email=body.email, name=body.name, password=body.password
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        token = auth_store.create_session(user_dict["user_id"])
        return AuthResponse(token=token, user=AuthUser(**user_dict))

    @app.post("/auth/login", response_model=AuthResponse)
    async def auth_login(body: AuthLoginRequest) -> AuthResponse:
        try:
            user_dict = auth_store.authenticate_local_user(
                email=body.email, password=body.password
            )
        except ValueError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        token = auth_store.create_session(user_dict["user_id"])
        return AuthResponse(token=token, user=AuthUser(**user_dict))

    @app.get("/auth/me")
    async def auth_me(request: Request) -> dict[str, Any]:
        token = _extract_auth_token(request)
        session = auth_store.get_session(token)
        if session is None:
            raise HTTPException(status_code=401, detail="Not authenticated")
        user_dict, oauth_session = session
        return {
            "user": AuthUser(**user_dict).model_dump(),
            "oauth_session": oauth_session,
        }

    @app.post("/auth/logout")
    async def auth_logout(request: Request) -> dict[str, str]:
        token = _extract_auth_token(request)
        auth_store.revoke_session(token)
        return {"status": "signed_out"}

    @app.post("/auth/github/token", response_model=AuthResponse)
    async def auth_github_token(body: AuthGitHubTokenRequest) -> AuthResponse:
        gh_tok = body.token.strip()
        if not gh_tok:
            raise HTTPException(status_code=400, detail="GitHub token is required")
        try:
            gh_profile = await orchestrator.github_client.get_oauth_user(gh_tok)
        except Exception as exc:
            raise HTTPException(
                status_code=401, detail=f"Invalid GitHub token: {exc}"
            ) from exc
        gh_login = gh_profile.get("login")
        if not gh_login:
            raise HTTPException(status_code=401, detail="Could not resolve GitHub account")
        session_id = uuid.uuid4().hex[:16]
        app.state.oauth_tokens[session_id] = gh_tok
        user_dict = auth_store.upsert_github_user(
            login=gh_login,
            name=gh_profile.get("name"),
            email=gh_profile.get("email"),
            avatar_url=gh_profile.get("avatar_url"),
        )
        auth_token = auth_store.create_session(user_dict["user_id"], oauth_session=session_id)
        return AuthResponse(
            token=auth_token, user=AuthUser(**user_dict), oauth_session=session_id
        )

    @app.get("/auth/github/login")
    async def github_oauth_login(
        state: str | None = None, next_url: str | None = None
    ) -> dict[str, str]:
        state_key = state or f"nav_{uuid.uuid4().hex[:12]}"
        if next_url:
            app.state.oauth_next_urls[state_key] = _safe_next_url(next_url)
        try:
            url = orchestrator.github_client.get_oauth_authorize_url(state=state_key)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"authorize_url": url}

    @app.get("/auth/github/callback")
    async def github_oauth_callback(
        request: Request,
        code: str | None = Query(default=None),
        state: str = Query(default=""),
        error: str | None = Query(default=None),
        error_description: str | None = Query(default=None),
    ) -> Any:
        from urllib.parse import quote_plus

        accept = request.headers.get("accept", "")
        target_base = app.state.oauth_next_urls.pop(state, "/")
        if error or not code:
            msg = error_description or error or "GitHub OAuth authorization did not return a code."
            if "text/html" in accept and target_base != "/":
                sep = "&" if "?" in target_base else "?"
                return RedirectResponse(url=f"{target_base}{sep}auth_error={quote_plus(msg)}")
            raise HTTPException(status_code=400, detail=msg)

        try:
            token_data = await orchestrator.github_client.exchange_oauth_code(code)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        access_token = token_data.get("access_token")
        session_id = ""
        auth_token = ""
        user_dict: dict[str, Any] | None = None
        if access_token:
            session_id = uuid.uuid4().hex[:16]
            app.state.oauth_tokens[session_id] = access_token
            gh_login = "github_user"
            gh_name: str | None = None
            gh_email: str | None = None
            gh_avatar: str | None = None
            try:
                gh_profile = await orchestrator.github_client.get_oauth_user(access_token)
                gh_login = gh_profile.get("login") or gh_login
                gh_name = gh_profile.get("name")
                gh_email = gh_profile.get("email")
                gh_avatar = gh_profile.get("avatar_url")
            except Exception:
                pass
            user_dict = auth_store.upsert_github_user(
                login=gh_login, name=gh_name, email=gh_email, avatar_url=gh_avatar
            )
            auth_token = auth_store.create_session(
                user_dict["user_id"], oauth_session=session_id
            )
        if "text/html" in accept and session_id:
            sep = "&" if "?" in target_base else "?"
            return RedirectResponse(
                url=f"{target_base}{sep}auth_token={auth_token}&oauth_session={session_id}"
            )
        return {
            "token_type": token_data.get("token_type"),
            "scope": token_data.get("scope"),
            "has_access_token": bool(access_token),
            "oauth_session": session_id or None,
            "auth_token": auth_token or None,
            "user": user_dict,
        }

    @app.post("/ingest", response_model=JobRecord, status_code=202)
    async def ingest_repo(
        request: IngestRequest, oauth_session: str | None = Query(default=None)
    ) -> JobRecord:
        if oauth_session and not request.github_token:
            tok = app.state.oauth_tokens.get(oauth_session)
            if tok:
                request = request.model_copy(update={"github_token": tok})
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

    @app.get("/repos/{repo_id:path}/acquisition")
    async def get_repo_acquisition(repo_id: str) -> dict[str, Any]:
        data = orchestrator.job_store.load_artifact(repo_id, "acquisition")
        if data is None:
            raise HTTPException(status_code=404, detail="Acquisition artifact not found")
        return data

    @app.get("/repos/{repo_id:path}/ast")
    async def get_repo_ast(repo_id: str) -> dict[str, Any]:
        data = orchestrator.job_store.load_artifact(repo_id, "ast_parse")
        if data is None:
            raise HTTPException(status_code=404, detail="AST parse artifact not found")
        return data

    @app.get("/repos/{repo_id:path}/index")
    async def get_repo_index(repo_id: str, limit: int = 50) -> dict[str, Any]:
        stats = orchestrator.job_store.load_artifact(repo_id, "index_stats")
        if stats is None:
            raise HTTPException(status_code=404, detail="Index stats not found")
        chunks = orchestrator.lexical_store.list_repo_chunks(repo_id, limit=limit)
        return {"stats": stats, "chunks": chunks}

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

    @app.get("/repos/{repo_id:path}/architecture-map", response_model=ArchitectureMapResponse)
    async def get_architecture_map(repo_id: str) -> ArchitectureMapResponse:
        if orchestrator.job_store.load_artifact(repo_id, "acquisition") is None:
            raise HTTPException(status_code=404, detail="Repository not indexed")
        return build_architecture_map(
            repo_id=repo_id,
            job_store=orchestrator.job_store,
            graph_store=orchestrator.graph_store,
        )

    @app.get("/repos/{repo_id:path}/walkthroughs", response_model=list[GuidedWalkthrough])
    async def get_walkthroughs(repo_id: str) -> list[GuidedWalkthrough]:
        if orchestrator.job_store.load_artifact(repo_id, "acquisition") is None:
            raise HTTPException(status_code=404, detail="Repository not indexed")
        return build_guided_walkthroughs(
            repo_id=repo_id,
            job_store=orchestrator.job_store,
            graph_store=orchestrator.graph_store,
        )

    @app.get("/repos/{repo_id:path}/file-connections", response_model=FileConnectionPanel)
    async def get_file_connections(
        repo_id: str, file_path: str = Query(..., description="Relative file path inside repo")
    ) -> FileConnectionPanel:
        panel = build_file_connections(
            repo_id=repo_id,
            file_path=file_path,
            job_store=orchestrator.job_store,
            graph_store=orchestrator.graph_store,
        )
        if panel is None:
            raise HTTPException(status_code=404, detail=f"File not found in graph: {file_path}")
        return panel

    @app.post("/repos/{repo_id:path}/ask", response_model=AskResponse)
    async def ask_repo(repo_id: str, body: AskRequest) -> AskResponse:
        if orchestrator.job_store.load_artifact(repo_id, "acquisition") is None:
            raise HTTPException(status_code=404, detail="Repository not indexed")
        return await qa_service.ask(repo_id=repo_id, query=body.query, top_k=body.top_k)

    return app


app = create_app()
