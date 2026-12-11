"""Stage 1: Repository Acquisition, Churn Analysis, and Noise Filtering."""

from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pathspec

from onboarding_navigator.config import Settings
from onboarding_navigator.models import (
    AcquiredFile,
    AcquisitionMode,
    AcquisitionResult,
    ChurnStats,
    IngestRequest,
)
from onboarding_navigator.providers.github import GitHubClient, parse_github_url


# Custom noise ignore lists beyond .gitignore
LOCKFILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "cargo.lock",
    "uv.lock",
    "gemfile.lock",
    "composer.lock",
    "pipfile.lock",
    "bun.lockb",
    "bun.lock",
    "shrinkwrap.yaml",
}

IGNORED_DIR_NAMES = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "out",
    ".next",
    ".nuxt",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "target",
    "vendor",
    "coverage",
    ".turbo",
    "__fixtures__",
    "fixtures",
    "testdata",
}

IGNORED_FILE_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".bundle.js",
    ".chunk.js",
    ".js.map",
    ".css.map",
    ".snap",
)

BINARY_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svgz",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".wasm",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".pyc",
    ".pyo",
    ".class",
    ".jar",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp3",
    ".mp4",
    ".mov",
    ".sqlite",
    ".db",
}

EXTENSION_TO_LANGUAGE = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".json": "json",
    ".toml": "toml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".sql": "sql",
    ".md": "markdown",
}


