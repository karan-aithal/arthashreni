"""Checks on model text (F5). Pure. A rejection only costs the template fallback, so every rule is strict.

A sentence passes only if it cites known evidence, names only known placeholders, and every number left in it
equals a computed value at the precision written, with the same sign and the same percent-ness.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class Fact:
    """A value code computed. `value` is None for text facts such as dates."""

    value: Decimal | None
    text: str  # how code prints it: "Rs 61,649.99", "4.37%"
    label: str = ""  # what it means, so the model words it correctly


@dataclass(frozen=True)
class Payload:
    facts: Mapping[str, Fact]  # placeholder key -> fact
    evidence: Mapping[str, str]  # citable id -> text, possibly from untrusted sources
    names: tuple[str, ...] = ()  # asset names, some contain digits
    banned: tuple[str, ...] = ()  # advice words the computed result does not call for


CITATION = re.compile(r"\[E:([^\]\s]+)\]")
PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_.:-]+)\}")
NUMBER = re.compile(r"(?<![\d.,])-?\d+(?:,\d+)*(?:\.\d+)?%?")
NUMBER_WORDS = re.compile(
    r"\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen"
    r"|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand"
    r"|lakhs?|crores?|million|billion|trillion|half|halved|quarter|double[ds]?|triple[ds]?|dozens?"
    r"|one\s+per\s?cent)\b",
    re.IGNORECASE,
)


def _sentences(text: str) -> list[str]:
    # "… rose. [E:1]" is one cited sentence: move trailing citations in front of the full stop
    text = re.sub(r"([.!?])((?:\s*\[E:[^\]\s]+\])+)", r"\2\1", text)
    return [s for s in (p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", text)) if s]


def _matches(literal: str, facts: Mapping[str, Fact]) -> bool:
    percent = literal.endswith("%")
    digits = literal.rstrip("%").replace(",", "")
    wanted = Decimal(digits)
    step = Decimal(1).scaleb(-len(digits.partition(".")[2]))
    return any(
        f.value is not None
        and f.text.endswith("%") == percent
        and f.value.quantize(step, ROUND_HALF_UP) == wanted
        for f in facts.values()
    )


def _number_problems(sentence: str, payload: Payload) -> list[str]:
    bare = PLACEHOLDER.sub(" ", CITATION.sub(" ", sentence))
    known = [*payload.names, *(f.text for f in payload.facts.values() if f.value is None)]
    for text in sorted(known, key=len, reverse=True):
        bare = re.sub(rf"(?<!\w){re.escape(text)}(?!\w)", " ", bare)
    found = []
    if "{" in bare or "}" in bare:
        found.append("broken placeholder")
    if any(unicodedata.numeric(c, None) is not None and c not in "0123456789" for c in bare):
        found.append("number written in other characters")
    found += [f"number word: {w}" for w in NUMBER_WORDS.findall(bare)]
    for m in NUMBER.finditer(bare):
        glued = bare[: m.start()][-1:].isalpha() or bare[m.end() :][:1].isalpha()
        if glued or not _matches(m.group(), payload.facts):
            found.append(f"unverified number: {m.group()}")
    return found


def check(text: str, payload: Payload) -> tuple[str, list[str]]:
    """(text with placeholders filled, problems). Use the text only when there are no problems."""
    sentences = _sentences(text)
    problems = [] if sentences else ["empty answer"]
    for s in sentences:
        cited = CITATION.findall(s)
        if not cited:
            problems.append(f"no citation: {s[:60]}")
        problems += [f"unknown evidence: {c}" for c in cited if c not in payload.evidence]
        problems += [f"unknown placeholder: {k}" for k in PLACEHOLDER.findall(s) if k not in payload.facts]
        problems += [
            f"advice not in the recommendation: {w}"
            for w in payload.banned
            if re.search(rf"\b{w}\b", s, re.IGNORECASE)
        ]
        problems += _number_problems(s, payload)
    rendered = PLACEHOLDER.sub(
        lambda m: payload.facts[m[1]].text if m[1] in payload.facts else m[0], text.strip()
    )
    return rendered, problems
