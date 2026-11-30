"""Pluggable LLMProvider abstraction with local Ollama, zero-egress-gated OpenAI-compatible,
and deterministic offline ExtractiveFallbackProvider (Feature #9).

Interface Contract #4 (`PROJECT.md`):
  - `class LLMProvider(Protocol)`: `name`, `generate()`, `stream()`, `health()`
  - Implementations: `OllamaProvider`, `OpenAICompatibleProvider`, `ExtractiveFallbackProvider`
  - `get_provider(provider_name: str | None = None) -> LLMProvider`
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, AsyncIterator, Protocol, runtime_checkable

import httpx

import config

logger = logging.getLogger(__name__)

_ABSTAIN_MSG = "I don't have enough information to answer that."
_STOPWORDS = frozenset({
    "the", "is", "are", "was", "were", "what", "when", "where", "who", "how",
    "which", "why", "can", "could", "would", "should", "for", "from", "with",
    "that", "this", "these", "those", "into", "about", "your", "our", "their",
    "and", "or", "not", "does", "did", "has", "have", "had", "been", "being",
    "there", "here", "any", "all", "some", "many", "much", "per", "under",
})
_ROLL_RE = re.compile(r"(?<![\d.,])\d{10,15}(?![\d.,])")


class ExternalEgressBlockedError(PermissionError):
    """Raised when an external LLM provider is invoked while ALLOW_EXTERNAL_LLM=0."""


def _redact_pii(text: str) -> str:
    return _ROLL_RE.sub("[ROLL]", text)


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    async def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> str: ...

    async def stream(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> AsyncIterator[str]: ...

    async def health(self) -> dict[str, Any]: ...


class OllamaProvider:
    name: str = "ollama"

    def __init__(self, base_url: str | None = None, model: str | None = None, timeout: float | None = None):
        self._base_url = base_url
        self._model = model
        self._timeout = timeout

    @property
    def base_url(self) -> str:
        return (self._base_url or config.OLLAMA_BASE_URL).rstrip("/")

    @property
    def model(self) -> str:
        return self._model or config.OLLAMA_MODEL

    @property
    def timeout(self) -> float:
        return float(self._timeout if self._timeout is not None else config.API_TIMEOUT)

    def _payload(
        self,
        prompt: str,
        *,
        system: str | None,
        temperature: float,
        max_tokens: int,
        num_ctx: int | None,
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": stream,
            "keep_alive": "10m",
            "options": {
                "num_ctx": num_ctx or config.OLLAMA_NUM_CTX,
                "num_predict": max_tokens,
                "temperature": temperature,
            },
        }
        if system:
            payload["system"] = system
        return payload

    async def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> str:
        payload = self._payload(
            prompt, system=system, temperature=temperature, max_tokens=max_tokens, num_ctx=num_ctx, stream=False
        )
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(f"{self.base_url}/api/generate", json=payload)
            resp.raise_for_status()
            return resp.json().get("response", "").strip()

    async def stream(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> AsyncIterator[str]:
        payload = self._payload(
            prompt, system=system, temperature=temperature, max_tokens=max_tokens, num_ctx=num_ctx, stream=True
        )
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            async with client.stream("POST", f"{self.base_url}/api/generate", json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    chunk = data.get("response") or ""
                    if chunk:
                        yield chunk
                    if data.get("done"):
                        break

    async def health(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                reachable = r.status_code == 200
        except Exception:
            reachable = False
        return {"provider": self.name, "reachable": reachable, "base_url": self.base_url, "model": self.model}


class OpenAICompatibleProvider:
    name: str = "openai_compatible"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ):
        self._api_key = api_key
        self._base_url = base_url
        self._model = model

    def _check_egress_allowed(self) -> tuple[str, str, str]:
        if not config.ALLOW_EXTERNAL_LLM:
            raise ExternalEgressBlockedError(
                "External LLM egress is blocked (ALLOW_EXTERNAL_LLM=0)."
            )
        api_key = (
            self._api_key
            or os.environ.get("OPENAI_API_KEY")
            or os.environ.get("NVIDIA_API_KEY")
            or config.OPENAI_API_KEY
        )
        if not api_key:
            raise RuntimeError("No external LLM API key configured (OPENAI_API_KEY / NVIDIA_API_KEY).")
        base_url = self._base_url or os.environ.get("OPENAI_BASE_URL") or config.OPENAI_BASE_URL
        model = self._model or os.environ.get("OPENAI_MODEL") or config.OPENAI_MODEL
        return api_key, base_url, model

    async def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> str:
        api_key, base_url, model = self._check_egress_allowed()
        outbound = _redact_pii(prompt) if config.LLM_PII_REDACTION else prompt
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": outbound})
        from openai import AsyncOpenAI

        async with AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=config.API_TIMEOUT) as client:
            completion = await client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        return (completion.choices[0].message.content or "").strip()

    async def stream(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> AsyncIterator[str]:
        api_key, base_url, model = self._check_egress_allowed()
        outbound = _redact_pii(prompt) if config.LLM_PII_REDACTION else prompt
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": outbound})
        from openai import AsyncOpenAI

        async with AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=config.API_TIMEOUT) as client:
            stream_resp = await client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            async for chunk in stream_resp:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta

    async def health(self) -> dict[str, Any]:
        allowed = bool(config.ALLOW_EXTERNAL_LLM)
        has_key = bool(
            self._api_key
            or os.environ.get("OPENAI_API_KEY")
            or os.environ.get("NVIDIA_API_KEY")
            or config.OPENAI_API_KEY
        )
        return {
            "provider": self.name,
            "reachable": allowed and has_key,
            "egress_allowed": allowed,
            "base_url": self._base_url or os.environ.get("OPENAI_BASE_URL") or config.OPENAI_BASE_URL,
            "model": self._model or os.environ.get("OPENAI_MODEL") or config.OPENAI_MODEL,
        }


class ExtractiveFallbackProvider:
    """Deterministic grounded offline synthesizer preserving institutional abstention."""

    name: str = "extractive_fallback"

    @staticmethod
    def _extract_context_and_query(prompt: str) -> tuple[str, str]:
        ctx_match = re.search(r"Context:\s*\n(.*?)\n\s*Query:\s*(.*?)(?:\n\s*Answer:|$)", prompt, re.DOTALL)
        if ctx_match:
            return ctx_match.group(1).strip(), ctx_match.group(2).strip()
        return prompt.strip(), ""

    @staticmethod
    def synthesize(query: str, context: str) -> str:
        ctx = (context or "").strip()
        if not ctx:
            return _ABSTAIN_MSG

        q_tokens = {
            t.lower()
            for t in re.findall(r"[A-Za-z0-9_]+", query or "")
            if len(t) >= 3 and t.lower() not in _STOPWORDS
        }

        # Split context into clean candidate sentences/lines
        raw_lines = [ln.strip(" -#*\t") for ln in ctx.splitlines() if ln.strip()]
        candidates: list[str] = []
        for ln in raw_lines:
            if len(ln) < 12:
                continue
            for sent in re.split(r"(?<=[.!?])\s+", ln):
                s = sent.strip()
                if len(s) >= 12:
                    candidates.append(s)

        if not candidates:
            return _ABSTAIN_MSG

        if not q_tokens:
            return " ".join(candidates[:2])

        scored: list[tuple[int, int, str]] = []
        for idx, sent in enumerate(candidates):
            s_lower = sent.lower()
            overlap = sum(1 for tok in q_tokens if tok in s_lower)
            if overlap > 0:
                scored.append((overlap, -idx, sent))

        if not scored:
            return _ABSTAIN_MSG

        scored.sort(reverse=True)
        top_sentences = [s for _, _, s in scored[:3]]
        return " ".join(top_sentences)

    async def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> str:
        ctx, query = self._extract_context_and_query(prompt)
        return self.synthesize(query, ctx)

    async def stream(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> AsyncIterator[str]:
        answer = await self.generate(
            prompt, system=system, temperature=temperature, max_tokens=max_tokens, num_ctx=num_ctx
        )
        words = answer.split(" ")
        for idx, word in enumerate(words):
            yield word + (" " if idx < len(words) - 1 else "")

    async def health(self) -> dict[str, Any]:
        return {"provider": self.name, "reachable": True, "offline": True}


def get_provider(provider_name: str | None = None) -> LLMProvider:
    """Resolve the configured LLMProvider, strictly enforcing ALLOW_EXTERNAL_LLM=0."""
    chosen = (provider_name or os.environ.get("LLM_PROVIDER") or config.LLM_PROVIDER or "ollama").strip().lower()
    if chosen in ("extractive", "extractive_fallback", "offline", "fallback"):
        return ExtractiveFallbackProvider()
    if chosen in ("openai", "openai_compatible", "nvidia", "groq"):
        if not config.ALLOW_EXTERNAL_LLM:
            logger.warning(
                "LLM_PROVIDER=%s requested while ALLOW_EXTERNAL_LLM=0; falling back to ExtractiveFallbackProvider.",
                chosen,
            )
            return ExtractiveFallbackProvider()
        return OpenAICompatibleProvider()
    return OllamaProvider()
