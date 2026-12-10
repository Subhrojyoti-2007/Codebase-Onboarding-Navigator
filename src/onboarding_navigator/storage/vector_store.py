"""Local persistent vector store with optional LanceDB and SQLite+NumPy fallback."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np


class VectorStore:
    """Stores AST chunk embeddings and performs cosine similarity search."""

    def __init__(self, data_dir: Path, backend: str = "auto") -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.backend = self._resolve_backend(backend)
        self.db_path = self.data_dir / "vectors.db"
        self.lance_dir = self.data_dir / "lancedb"
        if self.backend == "sqlite_numpy":
            self._init_sqlite()
        else:
            self.lance_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _resolve_backend(backend: str) -> str:
        if backend == "lancedb":
            return "lancedb"
        if backend == "sqlite_numpy":
            return "sqlite_numpy"
        try:
            import lancedb  # noqa: F401

            return "lancedb"
        except ImportError:
            return "sqlite_numpy"

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_sqlite(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vector_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    repo_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    domain_name TEXT NOT NULL,
                    symbol_name TEXT,
                    symbol_kind TEXT,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    file_summary TEXT NOT NULL,
                    code_text TEXT NOT NULL,
                    vector_blob BLOB NOT NULL,
                    dim INTEGER NOT NULL,
                    metadata_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_vec_repo ON vector_chunks(repo_id)"
            )

    def upsert_repo_chunks(
        self,
        repo_id: str,
        records: list[dict[str, Any]],
    ) -> None:
        if self.backend == "lancedb":
            self._upsert_lancedb(repo_id, records)
            return

        with self._connect() as conn:
            conn.execute("DELETE FROM vector_chunks WHERE repo_id = ?", (repo_id,))
            rows = []
            for rec in records:
                vec = np.asarray(rec["vector"], dtype=np.float32)
                norm = float(np.linalg.norm(vec))
                if norm > 0:
                    vec = vec / norm
                rows.append(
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
                        vec.tobytes(),
                        int(vec.shape[0]),
                        json.dumps(rec.get("metadata", {})),
                    )
                )
            conn.executemany(
                """
                INSERT INTO vector_chunks (
                    chunk_id, repo_id, file_path, domain_name, symbol_name,
                    symbol_kind, start_line, end_line, file_summary, code_text,
                    vector_blob, dim, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def search(
        self,
        repo_id: str,
        query_vector: list[float],
        top_k: int = 10,
        domain_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        if self.backend == "lancedb":
            return self._search_lancedb(repo_id, query_vector, top_k, domain_filter)

        q = np.asarray(query_vector, dtype=np.float32)
        q_norm = float(np.linalg.norm(q))
        if q_norm > 0:
            q = q / q_norm

        sql = "SELECT * FROM vector_chunks WHERE repo_id = ?"
        params: list[Any] = [repo_id]
        if domain_filter:
            sql += " AND domain_name = ?"
            params.append(domain_filter)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        if not rows:
            return []

        dim = int(rows[0]["dim"])
        if q.shape[0] != dim:
            return []

        matrix = np.vstack(
            [np.frombuffer(r["vector_blob"], dtype=np.float32) for r in rows]
        )
        scores = matrix @ q
        top_indices = np.argsort(-scores)[:top_k]

        results: list[dict[str, Any]] = []
        for idx in top_indices:
            r = rows[int(idx)]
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
                    "score": float(scores[int(idx)]),
                }
            )
        return results

    def _table_name(self, repo_id: str) -> str:
        safe = "".join(ch if ch.isalnum() else "_" for ch in repo_id)
        return f"chunks_{safe}"

    def _upsert_lancedb(self, repo_id: str, records: list[dict[str, Any]]) -> None:
        import lancedb

        db = lancedb.connect(str(self.lance_dir))
        table_name = self._table_name(repo_id)
        if not records:
            return
        db.create_table(table_name, data=records, mode="overwrite")

    def _search_lancedb(
        self,
        repo_id: str,
        query_vector: list[float],
        top_k: int,
        domain_filter: str | None,
    ) -> list[dict[str, Any]]:
        import lancedb

        db = lancedb.connect(str(self.lance_dir))
        table_name = self._table_name(repo_id)
        if table_name not in db.table_names():
            return []
        table = db.open_table(table_name)
        q = table.search(query_vector).limit(top_k)
        if domain_filter:
            q = q.where(f"domain_name = '{domain_filter}'")
        df = q.to_list()
        results: list[dict[str, Any]] = []
        for row in df:
            dist = float(row.get("_distance", 0.0))
            results.append(
                {
                    "chunk_id": row["chunk_id"],
                    "file_path": row["file_path"],
                    "domain_name": row.get("domain_name", "Core"),
                    "symbol_name": row.get("symbol_name"),
                    "symbol_kind": row.get("symbol_kind"),
                    "start_line": row["start_line"],
                    "end_line": row["end_line"],
                    "file_summary": row.get("file_summary", ""),
                    "code_text": row["code_text"],
                    "score": 1.0 / (1.0 + max(dist, 0.0)),
                }
            )
        return results