async def _run_git(args: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=str(cwd) if cwd else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_b, stderr_b = await proc.communicate()
    return (
        proc.returncode or 0,
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


def _derive_repo_name(repo_url: str) -> str:
    gh = parse_github_url(repo_url)
    if gh:
        return f"{gh[0]}/{gh[1]}"
    p = Path(repo_url.rstrip("/\\"))
    return p.name or "local-repo"


def _is_binary_bytes(sample: bytes) -> bool:
    if b"\x00" in sample:
        return True
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def _load_gitignore_specs(root: Path) -> list[tuple[Path, pathspec.PathSpec]]:
    specs: list[tuple[Path, pathspec.PathSpec]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIR_NAMES]
        if ".gitignore" in filenames:
            gi_path = Path(dirpath) / ".gitignore"
            try:
                lines = gi_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                spec = pathspec.PathSpec.from_lines("gitignore", lines)
                specs.append((Path(dirpath), spec))
            except OSError:
                continue
    return specs


def _matches_gitignore(
    rel_from_root: str,
    abs_path: Path,
    specs: list[tuple[Path, pathspec.PathSpec]],
    is_dir: bool = False,
) -> bool:
    for base_dir, spec in specs:
        try:
            rel_to_spec = abs_path.relative_to(base_dir).as_posix()
        except ValueError:
            continue
        candidate = f"{rel_to_spec}/" if is_dir else rel_to_spec
        if spec.match_file(candidate):
            return True
    return False


def _parse_git_log_stat(log_output: str) -> dict[str, ChurnStats]:
    """Parse `git log --numstat` output into per-file commit count and line churn."""
    stats: dict[str, ChurnStats] = {}
    seen_in_commit: set[str] = set()

    for raw_line in log_output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("COMMIT:"):
            seen_in_commit = set()
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added_s, deleted_s, path_s = parts
        # Handle renames like "old.py => new.py"
        if "=>" in path_s:
            path_s = path_s.split("=>")[-1].strip().rstrip("}")
            if "{" in path_s:
                path_s = path_s.replace("{", "")
        norm_path = path_s.replace("\\", "/").strip()
        added = int(added_s) if added_s.isdigit() else 0
        deleted = int(deleted_s) if deleted_s.isdigit() else 0
        entry = stats.setdefault(norm_path, ChurnStats())
        if norm_path not in seen_in_commit:
            entry.commit_count += 1
            seen_in_commit.add(norm_path)
        entry.lines_added += added
        entry.lines_deleted += deleted

    if stats:
        counts = sorted(c.commit_count for c in stats.values())
        threshold_idx = max(0, int(len(counts) * 0.85) - 1)
        hot_threshold = max(3, counts[threshold_idx])
        for entry in stats.values():
            entry.is_hot = entry.commit_count >= hot_threshold
    return stats


async def collect_churn_stats(
    workspace: Path, limit: int = 500
) -> dict[str, ChurnStats]:
    if not (workspace / ".git").exists():
        return {}
    code, stdout, _ = await _run_git(
        ["log", f"-n{limit}", "--numstat", "--format=COMMIT:%H"],
        cwd=workspace,
    )
    if code != 0:
        return {}
    return _parse_git_log_stat(stdout)


def scan_and_filter_workspace(
    workspace: Path,
    repo_name: str,
    acquisition_method: str,
    commit_sha: str | None,
    churn_map: dict[str, ChurnStats],
    max_file_size_bytes: int = 524_288,
) -> AcquisitionResult:
    """Walk the acquired repository, apply .gitignore + noise filters, and collect file metadata."""
    specs = _load_gitignore_specs(workspace)
    acquired: list[AcquiredFile] = []
    filter_reasons: dict[str, int] = {}
    total_scanned = 0
    filtered_out = 0

    def record_skip(reason: str) -> None:
        nonlocal filtered_out
        filtered_out += 1
        filter_reasons[reason] = filter_reasons.get(reason, 0) + 1

    for dirpath, dirnames, filenames in os.walk(workspace):
        current_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            d_low = d.lower()
            if d in IGNORED_DIR_NAMES or d_low in IGNORED_DIR_NAMES:
                record_skip("ignored_dir")
                continue
            d_abs = current_dir / d
            rel = d_abs.relative_to(workspace).as_posix()
            if _matches_gitignore(rel, d_abs, specs, is_dir=True):
                record_skip("gitignore")
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            total_scanned += 1
            fpath = current_dir / fname
            rel_path = fpath.relative_to(workspace).as_posix()
            low_name = fname.lower()

            if low_name in LOCKFILES:
                record_skip("lockfile")
                continue
            if low_name.endswith(IGNORED_FILE_SUFFIXES):
                record_skip("minified_or_snapshot")
                continue
            if fpath.suffix.lower() in BINARY_EXTENSIONS:
                record_skip("binary_extension")
                continue
            if _matches_gitignore(rel_path, fpath, specs, is_dir=False):
                record_skip("gitignore")
                continue

            try:
                size_bytes = fpath.stat().st_size
            except OSError:
                record_skip("unreadable")
                continue

            if size_bytes > max_file_size_bytes:
                record_skip("exceeds_max_size")
                continue

            try:
                raw = fpath.read_bytes()
            except OSError:
                record_skip("unreadable")
                continue

            if _is_binary_bytes(raw[:8192]):
                record_skip("binary_content")
                continue

            text = raw.decode("utf-8", errors="replace")
            line_count = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
            sha = hashlib.sha256(raw).hexdigest()
            lang = EXTENSION_TO_LANGUAGE.get(fpath.suffix.lower(), "text")
            churn = churn_map.get(rel_path, ChurnStats())

            acquired.append(
                AcquiredFile(
                    rel_path=rel_path,
                    language=lang,
                    size_bytes=size_bytes,
                    line_count=line_count,
                    sha256=sha,
                    churn=churn,
                )
            )

    hot_files = sorted(
        [f.rel_path for f in acquired if f.churn.is_hot],
        key=lambda p: churn_map.get(p, ChurnStats()).commit_count,
        reverse=True,
    )

    return AcquisitionResult(
        repo_name=repo_name,
        workspace_path=str(workspace),
        acquisition_method=acquisition_method,
        commit_sha=commit_sha,
        total_scanned=total_scanned,
        filtered_out=filtered_out,
        filter_reasons=filter_reasons,
        files=acquired,
        hot_files=hot_files,
    )


async def acquire_repository(
    request: IngestRequest,
    job_id: str,
    settings: Settings,
    github_client: GitHubClient,
) -> AcquisitionResult:
    """Stage 1 entry point: acquire repository into ephemeral workspace and filter noise."""
    settings.ensure_dirs()
    workspace = (settings.ephemeral_root / job_id).resolve()
    if workspace.exists():
        shutil.rmtree(workspace, ignore_errors=True)

    repo_url = request.repo_url.strip()
    repo_name = _derive_repo_name(repo_url)
    gh_info = parse_github_url(repo_url)
    local_candidate = Path(repo_url.removeprefix("file://"))

    mode = request.acquisition_mode
    if mode == AcquisitionMode.AUTO:
        if local_candidate.exists() and local_candidate.is_dir():
            mode = AcquisitionMode.LOCAL_PATH
        else:
            mode = AcquisitionMode.GIT_CLONE

    commit_sha: str | None = None
    method_label = mode.value

    if mode == AcquisitionMode.LOCAL_PATH:
        if not local_candidate.exists():
            raise FileNotFoundError(f"Local repository path not found: {local_candidate}")
        shutil.copytree(
            local_candidate,
            workspace,
            ignore=shutil.ignore_patterns(
                "node_modules", "__pycache__", ".venv", "dist", "build"
            ),
        )
        if (workspace / ".git").exists():
            code, sha_out, _ = await _run_git(["rev-parse", "HEAD"], cwd=workspace)
            if code == 0:
                commit_sha = sha_out.strip()
    elif mode == AcquisitionMode.GITHUB_TARBALL:
        if not gh_info:
            raise ValueError(f"GITHUB_TARBALL requires a GitHub URL, got: {repo_url}")
        token = await github_client.resolve_token(
            request.github_token, request.installation_id
        )
        _, commit_sha = await github_client.download_tarball(
            owner=gh_info[0],
            repo=gh_info[1],
            dest_dir=workspace,
            ref=request.ref,
            token=token,
        )
    else:
        # GIT_CLONE: shallow clone (--depth 1, or --depth N if churn is enabled)
        token = await github_client.resolve_token(
            request.github_token, request.installation_id
        )
        clone_url = repo_url
        if gh_info and token and repo_url.startswith("https://"):
            clone_url = repo_url.replace(
                "https://github.com/",
                f"https://x-access-token:{token}@github.com/",
                1,
            )
        depth = (
            min(request.churn_commit_limit, settings.churn_commit_limit)
            if request.include_churn
            else 1
        )
        # Use partial clone (--filter=blob:none) when pulling >1 commit for churn so
        # historical file blobs are not downloaded — only commit headers/trees + HEAD checkout.
        cmd = ["clone", "--depth", str(depth), "--single-branch"]
        if request.include_churn and depth > 1:
            cmd.append("--filter=blob:none")
        if request.ref:
            cmd.extend(["--branch", request.ref])
        cmd.extend([clone_url, str(workspace)])
        code, _, stderr = await _run_git(cmd)
        if code != 0 and "--filter=blob:none" in cmd:
            # Fallback if server/git does not support partial clone filter
            shutil.rmtree(workspace, ignore_errors=True)
            fallback_cmd = ["clone", "--depth", "1", "--single-branch"]
            if request.ref:
                fallback_cmd.extend(["--branch", request.ref])
            fallback_cmd.extend([clone_url, str(workspace)])
            code, _, stderr = await _run_git(fallback_cmd)
        if code != 0:
            # Never leak credentials in error message
            sanitized_err = stderr.replace(token, "***") if token else stderr
            raise RuntimeError(f"git clone failed: {sanitized_err.strip()}")
        code, sha_out, _ = await _run_git(["rev-parse", "HEAD"], cwd=workspace)
        if code == 0:
            commit_sha = sha_out.strip()

    churn_map: dict[str, ChurnStats] = {}
    if request.include_churn and mode != AcquisitionMode.GITHUB_TARBALL:
        churn_map = await collect_churn_stats(
            workspace,
            limit=min(request.churn_commit_limit, settings.churn_commit_limit),
        )

    return scan_and_filter_workspace(
        workspace=workspace,
        repo_name=repo_name,
        acquisition_method=method_label,
        commit_sha=commit_sha,
        churn_map=churn_map,
        max_file_size_bytes=settings.max_file_size_bytes,
    )
