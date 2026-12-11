"""SQLite FTS5 BM25 lexical index with code-aware identifier tokenization."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any


_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|/[\w\-./:{}$]+")
_CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

_STOPWORDS = {
    "where",
    "is",
    "are",
    "the",
    "in",
    "of",
    "to",
    "and",
    "or",
    "for",
    "how",
    "what",
    "which",
    "does",
    "do",
    "a",
    "an",
    "on",
    "with",
    "by",
    "from",
}


def tokenize_code_text(text: str) -> str:
    """Emit both exact identifiers/paths and split camelCase/snake_case sub-tokens.

    Preserving exact identifiers ensures `STRIPE_WEBHOOK_SECRET` and `/webhooks/stripe`
    never get mangled, while sub-tokens allow partial natural-language matching.
    """
    tokens: list[str] = []
    for match in _IDENT_RE.finditer(text):
        tok = match.group(0)
        tokens.append(tok)
        if "/" in tok:
            for part in tok.strip("/").split("/"):
                if part:
                    tokens.append(part)
        elif "_" in tok:
            for part in tok.split("_"):
                if part:
                    tokens.append(part)
        else:
            camel_parts = _CAMEL_SPLIT_RE.split(tok)
            if len(camel_parts) > 1:
                tokens.extend(p for p in camel_parts if p)
    return " ".join(tokens)


def build_fts_query(raw_query: str) -> str:
    """Convert a user query into a safe FTS5 MATCH expression prioritizing exact identifiers."""
    terms: list[str] = []
    for match in _IDENT_RE.finditer(raw_query):
        tok = match.group(0)
        low = tok.lower()
        if low in _STOPWORDS:
            continue
        escaped = tok.replace('"', '""')
        terms.append(f'"{escaped}"')
    if not terms:
        cleaned = re.sub(r"[^A-Za-z0-9_]+", " ", raw_query).strip()
        terms = [f'"{t}"' for t in cleaned.split() if t]
    if not terms:
        return ""
    return " OR ".join(dict.fromkeys(terms))


class LexicalStore:
    """SQLite FTS5 BM25 full-text index for identifiers, file paths, routes, and code."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "lexical.db"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS lexical_docs (
                    chunk_id TEXT PRIMARY KEY,
                    repo_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    domain_name TEXT NOT NULL,
                    symbol_name TEXT,
                    symbol_kind TEXT,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    file_summary TEXT NOT NULL,
                    code_text TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS lexical_fts USING fts5(
                    chunk_id UNINDEXED,
                    repo_id UNINDEXED,
                    file_path,
                    symbol_name,
                    identifiers,
                    route_strings,
                    string_literals,
                    code_tokens,
                    tokenize = "unicode61 tokenchars '_/-.'"
                )
                """
            )

    def upsert_repo_chunks(self, repo_id: str, records: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM lexical_docs WHERE repo_id = ?", (repo_id,))
            conn.execute("DELETE FROM lexical_fts WHERE repo_id = ?", (repo_id,))

            doc_rows = []
            fts_rows = []
            for rec in records:
                doc_rows.append(
                    (
                        rec["chunk_id"],
                        repo_id,
                        rec["file_path"],
                        rec.get("domain_name", "Core"),
                        rec.get("symbol_name"),
                        rec.get("symbol_kind"),
                        int(rec["start_line"]),
                        int(rec["end_line"]),
                        rec.get("file_summary", ""),
                        rec["code_text"],
                    )
                )
                ident_text = tokenize_code_text(" ".join(rec.get("identifiers", [])))
                route_text = tokenize_code_text(" ".join(rec.get("route_strings", [])))
                literal_text = tokenize_code_text(" ".join(rec.get("string_literals", [])))
                code_tokens = tokenize_code_text(rec["code_text"])
                fts_rows.append(
                    (
                        rec["chunk_id"],
                        repo_id,
                        tokenize_code_text(rec["file_path"]),
                        tokenize_code_text(rec.get("symbol_name") or ""),
                        ident_text,
                        route_text,
                        literal_text,
                        code_tokens,
                    )
                )

            conn.executemany(
                """
                INSERT INTO lexical_docs (
                    chunk_id, repo_id, file_path, domain_name, symbol_name,
                    symbol_kind, start_line, end_line, file_summary, code_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                doc_rows,
            )
            conn.executemany(
                """
                INSERT INTO lexical_fts (
                    chunk_id, repo_id, file_path, symbol_name, identifiers,
                    route_strings, string_literals, code_tokens
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                fts_rows,
            )

    def search(
        self,
        repo_id: str,
        query: str,
        top_k: int = 10,
        domain_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        fts_query = build_fts_query(query)
        if not fts_query:
            return []

        sql = """
            SELECT
                d.chunk_id,
                d.file_path,
                d.domain_name,
                d.symbol_name,
                d.symbol_kind,
                d.start_line,
                d.end_line,
                d.file_summary,
                d.code_text,
                bm25(lexical_fts, 2.5, 3.0, 2.5, 3.0, 2.5, 1.0) AS bm25_score
            FROM lexical_fts f
            JOIN lexical_docs d ON d.chunk_id = f.chunk_id
            WHERE f.repo_id = ? AND lexical_fts MATCH ?
        """
        params: list[Any] = [repo_id, fts_query]
        if domain_filter:
            sql += " AND d.domain_name = ?"
            params.append(domain_filter)
        sql += " ORDER BY bm25_score ASC LIMIT ?"
        params.append(top_k)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        results: list[dict[str, Any]] = []
        for r in rows:
            # SQLite FTS5 bm25() returns negative numbers (closer to -inf = better match)
            raw_bm25 = float(r["bm25_score"])
            results.append(
                {
                    "chunk_id": r["chunk_id"],
                    "file_path": r["file_path"],
                    "domain_name": r["domain_name"],
                    "symbol_name": r["symbol_name"],
                    "symbol_kind": r["symbol_kind"],
                    "start_line": r["start_line"],
                    "end_line": r["end_line"],
                    "file_summary": r["file_summary"],
                    "code_text": r["code_text"],
                    "score": -raw_bm25,
                }
            )
        return results

    def list_repo_chunks(self, repo_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT chunk_id, file_path, domain_name, symbol_name, symbol_kind,
                       start_line, end_line, file_summary, code_text
                FROM lexical_docs
                WHERE repo_id = ?
                ORDER BY file_path ASC, start_line ASC
                LIMIT ?
                """,
                (repo_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]
