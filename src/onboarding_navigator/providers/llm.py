"""Pluggable LLM client (OpenAI, Gemini, Anthropic) with offline deterministic fallback."""

from __future__ import annotations

import json
from typing import Literal

import httpx

from onboarding_navigator.config import Settings


class LLMClient:
    """Async LLM client supporting fast/smart model tiers and offline synthesis."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider = self._resolve_provider()
        self._quota_disabled_providers: set[str] = set()

    def _resolve_provider(self) -> Literal["openai", "gemini", "anthropic", "offline"]:
        pref = self.settings.llm_provider
        if pref != "auto":
            return pref
        if self.settings.openai_api_key:
            return "openai"
        if self.settings.gemini_api_key:
            return "gemini"
        if self.settings.anthropic_api_key:
            return "anthropic"
        return "offline"

    @property
    def is_offline(self) -> bool:
        return self.provider == "offline" or self.provider in self._quota_disabled_providers

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        tier: Literal["fast", "smart"] = "fast",
        json_mode: bool = False,
    ) -> tuple[str, str]:
        """Return `(response_text, model_name)` with automatic fallback on rate limits."""
        candidates: list[str] = []
        if self.provider != "offline":
            candidates.append(self.provider)
            if self.settings.llm_provider == "auto":
                if self.settings.gemini_api_key and "gemini" not in candidates:
                    candidates.append("gemini")
                if self.settings.anthropic_api_key and "anthropic" not in candidates:
                    candidates.append("anthropic")

        for prov in candidates:
            if prov in self._quota_disabled_providers:
                continue
            try:
                if prov == "openai":
                    model = (
                        self.settings.llm_fast_model
                        if tier == "fast"
                        else self.settings.llm_smart_model
                    )
                    return await self._call_openai(model, system_prompt, user_prompt, json_mode), model
                if prov == "gemini":
                    model = "gemini-2.0-flash" if tier == "fast" else "gemini-2.5-pro"
                    return await self._call_gemini(model, system_prompt, user_prompt, json_mode), model
                if prov == "anthropic":
                    model = "claude-3-5-haiku-latest" if tier == "fast" else "claude-3-5-sonnet-latest"
                    return await self._call_anthropic(model, system_prompt, user_prompt), model
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in {401, 402, 403, 429}:
                    self._quota_disabled_providers.add(prov)
                continue
            except Exception:
                continue
        return "", "offline-heuristic"

    async def _call_openai(
        self, model: str, system_prompt: str, user_prompt: str, json_mode: bool
    ) -> str:
        payload: dict = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

    async def _call_gemini(
        self, model: str, system_prompt: str, user_prompt: str, json_mode: bool
    ) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            f"?key={self.settings.gemini_api_key}"
        )
        gen_cfg: dict = {"temperature": 0.1}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]

    async def _call_anthropic(
        self, model: str, system_prompt: str, user_prompt: str
    ) -> str:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.settings.anthropic_api_key or "",
                    "anthropic-version": "2023-06-01",
                },
                json={
                    "model": model,
                    "max_tokens": 1024,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
            )
            resp.raise_for_status()
            return resp.json()["content"][0]["text"]


def parse_json_safe(text: str) -> dict | None:
    """Parse JSON from an LLM response, stripping markdown code fences if present."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
        if cleaned.endswith("```"):
            cleaned = cleaned.rsplit("```", 1)[0]
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None
