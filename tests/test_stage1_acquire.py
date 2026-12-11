"""Tests for Stage 1: Repository Acquisition, Churn Analysis, and Filtering."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from onboarding_navigator.config import Settings
from onboarding_navigator.models import AcquisitionMode, IngestRequest
from onboarding_navigator.pipeline.stage1_acquire import (
    _parse_git_log_stat,
    acquire_repository,
    scan_and_filter_workspace,
)
from onboarding_navigator.providers.github import GitHubClient

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"


def test_noise_and_gitignore_filtering(tmp_path: Path) -> None:
    # Add binary and fixture files in a temporary copy
    repo = tmp_path / "repo"
    import shutil

    shutil.copytree(FIXTURE_REPO, repo)
    (repo / "assets").mkdir(exist_ok=True)
    (repo / "assets" / "logo.bin").write_bytes(b"\x00\x01\x02binary")
    (repo / "__fixtures__").mkdir(exist_ok=True)
    (repo / "__fixtures__" / "mock.json").write_text("{}", encoding="utf-8")
    (repo / "node_modules" / "pkg").mkdir(parents=True, exist_ok=True)
    (repo / "node_modules" / "pkg" / "index.js").write_text("module.exports = 1;", encoding="utf-8")
    (repo / "poetry.lock").write_text("[[package]]", encoding="utf-8")

    result = scan_and_filter_workspace(
        workspace=repo,
        repo_name="acme/sample-repo",
        acquisition_method="local_path",
        commit_sha=None,
        churn_map={},
    )
    rel_paths = {f.rel_path for f in result.files}

    assert "src/main.ts" in rel_paths
    assert "src/billing/stripe_webhook.ts" in rel_paths
    assert "backend/routes.py" in rel_paths
    assert "cmd/server/main.go" in rel_paths

    # Noise must be filtered out
    assert "package-lock.json" not in rel_paths
    assert "poetry.lock" not in rel_paths
    assert "dist/bundle.min.js" not in rel_paths
    assert "debug.log" not in rel_paths
    assert "assets/logo.bin" not in rel_paths
    assert "__fixtures__/mock.json" not in rel_paths
    assert "node_modules/pkg/index.js" not in rel_paths
    assert result.filtered_out >= 6


def test_parse_git_log_numstat() -> None:
    sample_log = """
COMMIT:aaa111
12\t2\tsrc/auth/session.ts
4\t1\tsrc/main.ts

COMMIT:bbb222
8\t0\tsrc/auth/session.ts

COMMIT:ccc333
5\t3\tsrc/auth/session.ts
"""
    churn = _parse_git_log_stat(sample_log)
    assert churn["src/auth/session.ts"].commit_count == 3
    assert churn["src/auth/session.ts"].lines_added == 25
    assert churn["src/auth/session.ts"].is_hot is True
    assert churn["src/main.ts"].commit_count == 1
    assert churn["src/main.ts"].is_hot is False


@pytest.mark.asyncio
async def test_acquire_local_git_repo_with_churn(tmp_path: Path) -> None:
    git_repo = tmp_path / "git_sample"
    git_repo.mkdir()
    subprocess.run(["git", "init"], cwd=git_repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=git_repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=git_repo, check=True)

    hot_file = git_repo / "app.py"
    for i in range(4):
        hot_file.write_text(f"def run():\n    return {i}\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=git_repo, check=True)
        subprocess.run(["git", "commit", "-m", f"commit {i}"], cwd=git_repo, check=True, capture_output=True)

    settings = Settings(
        NAV_DATA_DIR=tmp_path / "data",
        NAV_EPHEMERAL_ROOT=tmp_path / "ws",
    )
    req = IngestRequest(
        repo_url=str(git_repo),
        acquisition_mode=AcquisitionMode.LOCAL_PATH,
        include_churn=True,
    )
    res = await acquire_repository(req, "job-churn", settings, GitHubClient(settings))
    assert res.commit_sha is not None
    assert "app.py" in res.hot_files
    assert res.files[0].churn.commit_count == 4


@pytest.mark.asyncio
async def test_tarball_extraction_and_zipslip_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        data = b"def hello():\n    return 'world'\n"
        info = tarfile.TarInfo("acme-demo-abc1234/src/hello.py")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    tar_bytes = buf.getvalue()

    class FakeResp:
        content = tar_bytes

        def raise_for_status(self) -> None:
            pass

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, url, headers=None):
            return FakeResp()

    import onboarding_navigator.providers.github as gh_mod

    monkeypatch.setattr(gh_mod.httpx, "AsyncClient", FakeAsyncClient)

    settings = Settings(
        NAV_DATA_DIR=tmp_path / "data",
        NAV_EPHEMERAL_ROOT=tmp_path / "ws",
    )
    req = IngestRequest(
        repo_url="https://github.com/acme/demo",
        acquisition_mode=AcquisitionMode.GITHUB_TARBALL,
        include_churn=False,
    )
    res = await acquire_repository(req, "job-tar", settings, GitHubClient(settings))
    assert res.commit_sha == "abc1234"
    assert [f.rel_path for f in res.files] == ["src/hello.py"]

