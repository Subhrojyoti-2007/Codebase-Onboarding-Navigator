"""GitHub App OAuth, installation token, and Tarball API client."""

from __future__ import annotations

import io
import re
import tarfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
import jwt

from onboarding_navigator.config import Settings


_GH_URL_RE = re.compile(
    r"^(?:https?://github\.com/|git@github\.com:)([^/]+)/([^/]+?)(?:\.git)?/?$"
)


def parse_github_url(repo_url: str) -> tuple[str, str] | None:
    """Return (owner, repo) if `repo_url` points to GitHub, else None."""
    match = _GH_URL_RE.match(repo_url.strip())
    if match:
        return match.group(1), match.group(2)
    parsed = urlparse(repo_url.strip())
    if parsed.netloc.lower() == "github.com":
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) >= 2:
            owner = parts[0]
            repo = parts[1].removesuffix(".git")
            return owner, repo
    return None


class GitHubClient:
    """Handles GitHub App OAuth, installation tokens, and repository tarball downloads."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def get_oauth_authorize_url(self, state: str = "nav_oauth") -> str:
        if not self.settings.github_client_id:
            raise ValueError("GITHUB_CLIENT_ID is not configured")
        params = urlencode(
            {
                "client_id": self.settings.github_client_id,
                "redirect_uri": self.settings.github_oauth_redirect_uri,
                "scope": "repo read:user",
                "state": state,
            }
        )
        return f"https://github.com/login/oauth/authorize?{params}"

    async def exchange_oauth_code(self, code: str) -> dict[str, Any]:
        if not self.settings.github_client_id or not self.settings.github_client_secret:
            raise ValueError("GITHUB_CLIENT_ID / GITHUB_CLIENT_SECRET not configured")
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": self.settings.github_client_id,
                    "client_secret": self.settings.github_client_secret,
                    "code": code,
                    "redirect_uri": self.settings.github_oauth_redirect_uri,
                },
            )
            resp.raise_for_status()
            return resp.json()

    async def get_oauth_user(self, access_token: str) -> dict[str, Any]:
        """Fetch authenticated GitHub user profile using an OAuth access token."""
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://api.github.com/user",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/vnd.github+json",
                },
            )
            resp.raise_for_status()
            return resp.json()

    def create_app_jwt(self) -> str:
        if not self.settings.github_app_id or not self.settings.github_app_private_key_path:
            raise ValueError("GITHUB_APP_ID / GITHUB_APP_PRIVATE_KEY_PATH not configured")
        private_key = Path(self.settings.github_app_private_key_path).read_text(
            encoding="utf-8"
        )
        now = int(time.time())
        payload = {
            "iat": now - 60,
            "exp": now + 540,
            "iss": self.settings.github_app_id,
        }
        return jwt.encode(payload, private_key, algorithm="RS256")

    async def get_installation_token(self, installation_id: int) -> str:
        app_jwt = self.create_app_jwt()
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"https://api.github.com/app/installations/{installation_id}/access_tokens",
                headers={
                    "Authorization": f"Bearer {app_jwt}",
                    "Accept": "application/vnd.github+json",
                },
            )
            resp.raise_for_status()
            return resp.json()["token"]

    async def resolve_token(
        self,
        explicit_token: str | None = None,
        installation_id: int | None = None,
    ) -> str | None:
        if explicit_token:
            return explicit_token
        if installation_id is not None:
            return await self.get_installation_token(installation_id)
        return self.settings.github_token

    async def download_tarball(
        self,
        owner: str,
        repo: str,
        dest_dir: Path,
        ref: str | None = None,
        token: str | None = None,
    ) -> tuple[Path, str | None]:
        """Download and safely extract a GitHub repository tarball without git history."""
        url = f"https://api.github.com/repos/{owner}/{repo}/tarball"
        if ref:
            url = f"{url}/{ref}"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "codebase-onboarding-navigator",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"

        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            content = resp.content

        dest_dir.mkdir(parents=True, exist_ok=True)
        resolved_dest = dest_dir.resolve()
        commit_sha: str | None = None

        with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as tf:
            members = tf.getmembers()
            for member in members:
                if member.issym() or member.islnk():
                    continue
                parts = Path(member.name).parts
                if not parts:
                    continue
                if commit_sha is None and "-" in parts[0]:
                    commit_sha = parts[0].rsplit("-", 1)[-1]
                rel_parts = parts[1:]
                if not rel_parts:
                    continue
                target_path = (resolved_dest / Path(*rel_parts)).resolve()
                if not str(target_path).startswith(str(resolved_dest)):
                    raise ValueError(f"Unsafe path in tarball: {member.name}")
                if member.isdir():
                    target_path.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    extracted = tf.extractfile(member)
                    if extracted is not None:
                        target_path.write_bytes(extracted.read())

        return dest_dir, commit_sha
