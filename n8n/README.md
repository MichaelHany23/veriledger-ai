# VeriLedger n8n Core Workflows

Three core workflows orchestrate invoice intake, human-in-the-loop exception review, and fail-closed error handling:

| File | Workflow Name | Role |
|---|---|---|
| `workflows/01_intake.json` | **Ingest VeriLedger invoice** | Webhook (`POST /veriledger/intake`) → FastAPI `POST /api/v1/documents/ingest` → deterministic Switch (`200 Posted`, `202 Review Sub-workflow`, `409 Duplicate`, `500 Fail-Closed`) + wired error branch (`5xx`). |
| `workflows/02_review_loop.json` | **Review VeriLedger flagged invoice** | Registers `$execution.resumeUrl` with FastAPI → emails reviewer a Console link (no one-click approval buttons!) → `Wait` up to `24h` for FastAPI callback → notifies decision recorded or sends 24h reminder (**never auto-approves**). |
| `workflows/03_error_handler.json` | **Handle VeriLedger workflow errors** | Shared `Error Trigger` linked via `settings.errorWorkflow`: emails ops with correlation ID and calls `POST /api/v1/documents/{id}/mark-failed` when a `document_id` is present. |

## Required Credential Setup (One-Time in n8n UI)

1. In n8n **Credentials → Add Credential**, create a **Header Auth** (`httpHeaderAuth`) credential named **`VeriLedger Service Key`**:
   - **Name:** `X-Service-Key`
   - **Value:** the exact `N8N_SERVICE_KEY` from your `.env`
2. Select **`VeriLedger Service Key`** on these 3 HTTP Request nodes:
   - `Ingest VeriLedger invoice` → `Ingest PDF via FastAPI`
   - `Review VeriLedger flagged invoice` → `Register Resume Callback`
   - `Handle VeriLedger workflow errors` → `Mark Document Failed`
3. Confirm your **Gmail OAuth2** credential on the notification nodes, then activate **Ingest VeriLedger invoice** and **Review VeriLedger flagged invoice**.

## CI Validation

```bash
python n8n/validate_workflows.py
```
