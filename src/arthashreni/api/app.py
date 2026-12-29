"""FastAPI application. Thin layer; binds to localhost only (ADR-0012)."""

import logging

from fastapi import FastAPI
from pydantic import BaseModel
from sqlalchemy import text

from arthashreni import __version__
from arthashreni.api.auth import router as auth_router
from arthashreni.api.imports import router as imports_router
from arthashreni.api.ledger import router as ledger_router
from arthashreni.api.manage import router as manage_router
from arthashreni.api.plan import router as plan_router
from arthashreni.api.policy import router as policy_router
from arthashreni.api.portfolio import router as portfolio_router
from arthashreni.api.review import router as review_router
from arthashreni.api.sources import router as sources_router
from arthashreni.api.spending import router as spending_router
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope

log = logging.getLogger(__name__)

app = FastAPI(title="ArthaShreni API", version=__version__)
app.include_router(auth_router)
app.include_router(sources_router)
app.include_router(portfolio_router)
app.include_router(ledger_router)
app.include_router(imports_router)
app.include_router(review_router)
app.include_router(plan_router)
app.include_router(spending_router)
app.include_router(policy_router)
app.include_router(manage_router)


class Health(BaseModel):
    status: str
    dataset: str
    database: str
    version: str


@app.get("/health")
def health() -> Health:
    dataset = get_settings().dataset
    try:
        with session_scope() as db:
            db.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:  # health must report, not crash
        log.warning("health: database unavailable", extra={"data": {"error": str(exc)}})
        database = "unavailable"
    return Health(
        status="ok" if database == "ok" else "degraded",
        dataset=dataset.upper(),
        database=database,
        version=__version__,
    )
