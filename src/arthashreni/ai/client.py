"""A model served on this machine through the OpenAI-style chat API (LM Studio or llama.cpp's llama-server).

Only loopback addresses are accepted: portfolio figures go into the prompt and must not leave the machine.
"""

import re
from typing import Any
from urllib.parse import urlsplit

import httpx

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
THINKING = re.compile(r"<think>.*?(?:</think>|\Z)", re.DOTALL)


class LLMUnavailable(Exception):
    """The model cannot answer; the caller falls back to the template."""


class LocalModel:
    def __init__(
        self,
        base_url: str,
        name: str,
        *,
        timeout: int = 120,
        max_tokens: int = 600,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        url = urlsplit(base_url)
        if url.scheme != "http" or url.hostname not in LOOPBACK:
            raise ValueError("the model server must be local (http on 127.0.0.1)")
        self.name = name
        self._root = f"{url.scheme}://{url.netloc}"
        self._max_tokens = max_tokens
        self._client = httpx.Client(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            trust_env=False,  # no proxy
        )

    def generate(self, system: str, prompt: str) -> str:
        body = {
            "model": self.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": self._max_tokens,
            "stream": False,
            # no "thinking" (F5): LM Studio reads reasoning_effort, llama-server the template switch
            "reasoning_effort": "none",
            "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            text = self._post("chat/completions", body)["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailable(str(exc)) from exc
        return THINKING.sub("", text or "").strip()

    def embed(self, texts: list[str]) -> list[Any]:
        """One vector per text, passed through as received (the database does the arithmetic)."""
        try:
            vectors = [
                item["embedding"]
                for item in self._post("embeddings", {"model": self.name, "input": texts})["data"]
            ]
        except (KeyError, TypeError) as exc:
            raise LLMUnavailable(str(exc)) from exc
        if len(vectors) != len(texts):
            raise LLMUnavailable(f"{len(vectors)} vectors for {len(texts)} texts")
        return vectors

    def reachable(self) -> bool:
        try:
            return self._client.get("models", timeout=5).is_success
        except httpx.HTTPError:
            return False

    def quantization(self) -> str:
        """As LM Studio reports it, for the inference log; "unknown" from any other server."""
        try:
            response = self._client.get(f"{self._root}/api/v0/models/{self.name}")
            response.raise_for_status()
            return str(response.json()["quantization"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return "unknown"

    def _post(self, path: str, body: dict[str, Any]) -> Any:
        try:
            response = self._client.post(path, json=body)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMUnavailable(str(exc)) from exc
