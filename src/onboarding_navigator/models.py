"""Typed schemas across all five stages of the ingestion & indexing pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobStatus(str, Enum):
    PENDING = "PENDING"
    ACQUIRING = "ACQUIRING"
    PARSING = "PARSING"
    GRAPHING = "GRAPHING"
    SUMMARIZING = "SUMMARIZING"
    INDEXING = "INDEXING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class AcquisitionMode(str, Enum):
    AUTO = "auto"
    GIT_CLONE = "git_clone"
    GITHUB_TARBALL = "github_tarball"
    LOCAL_PATH = "local_path"


class IngestRequest(BaseModel):
    repo_url: str
    ref: str | None = None
    acquisition_mode: AcquisitionMode = AcquisitionMode.AUTO
    include_churn: bool = True
    churn_commit_limit: int = 500
    github_token: str | None = None
    installation_id: int | None = None


class StageTiming(BaseModel):
    stage: str
    started_at: datetime = Field(default_factory=utc_now)
    finished_at: datetime | None = None
    duration_ms: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class JobRecord(BaseModel):
    job_id: str
    repo_url: str
    repo_name: str
    ref: str | None = None
    status: JobStatus = JobStatus.PENDING
    current_stage: str = "queued"
    progress_pct: int = 0
    error: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    timings: list[StageTiming] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Stage 1: Repository Acquisition & Filtering
# ---------------------------------------------------------------------------


class ChurnStats(BaseModel):
    commit_count: int = 0
    lines_added: int = 0
    lines_deleted: int = 0
    is_hot: bool = False


class AcquiredFile(BaseModel):
    rel_path: str
    language: str
    size_bytes: int
    line_count: int
    sha256: str
    churn: ChurnStats = Field(default_factory=ChurnStats)


class AcquisitionResult(BaseModel):
    repo_name: str
    workspace_path: str
    acquisition_method: str
    commit_sha: str | None = None
    total_scanned: int = 0
    filtered_out: int = 0
    filter_reasons: dict[str, int] = Field(default_factory=dict)
    files: list[AcquiredFile] = Field(default_factory=list)
    hot_files: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Stage 2: Multi-Language AST Parsing
# ---------------------------------------------------------------------------


class SymbolKind(str, Enum):
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    INTERFACE = "interface"
    TYPE_ALIAS = "type_alias"
    STRUCT = "struct"
    ROUTE = "route"
    DB_MODEL = "db_model"
    CONSTANT = "constant"


class SymbolDef(BaseModel):
    symbol_id: str
    file_path: str
    name: str
    qualified_name: str
    kind: SymbolKind
    start_line: int
    end_line: int
    signature: str = ""
    docstring: str = ""
    decorators: list[str] = Field(default_factory=list)
    route_method: str | None = None
    route_path: str | None = None
    table_name: str | None = None
    parent_symbol: str | None = None


class ImportStatement(BaseModel):
    raw_specifier: str
    imported_names: list[str] = Field(default_factory=list)
    is_default: bool = False
    is_namespace: bool = False
    resolved_file: str | None = None
    via_barrel: str | None = None


class ReferenceRecord(BaseModel):
    source_file: str
    source_symbol: str | None = None
    edge_kind: str  # IMPORTS | CALLS | EXTENDS | IMPLEMENTS | EXPOSES_ROUTE | READS_TABLE
    target_name: str
    target_file: str | None = None
    target_symbol: str | None = None
    line: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExportRecord(BaseModel):
    exported_name: str
    local_name: str | None = None
    reexport_source: str | None = None
    resolved_source_file: str | None = None
    is_default: bool = False
    is_star: bool = False


class FileParseResult(BaseModel):
    file_path: str
    language: str
    definitions: list[SymbolDef] = Field(default_factory=list)
    imports: list[ImportStatement] = Field(default_factory=list)
    exports: list[ExportRecord] = Field(default_factory=list)
    references: list[ReferenceRecord] = Field(default_factory=list)
    identifiers: list[str] = Field(default_factory=list)
    string_literals: list[str] = Field(default_factory=list)
    route_strings: list[str] = Field(default_factory=list)
    parse_errors: int = 0


class ParseResult(BaseModel):
    repo_name: str
    files: dict[str, FileParseResult] = Field(default_factory=dict)
    total_definitions: int = 0
    total_references: int = 0
    resolved_imports: int = 0
    unresolved_imports: int = 0


# ---------------------------------------------------------------------------
# Stage 3: Code Knowledge Graph Construction
# ---------------------------------------------------------------------------


class GraphNodeKind(str, Enum):
    REPOSITORY = "Repository"
    DIRECTORY = "Directory"
    FILE = "File"
    SYMBOL = "Symbol"
    ROUTE = "Route"
    TABLE = "Table"


class GraphEdgeKind(str, Enum):
    CONTAINS = "CONTAINS"
    IMPORTS = "IMPORTS"
    CALLS = "CALLS"
    EXTENDS = "EXTENDS"
    IMPLEMENTS = "IMPLEMENTS"
    EXPOSES_ROUTE = "EXPOSES_ROUTE"
    READS_TABLE = "READS_TABLE"


class FileMetrics(BaseModel):
    file_path: str
    in_degree: int = 0
    out_degree: int = 0
    pagerank: float = 0.0
    betweenness: float = 0.0
    churn_commits: int = 0
    is_hot: bool = False
    roles: list[str] = Field(default_factory=list)


class KeystoneReport(BaseModel):
    foundational_pagerank: list[FileMetrics] = Field(default_factory=list)
    orchestrators_out_degree: list[FileMetrics] = Field(default_factory=list)
    bridges_betweenness: list[FileMetrics] = Field(default_factory=list)
    hot_files: list[FileMetrics] = Field(default_factory=list)


class KnowledgeGraphSummary(BaseModel):
    repo_name: str
    node_count: int
    edge_count: int
    node_counts_by_kind: dict[str, int] = Field(default_factory=dict)
    edge_counts_by_kind: dict[str, int] = Field(default_factory=dict)
    keystone_report: KeystoneReport


# ---------------------------------------------------------------------------
# Stage 4: Bottom-Up Hierarchical Summarization
# ---------------------------------------------------------------------------


class FileSummary(BaseModel):
    file_path: str
    responsibility: str
    inputs_outputs: str
    side_effects: str
    key_symbols: list[str] = Field(default_factory=list)
    content_hash: str = ""
    model_used: str = "offline"


class DirectorySummary(BaseModel):
    dir_path: str
    role: str
    child_files: list[str] = Field(default_factory=list)
    child_dirs: list[str] = Field(default_factory=list)
    model_used: str = "offline"


class ArchitectureDomain(BaseModel):
    domain_id: str
    name: str
    description: str
    files: list[str] = Field(default_factory=list)
    keystone_files: list[str] = Field(default_factory=list)
    exposed_routes: list[str] = Field(default_factory=list)


class SummarizationResult(BaseModel):
    repo_name: str
    file_summaries: dict[str, FileSummary] = Field(default_factory=dict)
    directory_summaries: dict[str, DirectorySummary] = Field(default_factory=dict)
    domains: list[ArchitectureDomain] = Field(default_factory=list)
    architecture_overview: str = ""


# ---------------------------------------------------------------------------
# Stage 5: Dual Indexing (Vector + Lexical) & Hybrid Search
# ---------------------------------------------------------------------------


class CodeChunk(BaseModel):
    chunk_id: str
    repo_id: str
    file_path: str
    domain_name: str = "Core"
    symbol_name: str | None = None
    symbol_kind: str | None = None
    start_line: int
    end_line: int
    file_summary: str = ""
    header_text: str
    code_text: str
    embedding_text: str
    identifiers: list[str] = Field(default_factory=list)
    route_strings: list[str] = Field(default_factory=list)
    string_literals: list[str] = Field(default_factory=list)


class IndexingStats(BaseModel):
    repo_id: str
    total_chunks: int
    vector_backend: str
    lexical_backend: str
    embedding_dim: int
    embedding_provider: str = "offline"


class SearchHit(BaseModel):
    chunk_id: str
    file_path: str
    symbol_name: str | None = None
    symbol_kind: str | None = None
    domain_name: str = "Core"
    start_line: int
    end_line: int
    score: float
    vector_rank: int | None = None
    lexical_rank: int | None = None
    file_summary: str = ""
    snippet: str = ""
    graph_neighbors: list[str] = Field(default_factory=list)


class SearchResponse(BaseModel):
    repo_id: str
    query: str
    hits: list[SearchHit] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Interactive Architecture Map, Walkthroughs & File Connections
# ---------------------------------------------------------------------------


class MapEntryPoint(BaseModel):
    entry_id: str
    kind: str  # http_route | nextjs_page | cli_command | cron_job | main_entrypoint | queue_consumer
    label: str
    file_path: str
    symbol_name: str | None = None
    line: int = 1
    domain_id: str = ""
    module_id: str = ""


class MapIntegration(BaseModel):
    integration_id: str
    name: str
    category: str  # payments | database | cache | auth | messaging | http | framework
    used_by_files: list[str] = Field(default_factory=list)


class MapFileNode(BaseModel):
    file_path: str
    label: str
    module_id: str
    domain_id: str
    role: str  # controller | service | model | utility | bridge
    language: str = "text"
    line_count: int = 0
    summary: str = ""
    symbols: list[str] = Field(default_factory=list)
    entry_points: list[str] = Field(default_factory=list)
    external_integrations: list[str] = Field(default_factory=list)
    pagerank: float = 0.0
    in_degree: int = 0
    out_degree: int = 0
    is_hot: bool = False


class MapModuleNode(BaseModel):
    module_id: str
    dir_path: str
    label: str
    domain_id: str
    summary: str = ""
    file_count: int = 0
    files: list[str] = Field(default_factory=list)
    entry_points: list[MapEntryPoint] = Field(default_factory=list)
    integrations: list[str] = Field(default_factory=list)


class MapDomainNode(BaseModel):
    domain_id: str
    name: str
    description: str = ""
    file_count: int = 0
    modules: list[str] = Field(default_factory=list)
    keystone_files: list[str] = Field(default_factory=list)
    entry_points_count: int = 0
    integrations: list[str] = Field(default_factory=list)


class MapEdge(BaseModel):
    source: str
    target: str
    kind: str = "DEPENDS_ON"
    weight: int = 1
    sample_labels: list[str] = Field(default_factory=list)


class ArchitectureMapResponse(BaseModel):
    repo_id: str
    domains: list[MapDomainNode] = Field(default_factory=list)
    domain_edges: list[MapEdge] = Field(default_factory=list)
    modules: list[MapModuleNode] = Field(default_factory=list)
    module_edges: list[MapEdge] = Field(default_factory=list)
    files: list[MapFileNode] = Field(default_factory=list)
    file_edges: list[MapEdge] = Field(default_factory=list)
    entry_points: list[MapEntryPoint] = Field(default_factory=list)
    integrations: list[MapIntegration] = Field(default_factory=list)


class ConnectionItem(BaseModel):
    file_path: str
    edge_kind: str
    invoked_symbols: list[str] = Field(default_factory=list)
    role: str = "utility"
    weight: int = 1


class FileConnectionPanel(BaseModel):
    repo_id: str
    file_path: str
    domain_name: str
    role: str
    plain_english_role: str
    upstream_callers: list[ConnectionItem] = Field(default_factory=list)
    downstream_internal: list[ConnectionItem] = Field(default_factory=list)
    downstream_external: list[str] = Field(default_factory=list)
    blast_radius_upstream: list[str] = Field(default_factory=list)
    blast_radius_downstream: list[str] = Field(default_factory=list)
    mermaid_sequence: str = ""
    github_url: str | None = None


class WalkthroughStep(BaseModel):
    step_index: int
    file_path: str
    role: str
    summary: str
    edge_from_prev: str | None = None


class GuidedWalkthrough(BaseModel):
    walkthrough_id: str
    title: str
    entry_point: MapEntryPoint
    steps: list[WalkthroughStep] = Field(default_factory=list)
    mermaid_sequence: str = ""


# ---------------------------------------------------------------------------
# Hybrid GraphRAG Q&A Engine ("Where is X Handled?")
# ---------------------------------------------------------------------------


class QueryDecomposition(BaseModel):
    raw_query: str
    intent: str  # locate_logic | trace_flow | explain_architecture
    keywords: list[str] = Field(default_factory=list)
    expanded_terms: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    symbol_name: str | None = None
    verified: bool = True
    github_url: str | None = None


class GraphExpansionNode(BaseModel):
    file_path: str
    hop: int
    relation: str
    via_file: str
    role: str = "utility"
    summary: str = ""


class AskRequest(BaseModel):
    query: str
    top_k: int = 6


class AskResponse(BaseModel):
    repo_id: str
    decomposition: QueryDecomposition
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    retrieved_chunks: list[SearchHit] = Field(default_factory=list)
    graph_expanded_nodes: list[GraphExpansionNode] = Field(default_factory=list)
    model_used: str = "offline-synthesizer"


# ---------------------------------------------------------------------------
# User Authentication & Sessions
# ---------------------------------------------------------------------------


class AuthUser(BaseModel):
    user_id: str
    email: str
    name: str
    provider: str = "local"
    github_login: str | None = None
    avatar_url: str | None = None
    created_at: str


class AuthRegisterRequest(BaseModel):
    email: str
    name: str = ""
    password: str


class AuthLoginRequest(BaseModel):
    email: str
    password: str


class AuthGitHubTokenRequest(BaseModel):
    token: str


class AuthResponse(BaseModel):
    token: str
    user: AuthUser
    oauth_session: str | None = None
