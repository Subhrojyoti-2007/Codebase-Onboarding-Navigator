# Codebase Onboarding Navigator — Ingestion & Indexing Pipeline

Asynchronous 5-stage codebase ingestion, AST parsing, knowledge graph construction, hierarchical summarization, and dual (Vector + BM25) indexing pipeline.

## Pipeline Stages

1. **Repository Acquisition & Filtering** ([stage1_acquire.py](file:///src/onboarding_navigator/pipeline/stage1_acquire.py)):
   - Shallow clone (`git clone --depth 1`), GitHub Tarball API streaming extraction ([github.py](file:///src/onboarding_navigator/providers/github.py)), or local path ingestion.
   - Optional `git log -n 500 --numstat` churn analysis to identify hot files.
   - `.gitignore` matching (`pathspec`) + custom ignore rules for lockfiles, minified bundles, build artifacts, binaries, and test fixtures.
2. **Multi-Language AST Parsing** ([stage2_ast.py](file:///src/onboarding_navigator/pipeline/stage2_ast.py)):
   - Tree-sitter parsing for Python, TypeScript/TSX, JavaScript/JSX, and Go without compiling.
   - Extracts definitions (classes, functions, methods, interfaces, structs, routes, DB models, constants) and references (imports, exports, calls, `EXTENDS`, `IMPLEMENTS`, `EXPOSES_ROUTE`, `READS_TABLE`).
   - Resolves relative imports, `tsconfig.json` / `pyproject.toml` / `go.mod` path aliases, and barrel re-export files (`index.ts`, `__init__.py`).
3. **Code Knowledge Graph Construction** ([stage3_graph.py](file:///src/onboarding_navigator/pipeline/stage3_graph.py)):
   - Directed `networkx.DiGraph` with `Repository`, `Directory`, `File`, `Symbol`, `Route`, and `Table` nodes.
   - Computes **In-degree / PageRank** (foundational utilities), **Out-degree** (orchestrators / entry points), and **Betweenness Centrality** (bridge modules).
4. **Bottom-Up Hierarchical Summarization** ([stage4_summarize.py](file:///src/onboarding_navigator/pipeline/stage4_summarize.py)):
   - Concurrent file-level summaries (fast LLM tier or deterministic fallback), bottom-up directory roll-ups, and Louvain community detection targeting 4–8 architectural domains.
5. **Dual Indexing (Vector + Lexical)** ([stage5_index.py](file:///src/onboarding_navigator/pipeline/stage5_index.py)):
   - AST-boundary semantic chunking with prepended file path, domain, and summary metadata into `VectorStore` (`lancedb` or embedded `sqlite_numpy`).
   - Code-aware SQLite FTS5 BM25 lexical index ([lexical_store.py](file:///src/onboarding_navigator/storage/lexical_store.py)) preserving exact identifiers like `STRIPE_WEBHOOK_SECRET` and route paths.
   - Hybrid Reciprocal Rank Fusion + graph neighbor search ([search.py](file:///src/onboarding_navigator/retrieval/search.py)).

## Quickstart

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -v

# Ingest a repository via CLI
.\.venv\Scripts\nav.exe ingest https://github.com/owner/repo
.\.venv\Scripts\nav.exe graph owner/repo
.\.venv\Scripts\nav.exe domains owner/repo
.\.venv\Scripts\nav.exe search owner/repo "where is STRIPE_WEBHOOK_SECRET validated?"

# Start the FastAPI async worker server
.\.venv\Scripts\nav.exe serve --port 8000
```
