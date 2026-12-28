"""The explanation after the monthly draft (ADR-0040): it is saved beside the review, shown with a warning once the
review has moved on, never quotes rejected text, and can neither fail nor delay the monthly job."""

import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from arthashreni import assistant, jobs, notify
from arthashreni.ai.client import LocalModel
from arthashreni.ai.explain import Explanation
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.demo import seed_demo, seed_demo_policy
from arthashreni.demo_market import DEMO_TODAY, load_demo_market
from arthashreni.policy.recommendation import Recommendation
from arthashreni.review import monthly_review

pytestmark = pytest.mark.usefixtures("ledger_db")
PERIOD = DEMO_TODAY.replace(day=1)
GOOD = "The budget for {month} is {budget} [E:rec]."


@pytest.fixture(scope="module", autouse=True)
def demo(ledger_db: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    mp = pytest.MonkeyPatch()
    mp.setenv("ARTHA_RAW_DIR", str(tmp_path_factory.mktemp("raw")))
    get_settings.cache_clear()
    seed_demo()
    load_demo_market()
    seed_demo_policy()
    yield
    mp.undo()
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("ARTHA_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def server(answer: str | None) -> LocalModel:
    def handle(request: httpx.Request) -> httpx.Response:
        if answer is None:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

    return LocalModel("http://127.0.0.1:1234/v1", "fake", transport=httpx.MockTransport(handle))


def draft() -> tuple[Recommendation, tuple[str, ...]]:
    with session_scope("demo") as db:
        m = monthly_review(db, "demo", PERIOD, DEMO_TODAY)
    return m.recommendation, m.risk.level.drivers


def test_an_accepted_text_is_saved_and_goes_out_of_date_with_the_review(data: Path) -> None:
    rec, drivers = draft()
    assert assistant.load_explanation("demo", rec) is None
    assert assistant.explain_draft("demo", rec, drivers, server(GOOD)) == "llm"
    saved = assistant.load_explanation("demo", rec)
    assert (
        saved is not None
        and saved["current"]
        and saved["text"].startswith("The budget for November 2026 is Rs ")
    )
    (file,) = (data / "reports").iterdir()
    assert file.name == "explanation-demo-2026-11.json" and file.stat().st_mode & 0o777 == 0o600
    assert assistant.load_explanation("real", rec) is None  # the datasets stay apart
    later = rec.model_copy(update={"review_date": rec.review_date.replace(day=28)})
    assert assistant.load_explanation("demo", later)["current"]  # type: ignore[index]  # only the date moved
    changed = rec.model_copy(update={"risk_level": "SEVERE"})
    assert not assistant.load_explanation("demo", changed)["current"]  # type: ignore[index]
    file.write_text("{half a file")
    assert assistant.load_explanation("demo", rec) is None


@pytest.mark.parametrize(
    ("answer", "note"),
    [("Put 37% into gold today.", assistant.REJECTED), (None, assistant.UNAVAILABLE)],
)
def test_no_rejected_text_is_saved(data: Path, answer: str | None, note: str) -> None:
    rec, drivers = draft()
    assert assistant.explain_draft("demo", rec, drivers, server(answer)) == "template"
    saved = assistant.load_explanation("demo", rec)
    assert saved is not None and (saved["text"], saved["note"]) == ("", note)
    assert "gold" not in next((data / "reports").iterdir()).read_text()


def test_news_stays_out_of_the_draft_explanation() -> None:
    rec, drivers = draft()
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path + request.content.decode())
        return httpx.Response(200, json={"choices": [{"message": {"content": GOOD}}]})

    with session_scope("demo") as db:
        db.execute(
            text(
                "INSERT INTO news_events (dedupe_key, title, summary, url, published_at, sources) "
                "VALUES ('k', 'HEADLINE', '', 'https://example.org/n', now(), ARRAY['test'])"
            )
        )
    model = LocalModel("http://127.0.0.1:1234/v1", "fake", transport=httpx.MockTransport(handle))
    assistant.explain_draft("demo", rec, drivers, model)
    assert seen and not any("HEADLINE" in s or "embeddings" in s for s in seen)


def test_the_start_command_runs_only_when_no_server_answers(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = data / "started"
    monkeypatch.setenv("ARTHA_LLM_START_COMMAND", f"touch {marker}")
    get_settings.cache_clear()
    assistant.start_server(server(GOOD))
    assert not marker.exists()
    assistant.start_server(server(None))
    assert marker.exists()
    monkeypatch.setenv("ARTHA_LLM_START_COMMAND", "/no/such/program")
    get_settings.cache_clear()
    rec, drivers = draft()
    assert assistant.explain_draft("demo", rec, drivers, server(None)) == "template"  # noted, not raised


def test_the_job_is_finished_and_announced_before_the_model_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []
    monkeypatch.setattr(notify, "notify_review_ready", lambda *_a: order.append("told") or "sent")

    def slow_and_broken(*_a: Any, **_k: Any) -> Explanation:
        with session_scope("demo") as db:
            order.append(
                db.execute(
                    text("SELECT status FROM ref.job_runs WHERE job_name = :n ORDER BY id DESC LIMIT 1"),
                    {"n": jobs.monthly_name("demo")},
                ).scalar_one()
            )
        raise RuntimeError("model crashed")

    monkeypatch.setattr(assistant, "explain_review", slow_and_broken)
    assert jobs.run_monthly("demo", datetime(2027, 1, 4, 10, tzinfo=jobs.IST)) == "OK"
    assert order == ["told", "OK"]


def test_the_page_gets_the_saved_text(data: Path) -> None:
    from arthashreni.api.review import _view

    rec, drivers = draft()
    with session_scope("demo") as db:
        assert _view(db, rec, None)["explanation"] is None
        assistant.explain_draft("demo", rec, drivers, server(GOOD))
        shown = _view(db, rec, None)["explanation"]
    assert set(shown) == {"text", "note", "model", "written_at", "current"}
    assert json.dumps(shown)
