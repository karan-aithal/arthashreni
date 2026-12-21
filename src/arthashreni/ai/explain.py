"""Ask the model, verify, regenerate once, else use the template (F5, invariant 13). Every call is logged."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from arthashreni.ai.client import LLMUnavailable
from arthashreni.ai.prompt import PROMPT_VERSION, build
from arthashreni.ai.verify import Payload, check

ATTEMPTS = 2


class Model(Protocol):
    name: str

    def generate(self, system: str, prompt: str) -> str: ...


@dataclass(frozen=True)
class Call:
    model: str
    prompt_version: str
    inputs_sha256: str
    output: str
    accepted: bool
    problems: tuple[str, ...]


@dataclass(frozen=True)
class Explanation:
    text: str
    source: str  # "llm" or "template"
    note: str = ""  # why the template was used


def explain(payload: Payload, template: str, model: Model | None, log: Callable[[Call], None]) -> Explanation:
    if model is None:
        return Explanation(template, "template", "no model configured")
    system, prompt = build(payload)
    note = retry = ""
    for _ in range(ATTEMPTS):
        try:
            output = model.generate(system, prompt + retry)
        except LLMUnavailable as exc:
            return Explanation(template, "template", f"model unavailable: {exc}")
        rendered, problems = check(output, payload)
        digest = hashlib.sha256(f"{system}\0{prompt}{retry}".encode()).hexdigest()
        log(Call(model.name, PROMPT_VERSION, digest, output, not problems, tuple(problems)))
        if not problems:
            return Explanation(rendered, "llm")
        note = "; ".join(problems[:3])
        # at temperature 0 the same prompt gives the same answer, so say what was wrong
        retry = f"\n\nYour last answer was rejected: {note}. Write it again and follow every rule."
    return Explanation(template, "template", f"model text rejected: {note}")
