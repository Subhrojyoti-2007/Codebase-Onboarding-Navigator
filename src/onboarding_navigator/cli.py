"""CLI entry point for Codebase Onboarding Navigator."""

from __future__ import annotations

import asyncio

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from onboarding_navigator.config import Settings
from onboarding_navigator.models import AcquisitionMode, IngestRequest
from onboarding_navigator.pipeline.orchestrator import IngestionOrchestrator
from onboarding_navigator.retrieval.search import HybridSearchService

app = typer.Typer(help="Codebase Onboarding Navigator — 5-stage ingestion & search CLI")
console = Console()


@app.command()
def ingest(
    repo_url: str = typer.Argument(..., help="GitHub URL or local repository path"),
    ref: str | None = typer.Option(None, help="Branch, tag, or commit ref"),
    mode: AcquisitionMode = typer.Option(AcquisitionMode.AUTO, help="Acquisition mode"),
    no_churn: bool = typer.Option(False, help="Skip git log churn calculation"),
    token: str | None = typer.Option(None, help="GitHub PAT or OAuth token"),
) -> None:
    """Run the 5-stage ingestion & indexing pipeline on a repository."""
    settings = Settings()
    orchestrator = IngestionOrchestrator(settings)
    req = IngestRequest(
        repo_url=repo_url,
        ref=ref,
        acquisition_mode=mode,
        include_churn=not no_churn,
        github_token=token,
    )
    job = asyncio.run(orchestrator.run_now(req))
    console.print(f"[bold]Job {job.job_id}[/bold] ({job.repo_name}): {job.status.value}")
    if job.error:
        console.print(f"[red]Error:[/red] {job.error}")
        raise typer.Exit(code=1)
    table = Table(title="Stage Timings")
    table.add_column("Stage")
    table.add_column("Duration (ms)", justify="right")
    table.add_column("Details")
    for t in job.timings:
        table.add_row(t.stage, str(t.duration_ms), str(t.details))
    console.print(table)


@app.command()
def graph(repo_id: str = typer.Argument(..., help="Repository identifier (e.g. owner/repo)")) -> None:
    """Display keystone files and graph metrics for an indexed repository."""
    orchestrator = IngestionOrchestrator(Settings())
    summary = orchestrator.graph_store.load_summary(repo_id)
    if summary is None:
        console.print(f"[red]No graph found for {repo_id}[/red]")
        raise typer.Exit(code=1)
    console.print(
        f"[bold]{summary.repo_name}[/bold] — Nodes: {summary.node_count}, Edges: {summary.edge_count}"
    )
    table = Table(title="Top Foundational Files (PageRank)")
    table.add_column("File")
    table.add_column("PageRank", justify="right")
    table.add_column("In-Deg", justify="right")
    table.add_column("Out-Deg", justify="right")
    table.add_column("Betweenness", justify="right")
    for fm in summary.keystone_report.foundational_pagerank[:8]:
        table.add_row(
            fm.file_path,
            f"{fm.pagerank:.4f}",
            str(fm.in_degree),
            str(fm.out_degree),
            f"{fm.betweenness:.4f}",
        )
    console.print(table)


@app.command()
def domains(repo_id: str = typer.Argument(..., help="Repository identifier")) -> None:
    """Display clustered architecture domains and overview."""
    orchestrator = IngestionOrchestrator(Settings())
    data = orchestrator.job_store.load_artifact(repo_id, "summarization")
    if data is None:
        console.print(f"[red]No domains found for {repo_id}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[bold]Overview:[/bold] {data.get('architecture_overview', '')}\n")
    for dom in data.get("domains", []):
        console.print(f"[cyan]{dom['name']}[/cyan] ({len(dom['files'])} files): {dom['description']}")


@app.command()
def search(
    repo_id: str = typer.Argument(..., help="Repository identifier"),
    query: str = typer.Argument(..., help="Semantic or exact identifier query"),
    top_k: int = typer.Option(5, help="Number of results"),
) -> None:
    """Run hybrid vector + BM25 lexical search over an indexed repository."""
    orchestrator = IngestionOrchestrator(Settings())
    svc = HybridSearchService(
        embedder=orchestrator.embedding_client,
        vector_store=orchestrator.vector_store,
        lexical_store=orchestrator.lexical_store,
        graph_store=orchestrator.graph_store,
    )
    resp = asyncio.run(svc.search(repo_id=repo_id, query=query, top_k=top_k))
    for i, hit in enumerate(resp.hits, start=1):
        console.print(
            f"\n[bold]{i}. {hit.file_path}:{hit.start_line}-{hit.end_line}[/bold] "
            f"[{hit.domain_name}] symbol={hit.symbol_name} "
            f"(rrf={hit.score}, vec={hit.vector_rank}, lex={hit.lexical_rank})"
        )
        console.print(hit.snippet[:300])


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the FastAPI async ingestion server."""
    uvicorn.run("onboarding_navigator.api.app:app", host=host, port=port, reload=False)
