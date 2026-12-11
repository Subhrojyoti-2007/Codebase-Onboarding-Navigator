"""Pluggable Embedding client (OpenAI, Gemini) with deterministic local hash-TF fallback."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Literal

import httpx
import numpy as np

from onboarding_navigator.config import Settings

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _offline_embed_single(text: str, dim: int) -> list[float]:
    """Deterministic feature-hashed embedding over code tokens + sub-tokens + character 3-grams."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens: list[str] = []
    for m in _TOKEN_RE.finditer(text):
        tok = m.group(0)
        tokens.append(tok.lower())
        for part in tok.split("_"):
            if part:
                tokens.append(part.lower())
        for cpart in _CAMEL_RE.split(tok):
            if cpart:
                tokens.append(cpart.lower())

    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * (1.0 + math.log1p(len(tok)))

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


class EmbeddingClient:
    """Async batch embedding client with automatic fallback to local deterministic embeddings."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider = self._resolve_provider()
        self.last_provider_used: str = self.provider

    def _resolve_provider(self) -> Literal["openai", "gemini", "offline"]:
        pref = self.settings.embedding_provider
        if pref != "auto":
            return pref
        if self.settings.openai_api_key:
            return "openai"
        if self.settings.gemini_api_key:
            return "gemini"
        return "offline"

    async def embed_texts(
        self, texts: list[str], force_provider: str | None = None
    ) -> list[list[float]]:
        if not texts:
            return []
        target = force_provider or self.provider
        candidates: list[str] = []
        if target != "offline":
            candidates.append(target)
            if self.settings.embedding_provider == "auto" and not force_provider:
                if self.settings.gemini_api_key and "gemini" not in candidates:
                    candidates.append("gemini")

        for prov in candidates:
            try:
                if prov == "openai":
                    vecs = await self._embed_openai(texts)
                    self.last_provider_used = "openai"
                    return vecs
                if prov == "gemini":
                    vecs = await self._embed_gemini(texts)
                    self.last_provider_used = "gemini"
                    return vecs
            except Exception:
                continue

        self.last_provider_used = "offline"
        return [_offline_embed_single(t, self.settings.embedding_dim) for t in texts]

    async def _embed_openai(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        batch_size = 64
        async with httpx.AsyncClient(timeout=20.0) as client:
            for i in range(0, len(texts), batch_size):
                batch = texts[i : i + batch_size]
                resp = await client.post(
                    "https://api.openai.com/v1/embeddings",
                    headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
                    json={"model": self.settings.embedding_model, "input": batch},
                )
                resp.raise_for_status()
                items = sorted(resp.json()["data"], key=lambda d: d["index"])
                out.extend(item["embedding"] for item in items)
        return out

    async def _embed_gemini(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"text-embedding-004:embedContent?key={self.settings.gemini_api_key}"
        )
        async with httpx.AsyncClient(timeout=20.0) as client:
            for text in texts:
                resp = await client.post(
                    url,
                    json={"content": {"parts": [{"text": text[:8000]}]}},
                )
                resp.raise_for_status()
                out.append(resp.json()["embedding"]["values"])
        return out
