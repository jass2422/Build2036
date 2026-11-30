# VyaparOS 90-Second Demo Script

## Setup
- Backend: `cd backend; .\.venv\Scripts\Activate.ps1; python -m uvicorn app.main:app --reload --port 8000`
- Frontend: `cd frontend; npm run dev` → open `http://localhost:5173`
- Use synthetic data in `backend/app/data/synthetic_invoices/`.

## 0:00–0:10 — Hook
"VyaparOS is a local AI operating system for MSMEs. Money and dates are deterministic; LLM only explains and drafts. Every action needs human approval."

## 0:10–0:25 — Ingest + Masked Prompt
1. Go to **Ingest**. Upload `invoice_1.pdf` (synthetic besan invoice).
2. Show extraction result: supplier/GSTIN/invoice/date/amount/GST, confidence.
3. Open **LLM Audit**, enter a recent `llm_call` id (from DB/API) and show **masked prompt** with `[GSTIN_*]`/PII tokens and token legend.

## 0:25–0:45 — Ranked Actions
1. Go to **Live Trace** or create run via API/UI flow; open **Command Center**.
2. Show planted actions: Pay Shree Besan Suppliers (4 days, rule cited MSMED/43B(h)), Reorder Besan, Send 52-day reminder to Rajasthan Namkeen Retailer.
3. Point out ranking: `rupee_impact × urgency × acceptance_rate`.

## 0:45–1:05 — Approve Two
1. Go to **Approval Inbox**.
2. Approve pay-supplier action, edit reminder draft and approve/edit-send. Reject reorder with reason.
3. Show result/outbox queued messages.

## 1:05–1:20 — Feedback Moves Metric
1. Go to **Learning Loop / Feedback**.
2. Record outcome for approved action (paid/recovered).
3. Show acceptance/edit/outcome metrics and explain: next planner ranking uses updated acceptance rate; reject reasons create threshold proposals (not auto-applied).

## 1:20–1:30 — Close
"Local-first, PII-masked before LLM, deterministic rules cited, HITL enforced, and every decision feeds the learning loop."