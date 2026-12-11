"""Stage 5: Dual Indexing (AST-Boundary Semantic Vector Index + BM25 Lexical Index)."""

from __future__ import annotations

from pathlib import Path

from onboarding_navigator.models import (
    AcquisitionResult,
    CodeChunk,
    IndexingStats,
    ParseResult,
    SummarizationResult,
    SymbolDef,
    SymbolKind,
)
from onboarding_navigator.providers.embeddings import EmbeddingClient
from onboarding_navigator.storage.lexical_store import LexicalStore
from onboarding_navigator.storage.vector_store import VectorStore

_TOP_LEVEL_CHUNK_KINDS = {
    SymbolKind.CLASS,
    SymbolKind.FUNCTION,
    SymbolKind.INTERFACE,
    SymbolKind.TYPE_ALIAS,
    SymbolKind.STRUCT,
    SymbolKind.ROUTE,
    SymbolKind.DB_MODEL,
}


def chunk_file_by_ast_boundaries(
    repo_id: str,
    file_path: str,
    code_text: str,
    domain_name: str,
    file_summary: str,
    definitions: list[SymbolDef],
    identifiers: list[str],
    route_strings: list[str],
    string_literals: list[str],
) -> list[CodeChunk]:
    """Split a file strictly along AST symbol boundaries (never arbitrary character splits)."""
    lines = code_text.splitlines()
    if not lines:
        return []

    top_defs = sorted(
        [
            d
            for d in definitions
            if d.parent_symbol is None and d.kind in _TOP_LEVEL_CHUNK_KINDS
        ],
        key=lambda d: (d.start_line, d.end_line),
    )

    chunks: list[CodeChunk] = []
    covered_lines: set[int] = set()

    # Deduplicate overlapping outer ranges (e.g., decorated route inside top_defs)
    non_overlapping: list[SymbolDef] = []
    last_end = 0
    for d in top_defs:
        if d.start_line <= last_end:
            continue
        non_overlapping.append(d)
        last_end = max(last_end, d.end_line)

    for idx, sym in enumerate(non_overlapping):
        start = max(1, sym.start_line)
        end = min(len(lines), sym.end_line)
        for ln in range(start, end + 1):
            covered_lines.add(ln)
        snippet = "\n".join(lines[start - 1 : end])
        header = (
            f"File: {file_path} | Domain: {domain_name} | "
            f"Summary: {file_summary} | "
            f"Symbol: {sym.kind.value} {sym.name} (L{start}-L{end})"
        )
        chunk_routes = [sym.route_path] if sym.route_path else route_strings
        chunk_idents = [tok for tok in identifiers if tok in snippet] or identifiers[:20]
        chunk_lits = [lit for lit in string_literals if lit in snippet]
        chunks.append(
            CodeChunk(
                chunk_id=f"{repo_id}::{file_path}::sym:{idx}:{sym.name}:{start}-{end}",
                repo_id=repo_id,
                file_path=file_path,
                domain_name=domain_name,
                symbol_name=sym.name,
                symbol_kind=sym.kind.value,
                start_line=start,
                end_line=end,
                file_summary=file_summary,
                header_text=header,
                code_text=snippet,
                embedding_text=f"{header}\n{snippet}",
                identifiers=chunk_idents,
                route_strings=chunk_routes,
                string_literals=chunk_lits,
            )
        )

    # Module-level lines outside AST definitions (imports, constants, config, or non-AST files)
    uncovered = [
        (i + 1, line)
        for i, line in enumerate(lines)
        if (i + 1) not in covered_lines and line.strip()
    ]
    if uncovered or not chunks:
        if chunks:
            start = uncovered[0][0]
            end = uncovered[-1][0]
            snippet = "\n".join(line for _, line in uncovered)
            sym_name = "__module__"
            sym_kind = "module_top_level"
        else:
            start = 1
            end = len(lines)
            snippet = code_text
            sym_name = "__file__"
            sym_kind = "module"
        header = (
            f"File: {file_path} | Domain: {domain_name} | "
            f"Summary: {file_summary} | "
            f"Symbol: {sym_kind} (L{start}-L{end})"
        )
        chunks.append(
            CodeChunk(
                chunk_id=f"{repo_id}::{file_path}::mod:{start}-{end}",
                repo_id=repo_id,
                file_path=file_path,
                domain_name=domain_name,
                symbol_name=sym_name,
                symbol_kind=sym_kind,
                start_line=start,
                end_line=end,
                file_summary=file_summary,
                header_text=header,
                code_text=snippet,
                embedding_text=f"{header}\n{snippet}",
                identifiers=identifiers,
                route_strings=route_strings,
                string_literals=string_literals,
            )
        )

    return chunks


