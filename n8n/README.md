# VeriLedger n8n Workflows

Three **core workflows** (Phase 3) and three **channel integrations** (Phase 4) orchestrate invoice intake, human-in-the-loop exception review, notifications, and fail-closed error handling:

| File | Workflow Name | Phase | Role |
|---|---|---|---|
| `workflows/01_intake.json` | **Ingest VeriLedger invoice** | Core | Webhook (`POST /veriledger/intake`) → FastAPI `POST /api/v1/documents/ingest` → deterministic Switch (`200 Posted`, `202 Review Sub-workflow`, `409 Duplicate`, `500 Fail-Closed`) + wired error branch. |
| `workflows/02_review_loop.json` | **Review VeriLedger flagged invoice** | Core | Registers `$execution.resumeUrl` with FastAPI → emails reviewer a Console link (no one-click approval buttons!) → `Wait` up to `24h` for FastAPI callback → notifies decision recorded or sends 24h reminder (**never auto-approves**). |
| `workflows/03_error_handler.json` | **Handle VeriLedger workflow errors** | Core | Shared `Error Trigger` linked via `settings.errorWorkflow`: emails ops with correlation ID and calls `POST /api/v1/documents/{id}/mark-failed` when a `document_id` is present. |
| `workflows/04_gmail_intake_trigger.json` | **Poll Gmail for VeriLedger invoices** | Channel | Polls unread Gmail messages with PDF attachments (`VeriLedger` / `invoice` / `فاتورة`), forwards the PDF binary to Intake webhook, and marks accepted emails (`200/202/409`) as read while leaving `5xx` unread. |
| `workflows/05_drive_intake_trigger.json` | **Poll Google Drive for VeriLedger invoices** | Channel | Watches a Google Drive drop folder for new PDF invoices, downloads the PDF binary, and forwards it to the Intake webhook with a `gdrive-<file_id>` correlation ID. |
| `workflows/06_slack_review_alert.json` | **Notify Slack for VeriLedger review** | Channel | Modular sub-workflow that sends flagged-invoice alerts to `#ap-reviews` with a direct Console link and **zero one-click Slack approval buttons**. |

## Required Credential Setup (One-Time in n8n UI)

1. In n8n **Credentials → Add Credential**, create a **Header Auth** (`httpHeaderAuth`) credential named **`VeriLedger Service Key`**:
   - **Name:** `X-Service-Key`
   - **Value:** the exact `N8N_SERVICE_KEY` from your `.env`
2. Select **`VeriLedger Service Key`** on these 3 HTTP Request nodes:
   - `Ingest VeriLedger invoice` → `Ingest PDF via FastAPI`
   - `Review VeriLedger flagged invoice` → `Register Resume Callback`
   - `Handle VeriLedger workflow errors` → `Mark Document Failed`
3. Connect **Gmail OAuth2** (`gmailOAuth2`) on `02_review_loop`, `03_error_handler`, and `04_gmail_intake_trigger`.
4. Connect **Google Drive OAuth2** (`googleDriveOAuth2Api`) and pick your target drop folder on `05_drive_intake_trigger`.
5. Connect **Slack API** (`slackApi`, Bot User OAuth Token `xoxb-...` with `chat:write`, `channels:read`, `groups:read`) and pick `#ap-reviews` on `06_slack_review_alert`.

## CI Validation

```bash
python n8n/validate_workflows.py
```
