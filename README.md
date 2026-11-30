# VyaparOS

Local web app for Indian MSME owners (BUILD 2036). Deterministic tools handle money/dates/compliance; LLMs explain, extract, and draft through a mandatory privacy gateway. Every external action requires human approval.

## Architecture

```text
Browser (React/Vite/TanStack Query)
  -> FastAPI routers (/api/ingest, /intake, /runs SSE, /insights, /actions, /audit, /feedback, /metrics, /reports, /chat)
    -> Orchestrator (LangGraph-style state machine)
       intake_check -> scope_check -> cashflow+inventory+compliance -> optional websearch -> planner -> awaiting_approval -> STOP
    -> Deterministic tools (no LLM for money/dates)
       sql_facts.py, forecast.py, anomaly.py, rules_engine.py
    -> LLM Router + Privacy Gateway (all model calls)
       detector -> tokenizer -> vault -> egress_guard -> llm.complete -> rehydrate -> llm_calls audit
    -> Feedback loop
       capture decisions, approved_drafts (Chroma/fallback), acceptance rates, threshold proposals, edit distance, forecast trend
    -> SQLite (vyaparos.db) + Chroma/fallback draft memory
```

## Windows PowerShell Setup

### Prerequisites
- Python 3.11+ (tested on 3.15)
- Node.js 20+ / npm

### Backend
```powershell
cd C:\Users\FIROZ\vyaparos\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env -ErrorAction SilentlyContinue  # optional; .env already created
python -m uvicorn app.main:app --reload --port 8000
```

### Frontend
```powershell
cd C:\Users\FIROZ\vyaparos\frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Environment Variables (`backend/.env`)

```env
GEMINI_API_KEY=           # optional
GROQ_API_KEY=             # optional
OPENROUTER_API_KEY=       # optional
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=llama3.2
# VYAPAROS_DB=C:\Users\FIROZ\vyaparos\backend\vyaparos.db
# VYAPAROS_VAULT_KEY=
# VYAPAROS_VAULT_PATH=
# VYAPAROS_CACHE_PATH=
```

No keys: app runs with deterministic stub LLM replies. Fallback order: Gemini Flash → Groq → OpenRouter `:free` → Ollama.

## Tests / Eval

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m pytest -q
cd ..
python eval/run_eval.py
```

## Key Rules
- No LLM for money/dates/rule decisions.
- All LLM/embedding/web calls go through `llm.complete()` + privacy gateway.
- HITL required; approve/edit/reject with reason.
- Low-confidence extractions go to intake review queue.
- Compliance answers cite rule id/source; thresholds from `backend/app/data/compliance_rules.json`.
- Web search is fallback only: masked, cited, labeled "from the web, not verified", never triggers action.
- Synthetic data only.