"""Asynchronous 5-stage pipeline orchestrator and background worker queue."""

from __future__ import annotations

import asyncio
import shutil
import time
import uuid
from pathlib import Path

from onboarding_navigator.config import Settings
from onboarding_navigator.models import (
    IngestRequest,
    JobRecord,
    JobStatus,
    StageTiming,
    utc_now,
)
from onboarding_navigator.pipeline.stage1_acquire import (
    _derive_repo_name,
    acquire_repository,
)
from onboarding_navigator.pipeline.stage2_ast import parse_repository
from onboarding_navigator.pipeline.stage3_graph import build_knowledge_graph
from onboarding_navigator.pipeline.stage4_summarize import summarize_repository
from onboarding_navigator.pipeline.stage5_index import index_repository
from onboarding_navigator.providers.embeddings import EmbeddingClient
from onboarding_navigator.providers.github import GitHubClient
from onboarding_navigator.providers.llm import LLMClient
from onboarding_navigator.storage.graph_store import GraphStore
from onboarding_navigator.storage.job_store import JobStore
from onboarding_navigator.storage.lexical_store import LexicalStore
from onboarding_navigator.storage.vector_store import VectorStore


class IngestionOrchestrator:
    """Coordinates the async worker queue and executes the 5 ingestion stages."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.settings.ensure_dirs()
        self.job_store = JobStore(self.settings.data_dir)
        self.graph_store = GraphStore(self.settings.data_dir)
        self.vector_store = VectorStore(
            self.settings.data_dir, backend=self.settings.vector_backend
        )
        self.lexical_store = LexicalStore(self.settings.data_dir)
        self.github_client = GitHubClient(self.settings)
        self.llm_client = LLMClient(self.settings)
        self.embedding_client = EmbeddingClient(self.settings)

        self._queue: asyncio.Queue[tuple[str, IngestRequest]] = asyncio.Queue()
        self._worker_task: asyncio.Task | None = None

    async def start_worker(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._worker_loop())

    async def stop_worker(self) -> None:
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    async def enqueue(self, request: IngestRequest) -> JobRecord:
        job_id = uuid.uuid4().hex[:12]
        repo_name = _derive_repo_name(request.repo_url)
        job = JobRecord(
            job_id=job_id,
            repo_url=request.repo_url,
            repo_name=repo_name,
            ref=request.ref,
            status=JobStatus.PENDING,
            current_stage="queued",
            progress_pct=0,
        )
        self.job_store.save_job(job)
        await self._queue.put((job_id, request))
        return job

    async def run_now(self, request: IngestRequest) -> JobRecord:
        """Execute all 5 stages directly (useful for CLI and deterministic tests)."""
        job_id = uuid.uuid4().hex[:12]
        repo_name = _derive_repo_name(request.repo_url)
        job = JobRecord(
            job_id=job_id,
            repo_url=request.repo_url,
            repo_name=repo_name,
            ref=request.ref,
            status=JobStatus.PENDING,
            current_stage="queued",
            progress_pct=0,
        )
        self.job_store.save_job(job)
        return await self._execute_job(job, request)

    async def _worker_loop(self) -> None:
        while True:
            job_id, request = await self._queue.get()
            try:
                job = self.job_store.get_job(job_id)
                if job is not None:
                    await self._execute_job(job, request)
            finally:
                self._queue.task_done()

    def _begin_stage(
        self, job: JobRecord, status: JobStatus, stage_name: str, pct: int
    ) -> StageTiming:
        job.status = status
        job.current_stage = stage_name
        job.progress_pct = pct
        job.updated_at = utc_now()
        timing = StageTiming(stage=stage_name)
        job.timings.append(timing)
        self.job_store.save_job(job)
        return timing

    def _end_stage(
        self, job: JobRecord, timing: StageTiming, start_perf: float, details: dict
    ) -> None:
        timing.finished_at = utc_now()
        timing.duration_ms = round((time.perf_counter() - start_perf) * 1000, 2)
        timing.details = details
        job.updated_at = utc_now()
        self.job_store.save_job(job)

    async def _execute_job(self, job: JobRecord, request: IngestRequest) -> JobRecord:
        workspace_to_cleanup: Path | None = None
        try:
            # Stage 1: Acquisition & Filtering
            t0 = time.perf_counter()
            timing = self._begin_stage(
                job, JobStatus.ACQUIRING, "stage1_acquisition", 10
            )
            acquisition = await acquire_repository(
                request=request,
                job_id=job.job_id,
                settings=self.settings,
                github_client=self.github_client,
            )
            workspace_to_cleanup = Path(acquisition.workspace_path)
            job.repo_name = acquisition.repo_name
            self.job_store.save_artifact(acquisition.repo_name, "acquisition", acquisition)
            self._end_stage(
                job,
                timing,
                t0,
                {
                    "kept_files": len(acquisition.files),
                    "filtered_out": acquisition.filtered_out,
                    "hot_files": len(acquisition.hot_files),
                    "method": acquisition.acquisition_method,
                },
            )

            # Stage 2: Multi-Language AST Parsing
            t0 = time.perf_counter()
            timing = self._begin_stage(job, JobStatus.PARSING, "stage2_ast_parsing", 30)
            parse_result = parse_repository(acquisition)
            self.job_store.save_artifact(acquisition.repo_name, "ast_parse", parse_result)
            self._end_stage(
                job,
                timing,
                t0,
                {
                    "parsed_files": len(parse_result.files),
                    "definitions": parse_result.total_definitions,
                    "references": parse_result.total_references,
                    "resolved_imports": parse_result.resolved_imports,
                    "unresolved_imports": parse_result.unresolved_imports,
                },
            )

            # Stage 3: Code Knowledge Graph Construction
            t0 = time.perf_counter()
            timing = self._begin_stage(
                job, JobStatus.GRAPHING, "stage3_knowledge_graph", 50
            )
            graph, graph_summary = build_knowledge_graph(acquisition, parse_result)
            self.graph_store.save_graph(acquisition.repo_name, graph, graph_summary)
            self._end_stage(
                job,
                timing,
                t0,
                {
                    "nodes": graph_summary.node_count,
                    "edges": graph_summary.edge_count,
                },
            )

            # Stage 4: Bottom-Up Hierarchical Summarization
            t0 = time.perf_counter()
            timing = self._begin_stage(
                job, JobStatus.SUMMARIZING, "stage4_summarization", 70
            )
            summarization = await summarize_repository(
                acquisition=acquisition,
                parse_result=parse_result,
                graph=graph,
                settings=self.settings,
                llm=self.llm_client,
            )
            self.job_store.save_artifact(
                acquisition.repo_name, "summarization", summarization
            )
            self._end_stage(
                job,
                timing,
                t0,
                {
                    "file_summaries": len(summarization.file_summaries),
                    "directory_summaries": len(summarization.directory_summaries),
                    "domains": len(summarization.domains),
                },
            )

            # Stage 5: Dual Indexing (Vector + Lexical)
            t0 = time.perf_counter()
            timing = self._begin_stage(job, JobStatus.INDEXING, "stage5_dual_index", 90)
            index_stats = await index_repository(
                repo_id=acquisition.repo_name,
                acquisition=acquisition,
                parse_result=parse_result,
                summarization=summarization,
                embedder=self.embedding_client,
                vector_store=self.vector_store,
                lexical_store=self.lexical_store,
            )
            self.job_store.save_artifact(acquisition.repo_name, "index_stats", index_stats)
            self._end_stage(
                job,
                timing,
                t0,
                {
                    "total_chunks": index_stats.total_chunks,
                    "vector_backend": index_stats.vector_backend,
                    "lexical_backend": index_stats.lexical_backend,
                },
            )

            job.status = JobStatus.COMPLETED
            job.current_stage = "completed"
            job.progress_pct = 100
            job.stats = {
                "files": len(acquisition.files),
                "definitions": parse_result.total_definitions,
                "graph_nodes": graph_summary.node_count,
                "graph_edges": graph_summary.edge_count,
                "domains": len(summarization.domains),
                "chunks": index_stats.total_chunks,
            }
            job.updated_at = utc_now()
            self.job_store.save_job(job)
            return job
        except Exception as exc:
            job.status = JobStatus.FAILED
            job.error = str(exc)
            job.updated_at = utc_now()
            self.job_store.save_job(job)
            return job
        finally:
            if (
                workspace_to_cleanup is not None
                and not self.settings.keep_workspace
                and workspace_to_cleanup.exists()
            ):
                shutil.rmtree(workspace_to_cleanup, ignore_errors=True)
