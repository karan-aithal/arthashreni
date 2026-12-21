"""Local model tables (Phase 8): the inference log and embeddings used for retrieval.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-21

Both are append-only, in each dataset schema (DEMO and REAL stay apart). The log keeps what F5 asks for, including
rejected answers. An embedding is tied to the exact text it was made from (`text_sha256`), so retrieval can say
where a result came from. Vectors are plain `real[]`; similarity is computed in SQL, so no extension (ADR-0031).
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

APP_ROLE = {"demo": "artha_demo", "real": "artha_real"}
TABLES = ["llm_calls", "embeddings"]


def dataset_sql(s: str) -> list[str]:
    stmts = [
        f"""CREATE TABLE {s}.llm_calls (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            called_at timestamptz NOT NULL DEFAULT now(),
            purpose text NOT NULL CHECK (length(purpose) > 0),
            model text NOT NULL,
            quantization text NOT NULL,
            prompt_version text NOT NULL,
            inputs_sha256 text NOT NULL,
            output text NOT NULL,
            accepted boolean NOT NULL,
            problems text[] NOT NULL
        )""",
        f"""CREATE TABLE {s}.embeddings (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            evidence_kind text NOT NULL CHECK (evidence_kind IN ('NEWS')),
            evidence_id bigint NOT NULL,
            model text NOT NULL,
            text_sha256 text NOT NULL,
            vector real[] NOT NULL CHECK (cardinality(vector) > 0),
            recorded_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (evidence_kind, evidence_id, model, text_sha256)
        )""",
    ]
    for t in TABLES:
        stmts += [
            f"CREATE TRIGGER {t}_append_only BEFORE UPDATE OR DELETE ON {s}.{t} "
            "FOR EACH ROW EXECUTE FUNCTION ref.reject_mutation()",
            f"CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON {s}.{t} "
            "FOR EACH STATEMENT EXECUTE FUNCTION ref.reject_mutation()",
        ]
    stmts.append(f"GRANT SELECT, INSERT ON {', '.join(f'{s}.{t}' for t in TABLES)} TO {APP_ROLE[s]}")
    return stmts


def upgrade() -> None:
    for s in ("demo", "real"):
        for stmt in dataset_sql(s):
            op.execute(stmt)


def downgrade() -> None:
    for s in ("demo", "real"):
        for t in TABLES:
            op.execute(f"DROP TABLE {s}.{t}")
