"""SQLite-backed job state and pipeline artifact store."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from onboarding_navigator.models import JobRecord


class JobStore:
    """Persists async pipeline job metadata and per-repo JSON artifacts."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "navigator.db"
        self.artifacts_dir = self.data_dir / "artifacts"
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    repo_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_repo_name ON jobs(repo_name)"
            )

    def save_job(self, job: JobRecord) -> None:
        payload = job.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (job_id, repo_name, status, updated_at, payload_json)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    repo_name = excluded.repo_name,
                    status = excluded.status,
                    updated_at = excluded.updated_at,
                    payload_json = excluded.payload_json
                """,
                (
                    job.job_id,
                    job.repo_name,
                    job.status.value,
                    job.updated_at.isoformat(),
                    payload,
                ),
            )

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        if not row:
            return None
        return JobRecord.model_validate_json(row["payload_json"])

    def list_jobs(self, limit: int = 50) -> list[JobRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM jobs ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [JobRecord.model_validate_json(r["payload_json"]) for r in rows]

    def save_artifact(self, repo_id: str, name: str, data: Any) -> Path:
        safe_repo = repo_id.replace("/", "__").replace("\\", "__").replace(":", "_")
        repo_dir = self.artifacts_dir / safe_repo
        repo_dir.mkdir(parents=True, exist_ok=True)
        path = repo_dir / f"{name}.json"
        if hasattr(data, "model_dump_json"):
            path.write_text(data.model_dump_json(indent=2), encoding="utf-8")
        else:
            path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        return path

    def load_artifact(self, repo_id: str, name: str) -> dict[str, Any] | None:
        safe_repo = repo_id.replace("/", "__").replace("\\", "__").replace(":", "_")
        path = self.artifacts_dir / safe_repo / f"{name}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
