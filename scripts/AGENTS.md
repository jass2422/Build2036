# VyaparOS: project rules for the coding agent

## What we are building
VyaparOS is a local web app for BUILD 2036 (Frontier 6: The Rise of New India, MSME digitization, Indore).
Persona: Sunita Joshi, owner of a 14-person namkeen unit in Indore. Hindi-first, voice and photo friendly.
The app reads invoices, orders and stock records, finds cash, stock and compliance risks, and proposes
actions that the owner approves in one tap. All data is synthetic or open data. Nothing is real.

## Stack
- Frontend: React + Vite + TypeScript, TanStack Query, Recharts. Folder: `frontend/`
- Backend: Python 3.11+, FastAPI, SQLite (SQLAlchemy), ChromaDB, pandas, statsmodels, scikit-learn. Folder: `backend/app/`
- Orchestration: plain Python state machine that saves state to the `runs` table and pauses at the approval step.
- LLM: OpenAI-compatible client with fallback chain Gemini Flash > Groq (gpt-oss-120b) > OpenRouter :free > Ollama.
  Keys come from `.env` (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`). Never hardcode keys.
- Runs on Windows (PowerShell) and Linux. Use cross-platform commands and pathlib.

## Folder layout
```
backend/app/
  main.py
  api/        routers: ingest, intake, runs, insights, actions, audit, feedback, reports, chat
  core/       config.py, llm_router.py, cache.py
  privacy/    detector.py, tokenizer.py, vault.py, egress_guard.py, rehydrate.py
  agents/     orchestrator.py, intake.py, cashflow.py, inventory.py, compliance.py, websearch.py, planner.py, report.py
  tools/      sql_facts.py, forecast.py, anomaly.py, rules_engine.py, rag.py, ocr.py, search.py
  feedback/   capture.py, learner.py, metrics.py
  db/         models.py, seed.py
  data/       compliance_rules.json, synthetic generators
backend/tests/
eval/         golden_cases.yaml, run_eval.py
frontend/src/ pages/, components/, api/, state/
```

## Hard rules (never break)
1. **No LLM for money or dates.** Amounts, ageing, due dates, stock cover and legal deadlines come from SQL/Python tools. The LLM only explains and drafts.
2. **Every model, embedding and web call goes through `llm.complete()`**, which runs the privacy gateway: detect PII (GSTIN, PAN, Aadhaar, phone, UPI, account no., party names, amounts), replace with tokens, run the egress guard (block if PII remains), call, re-hydrate locally, log the masked prompt and reply to `llm_calls`.
3. **Human in the loop.** Nothing is sent or executed without an owner decision (approve, edit, reject). Low-confidence extractions go to the intake review queue first. Nothing moves money.
4. **Feedback loop.** Store every decision with reason, and later outcomes. Edited drafts become few-shot examples in the `approved_drafts` Chroma collection. Learning is at prompt/RAG/threshold level only.
5. **Compliance answers cite the rule** (rule id and source). Thresholds live in `compliance_rules.json`, not in code.
6. Web search is a fallback for out-of-scope questions only. Masked query, cited, labelled "from the web, not verified", never triggers an action.
7. Synthetic data only. No real names, GSTINs or phone numbers.

## Output rules to save tokens
- Reply in 3 lines or fewer. No explanations unless asked.
- Do not re-print files you wrote. List changed file paths only.
- Run the tests and report only pass/fail counts and the first failing assertion.
- Prefer editing small functions over rewriting files. Ask one question only if truly blocked.
