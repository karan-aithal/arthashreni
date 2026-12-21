"""A model served on this machine through the OpenAI-style chat API (LM Studio or llama.cpp's llama-server).

Only loopback addresses are accepted: portfolio figures go into the prompt and must not leave the machine.
"""

import re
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
            response = self._client.post("chat/completions", json=body)
            response.raise_for_status()
            text = response.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailable(str(exc)) from exc
        return THINKING.sub("", text or "").strip()