async def index_repository(
    repo_id: str,
    acquisition: AcquisitionResult,
    parse_result: ParseResult,
    summarization: SummarizationResult,
    embedder: EmbeddingClient,
    vector_store: VectorStore,
    lexical_store: LexicalStore,
) -> IndexingStats:
    """Stage 5 entry point: build AST-boundary chunks and populate Vector + BM25 stores."""
    workspace = Path(acquisition.workspace_path)
    file_to_domain: dict[str, str] = {}
    for dom in summarization.domains:
        for f in dom.files:
            file_to_domain[f] = dom.name

    all_chunks: list[CodeChunk] = []
    for af in acquisition.files:
        code_text = (workspace / af.rel_path).read_text(encoding="utf-8", errors="replace")
        fp = parse_result.files.get(af.rel_path)
        fs = summarization.file_summaries.get(af.rel_path)
        summary_text = fs.responsibility if fs else ""
        domain_name = file_to_domain.get(af.rel_path, "Core")

        file_chunks = chunk_file_by_ast_boundaries(
            repo_id=repo_id,
            file_path=af.rel_path,
            code_text=code_text,
            domain_name=domain_name,
            file_summary=summary_text,
            definitions=fp.definitions if fp else [],
            identifiers=fp.identifiers if fp else [],
            route_strings=fp.route_strings if fp else [],
            string_literals=fp.string_literals if fp else [],
        )
        all_chunks.extend(file_chunks)

    embeddings = await embedder.embed_texts([c.embedding_text for c in all_chunks])
    dim = len(embeddings[0]) if embeddings else embedder.settings.embedding_dim

    vector_records = []
    lexical_records = []
    for chunk, vec in zip(all_chunks, embeddings):
        vector_records.append(
            {
                "chunk_id": chunk.chunk_id,
                "repo_id": repo_id,
                "file_path": chunk.file_path,
                "domain_name": chunk.domain_name,
                "symbol_name": chunk.symbol_name,
                "symbol_kind": chunk.symbol_kind,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "file_summary": chunk.file_summary,
                "code_text": chunk.code_text,
                "vector": vec,
            }
        )
        lexical_records.append(
            {
                "chunk_id": chunk.chunk_id,
                "repo_id": repo_id,
                "file_path": chunk.file_path,
                "domain_name": chunk.domain_name,
                "symbol_name": chunk.symbol_name,
                "symbol_kind": chunk.symbol_kind,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "file_summary": chunk.file_summary,
                "code_text": chunk.code_text,
                "identifiers": chunk.identifiers,
                "route_strings": chunk.route_strings,
                "string_literals": chunk.string_literals,
            }
        )

    vector_store.upsert_repo_chunks(repo_id, vector_records)
    lexical_store.upsert_repo_chunks(repo_id, lexical_records)

    return IndexingStats(
        repo_id=repo_id,
        total_chunks=len(all_chunks),
        vector_backend=vector_store.backend,
        lexical_backend="sqlite_fts5_bm25",
        embedding_dim=dim,
        embedding_provider=embedder.last_provider_used,
    )
