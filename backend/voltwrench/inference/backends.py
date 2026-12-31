"""Local inference backends.

* OllamaBackend           - Ollama native API (/api/chat, /api/embed, /api/tags)
* OpenAICompatibleBackend - llama.cpp server, LM Studio, vLLM, etc. (/v1/chat/completions, /v1/embeddings)

All HTTP goes through netguard: loopback only unless the user explicitly allows a LAN host.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx

from ..config import get_settings
from ..netguard import OutboundBlocked, guarded_client


class InferenceUnavailable(Exception):
    pass


@dataclass
class ChatResult:
    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    seconds: float = 0.0


class OllamaBackend:
    name = "ollama"

    def count_tokens(self, text: str) -> int | None:
        return None  # Ollama has no public tokenize endpoint: the caller uses a calibrated conservative estimate

    def __init__(self, base_url: str, timeout: float):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _client(self, timeout: float | None = None) -> httpx.Client:
        return guarded_client("inference", timeout=timeout or self.timeout)

    def list_models(self) -> list[dict]:
        try:
            with self._client(10) as c:
                r = c.get(f"{self.base_url}/api/tags")
                r.raise_for_status()
                return [{"name": m["name"], "size": m.get("size"), "details": m.get("details", {})}
                        for m in r.json().get("models", [])]
        except (httpx.HTTPError, OutboundBlocked) as e:
            raise InferenceUnavailable(f"Ollama not reachable at {self.base_url}: {e}") from e

    def chat(self, model: str, messages: list[dict], json_schema: dict | None = None, num_ctx: int = 16384,
             temperature: float = 0.0) -> ChatResult:
        body = {"model": model, "messages": messages, "stream": False, "think": False,
                "options": {"temperature": temperature, "num_ctx": num_ctx}}
        if json_schema is not None:
            body["format"] = json_schema
        t0 = time.time()
        try:
            with self._client() as c:
                r = c.post(f"{self.base_url}/api/chat", json=body)
                if r.status_code == 400 and "think" in r.text:
                    body.pop("think")
                    r = c.post(f"{self.base_url}/api/chat", json=body)
                r.raise_for_status()
                d = r.json()
        except (httpx.HTTPError, OutboundBlocked) as e:
            raise InferenceUnavailable(f"Chat request failed: {e}") from e
        return ChatResult(d.get("message", {}).get("content", ""), model, d.get("prompt_eval_count"),
                          d.get("eval_count"), time.time() - t0)

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            with self._client(300) as c:
                r = c.post(f"{self.base_url}/api/embed", json={"model": model, "input": texts})
                r.raise_for_status()
                return r.json()["embeddings"]
        except (httpx.HTTPError, OutboundBlocked, KeyError) as e:
            raise InferenceUnavailable(f"Embedding request failed: {e}") from e


class OpenAICompatibleBackend:
    name = "openai_compatible"

    def count_tokens(self, text: str) -> int | None:
        """llama.cpp server exposes /tokenize; other servers may not (then the caller estimates)."""
        try:
            with self._client(30) as c:
                r = c.post(self.base_url[:-3] + "/tokenize", json={"content": text})
                if r.status_code == 200:
                    return len(r.json().get("tokens", []))
        except (httpx.HTTPError, OutboundBlocked, ValueError):
            return None
        return None

    def __init__(self, base_url: str, timeout: float):
        self.base_url = base_url.rstrip("/")
        if not self.base_url.endswith("/v1"):
            self.base_url += "/v1"
        self.timeout = timeout

    def _client(self, timeout: float | None = None) -> httpx.Client:
        return guarded_client("inference", timeout=timeout or self.timeout)

    def list_models(self) -> list[dict]:
        try:
            with self._client(10) as c:
                r = c.get(f"{self.base_url}/models")
                r.raise_for_status()
                return [{"name": m["id"], "size": None, "details": {}} for m in r.json().get("data", [])]
        except (httpx.HTTPError, OutboundBlocked) as e:
            raise InferenceUnavailable(f"Endpoint not reachable at {self.base_url}: {e}") from e

    def chat(self, model: str, messages: list[dict], json_schema: dict | None = None, num_ctx: int = 16384,
             temperature: float = 0.0) -> ChatResult:
        body: dict = {"model": model, "messages": messages, "temperature": temperature}
        if json_schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": json_schema}}
        t0 = time.time()
        try:
            with self._client() as c:
                r = c.post(f"{self.base_url}/chat/completions", json=body)
                if r.status_code == 400 and json_schema is not None:
                    body["response_format"] = {"type": "json_object"}
                    r = c.post(f"{self.base_url}/chat/completions", json=body)
                r.raise_for_status()
                d = r.json()
        except (httpx.HTTPError, OutboundBlocked) as e:
            raise InferenceUnavailable(f"Chat request failed: {e}") from e
        u = d.get("usage") or {}
        return ChatResult(d["choices"][0]["message"]["content"], model, u.get("prompt_tokens"),
                          u.get("completion_tokens"), time.time() - t0)

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            with self._client(300) as c:
                r = c.post(f"{self.base_url}/embeddings", json={"model": model, "input": texts})
                r.raise_for_status()
                return [x["embedding"] for x in r.json()["data"]]
        except (httpx.HTTPError, OutboundBlocked, KeyError) as e:
            raise InferenceUnavailable(f"Embedding request failed: {e}") from e


def get_backend():
    s = get_settings()
    if s.llm_backend == "openai_compatible":
        return OpenAICompatibleBackend(s.llm_base_url, s.llm_timeout_s)
    return OllamaBackend(s.llm_base_url, s.llm_timeout_s)


def resolve_model() -> str:
    """Configured model, else the stored UI selection, else the first available chat model."""
    s = get_settings()
    if s.llm_model:
        return s.llm_model
    from ..db import get_conn  # noqa: F401  (settings table)
    r = get_conn().execute("SELECT value FROM settings WHERE key='llm_model'").fetchone()
    if r:
        return json.loads(r["value"])
    models = [m["name"] for m in get_backend().list_models() if "embed" not in m["name"].lower()]
    if not models:
        raise InferenceUnavailable("No local chat model installed. Install one with your backend (e.g. `ollama pull ...`).")
    return models[0]


# nomic-embed-text and several other embedders expect task prefixes.
_PREFIXES = {"nomic-embed-text": ("search_document: ", "search_query: ")}


def embed_texts(texts: list[str], kind: str = "document") -> list[list[float]]:
    s = get_settings()
    pre = next((v for k, v in _PREFIXES.items() if s.embed_model.startswith(k)), ("", ""))
    p = pre[0] if kind == "document" else pre[1]
    return get_backend().embed(s.embed_model, [p + t for t in texts])
