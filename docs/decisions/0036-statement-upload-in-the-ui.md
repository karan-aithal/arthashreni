# ADR-0036: Statement upload in the web UI

Status: Accepted, 2026-12-28 (requested by the investor). Changes no Part A invariant. Amends ADR-0028.

## Context
ADR-0028 kept imports in the CLI. The investor asked to upload Coin tradebooks in the browser instead.

## Decision
- **Three new writes**, all through `lib/write.ts` (session cookie plus CSRF token): `POST /imports/preview`, `POST /imports/{id}/commit` and `POST /imports/{id}/reject`. The web test allows only these paths in addition to the earlier ones.
- **This is the first UI action that writes ledger rows.** It runs the same preview and commit code as the CLI, so duplicate detection, the hand-confirmed SIP check, lot rebuilding and reconciliation all apply.
- **Uploading never commits.** The page shows every row as the file states it. The investor then adds the new rows, after a confirmation, or discards the preview.
- **Stricter than the CLI:** a batch with blocking, ambiguous or rejected rows cannot be added from the page. Leaving rows out on purpose (`--accept-skipped`) stays in the CLI.
- **Inbox previews** can be reviewed and added on the same page.
- **File handling:** `.csv` and `.xlsx` up to 20 MB, sent as raw bytes, which avoids a multipart dependency. The name is only a label. The file is written to a temporary folder and deleted after parsing; the raw rows stay in the database as before (C1).
- **CAS PDFs stay in the CLI**, because they need a password. INDmoney files can be uploaded, but their layout is still assumed (V15).
- **Read-only additions:** `GET /imports/{id}` and `GET /accounts`.

## Consequences
Creating accounts and assets stays in the CLI, so a row for an unknown fund is shown as rejected with the reason.
