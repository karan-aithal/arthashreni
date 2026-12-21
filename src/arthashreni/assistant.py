"""The monthly explanation by the local model (F5): builds the validated payload from a finished review,
retrieves news with provenance, and logs every model call. It runs after the decision and can change none of
it."""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from arthashreni.ai.client import LLMUnavailable, LocalModel
from arthashreni.ai.explain import Call, Explanation, Model, explain
from arthashreni.ai.verify import NUMBER, Fact, Payload
from arthashreni.policy.recommendation import Action, Recommendation

# A model obeying injected text could write "sell everything": no number, valid citation. So a trade word is
# accepted only when the recommendation itself carries the matching action.
SELL_WORDS = ("sell", "sells", "selling", "redeem", "redemption", "exit", "liquidate", "switch")
BUY_WORDS = ("buy", "buys", "buying")
ALWAYS_BANNED = ("cancel", "panic", "guaranteed")
NEWS_LIMIT = 3


@dataclass(frozen=True)
class News:
    id: int
    title: str
    summary: str
    url: str
    published_at: datetime

    @property
    def text(self) -> str:
        return f"{self.title}. {self.summary}".strip()

    @property
    def evidence(self) -> str:
        return f"{self.text}\n(published {self.published_at:%Y-%m-%d}, {self.url})"


def _money(v: Decimal) -> str:
    return f"Rs {v:,.2f}"


def build_payload(rec: Recommendation, level_drivers: tuple[str, ...], news: tuple[News, ...]) -> Payload:
    env = rec.envelope
    facts = {
        "month": Fact(None, f"{rec.period:%B %Y}", "month under review"),
        "review_date": Fact(None, rec.review_date.isoformat(), "date of the review"),
        "budget": Fact(rec.budget_inr, _money(rec.budget_inr), "monthly budget"),
        "committed_sip": Fact(
            env.committed_sip_inr, _money(env.committed_sip_inr), "already committed to SIPs"
        ),
        "new_money": Fact(env.new_allocations_inr, _money(env.new_allocations_inr), "new allocations"),
        "to_reserve": Fact(env.reserve_transfers_inr, _money(env.reserve_transfers_inr), "moved to reserves"),
        "unallocated": Fact(env.unallocated_inr, _money(env.unallocated_inr), "held as cash"),
        "risk_level": Fact(None, rec.risk_level, "market risk level, not the investor's profile"),
        "confidence": Fact(None, rec.confidence, "confidence in the data, computed by code"),
        "overall_action": Fact(None, rec.overall_action.value, "overall action of this review"),
    }
    evidence = {
        "rec": f"Monthly recommendation: overall action {rec.overall_action.value}.",
        # metric names with digits would read as numbers
        "risk": "Risk engine drivers: "
        + ("; ".join(level_drivers).replace("top3_weight", "weight of the largest holdings") or "none"),
    }
    for i, line in enumerate(rec.lines, 1):
        key = f"line:{i}"
        facts[key] = Fact(line.amount_inr, _money(line.amount_inr), f"amount for {line.subject}")
        evidence[key] = f"{line.action.value} {line.subject}: " + "; ".join(line.reasons)
    # numbers inside the engine's own reasons may be quoted; numbers inside news may not
    names = tuple(line.subject for line in rec.lines)
    for eid, body in evidence.items():
        for name in names:
            body = body.replace(name, " ")
        # digits glued to a letter are labels such as "(B1)", not figures
        found = (m for m in NUMBER.finditer(body) if not body[: m.start()][-1:].isalpha())
        for i, m in enumerate(found):
            value = Decimal(m.group().rstrip("%").replace(",", ""))
            facts[f"{eid}.n{i}"] = Fact(value, m.group(), f"figure in evidence {eid}")
    evidence |= {f"news:{n.id}": n.evidence for n in news}
    actions = {line.action for line in rec.lines}
    banned: tuple[str, ...] = ALWAYS_BANNED
    banned += () if Action.REDUCE in actions else SELL_WORDS
    banned += () if Action.ACCUMULATE in actions else BUY_WORDS
    return Payload(facts, evidence, names=names, banned=banned)


def index_news(db: Session, model: LocalModel) -> int:
    """Embed news not yet embedded by this model. Returns how many were added."""
    rows = db.execute(
        text(
            "SELECT n.id, n.title, n.summary, n.url, n.published_at FROM news_events n WHERE NOT EXISTS "
            "(SELECT 1 FROM embeddings e WHERE e.evidence_kind = 'NEWS' AND e.evidence_id = n.id "
            "AND e.model = :m) ORDER BY n.id"
        ),
        {"m": model.name},
    ).all()
    items = [News(*r) for r in rows]
    if not items:
        return 0
    for item, vector in zip(items, model.embed([n.text for n in items]), strict=True):
        db.execute(
            text(
                "INSERT INTO embeddings (evidence_kind, evidence_id, model, text_sha256, vector) "
                "VALUES ('NEWS', :i, :m, :h, CAST(:v AS real[]))"
            ),
            {"i": item.id, "m": model.name, "h": hashlib.sha256(item.text.encode()).hexdigest(), "v": vector},
        )
    return len(items)


def retrieve(db: Session, model: LocalModel, query: str, limit: int = NEWS_LIMIT) -> tuple[News, ...]:
    """The news closest to `query` (cosine similarity, computed in SQL)."""
    index_news(db, model)
    vector: Any = model.embed([query])[0]
    rows = db.execute(
        text(
            "SELECT n.id, n.title, n.summary, n.url, n.published_at FROM embeddings e "
            "JOIN news_events n ON n.id = e.evidence_id "
            "CROSS JOIN LATERAL (SELECT sum(a * b) / nullif(sqrt(sum(a * a)) * sqrt(sum(b * b)), 0) AS score "
            "  FROM unnest(e.vector, CAST(:v AS real[])) AS t(a, b)) s "
            "WHERE e.evidence_kind = 'NEWS' AND e.model = :m ORDER BY s.score DESC NULLS LAST, n.id LIMIT :k"
        ),
        {"v": vector, "m": model.name, "k": limit},
    ).all()
    return tuple(News(*r) for r in rows)


def log_call(db: Session, call: Call, quantization: str, purpose: str = "monthly_explanation") -> None:
    db.execute(
        text(
            "INSERT INTO llm_calls (purpose, model, quantization, prompt_version, inputs_sha256, output, "
            "accepted, problems) VALUES (:pu, :m, :q, :pv, :h, :o, :a, :pr)"
        ),
        {
            "pu": purpose, "m": call.model, "q": quantization, "pv": call.prompt_version,
            "h": call.inputs_sha256, "o": call.output, "a": call.accepted, "pr": list(call.problems),
        },
    )  # fmt: skip


def explain_review(
    db: Session,
    rec: Recommendation,
    level_drivers: tuple[str, ...],
    model: Model | None,
    embedder: LocalModel | None = None,
) -> Explanation:
    """A checked explanation, or the reason there is none. News is left out if it cannot be retrieved."""
    news: tuple[News, ...] = ()
    if model is not None and embedder is not None:
        try:
            query = "; ".join(line.subject for line in rec.lines) or "Indian markets"
            news = retrieve(db, embedder, query)
        except LLMUnavailable:
            news = ()
    quantization = model.quantization() if isinstance(model, LocalModel) else "unknown"
    return explain(
        build_payload(rec, level_drivers, news), "", model, lambda c: log_call(db, c, quantization)
    )
