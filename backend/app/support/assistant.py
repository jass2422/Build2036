from __future__ import annotations

import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from app.tools.rules_engine import evaluate_rules
from app.tools.sql_facts import cash_position, payables_due, receivables_ageing, stock_cover_days

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")

_PATTERNS: list[tuple[str, list[str]]] = [
    ("language", [r"\blanguage\b", r"\bhindi\b", r"\benglish\b", r"answer in", r"reply in", "भाषा", "हिंदी", "हिन्दी", "अंग्रेजी"]),
    ("actions", [r"\baction", r"\bapprove", r"\breject", r"\bedit\b", r"\bpending\b", r"\brecommend", r"\bsuggest", "कार्रवाई", "लंबित", "सुझाव", "स्वीकार"]),
    ("compliance", [r"\bcompliance\b", r"\bgst\b", r"\brule", r"\bmsmed\b", r"\b43b\b", r"\bdeadline\b", "अनुपालन", "नियम", "जीएसटी", "एमएसएमईडी"]),
    ("payables", [r"\bpayable", r"\bsupplier", r"\bpayment", r"\bpay ", r"\bdue\b", "भुगतान", "सप्लायर", "देना", "लेनदार"]),
    ("receivables", [r"\breceivable", r"\boverdue", r"\boutstanding", r"\bunpaid", r"\brecover", r"\budhaar", "बकाया", "उधार", "वसूली", "रिसिवेबल"]),
    ("inventory", [r"\bstock\b", r"\binventory", r"\breorder", r"\bitem", "स्टॉक", "पुनः ऑर्डर", "रिआर्डर", "माल"]),
    ("cash", [r"\bcash\b", r"\bbalance\b", r"\bliquidity", r"\bfunds\b", r"\bnet position\b", "नकद", "कैश", "बैलेंस", "पैसा", "्रवाह"]),
    ("help", [r"\bhow\b", r"\buse\b", r"\bhelp\b", r"\brun id\b", r"\bllm id\b", r"\baudit\b", "कैसे", "उपयोग", "मदद", "आईडी"]),
    ("summary", [r"\bsummary\b", r"\bweekly\b", r"\breport\b", r"\boverview\b", r"\btoday\b", "सारांश", "साप्ताहिक", "रिपोर्ट", "आज"]),
]


def _inr(value: Any) -> str:
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0.0
    negative = amount < 0
    digits = str(abs(int(round(amount))))
    if len(digits) > 3:
        head = digits[: len(digits) % 3 or 3]
        tail = digits[len(head) :]
        grouped = head + "," + ",".join(tail[i : i + 3] for i in range(0, len(tail), 3))
    else:
        grouped = digits
    return ("-" if negative else "") + "₹" + grouped


def resolve_language(message: str, lang: str | None = None) -> str:
    text = (message or "").strip().lower()
    if any(word in text for word in ["answer in english", "reply in english", "in english"]):
        return "en"
    if any(word in text for word in ["answer in hindi", "reply in hindi", "in hindi", "हिंदी में", "हिन्दी में"]):
        return "hi"
    if _DEVANAGARI.search(message or ""):
        return "hi"
    if lang in {"en", "hi"}:
        return lang
    roman_hindi = [r"\bkitna\b", r"\bkaise\b", r"\bkya\b", r"\bpaisa\b", r"\buddhaar\b", r"\bhai\b", r"\bchahiye\b"]
    if any(re.search(pattern, text) for pattern in roman_hindi):
        return "hi"
    return "en"


def detect_intent(message: str) -> str:
    text = (message or "").lower()
    for intent, patterns in _PATTERNS:
        if any(re.search(pattern, text) for pattern in patterns):
            return intent
    return "scope"


def _table_names(conn: sqlite3.Connection) -> set[str]:
    try:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    except sqlite3.Error:
        return set()


def _dict_rows(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    except sqlite3.Error:
        return []


def build_facts(db_path: str | Path) -> dict[str, Any]:
    db = Path(db_path)
    facts: dict[str, Any] = {"as_of": date.today().isoformat()}

    try:
        facts["cash_position"] = cash_position(as_of=facts["as_of"], db_path=db)
    except Exception:
        facts["cash_position"] = {}

    try:
        ageing = receivables_ageing(as_of=facts["as_of"], db_path=db)
        invoices = sorted(
            [inv for inv in ageing.get("invoices", []) if float(inv.get("days_outstanding", 0) or 0) >= 45],
            key=lambda inv: float(inv.get("days_outstanding", 0) or 0),
            reverse=True,
        )[:5]
        facts["receivables_ageing"] = {
            "total": ageing.get("total", 0),
            "buckets": ageing.get("buckets", {}),
            "top_overdue": invoices,
        }
    except Exception:
        facts["receivables_ageing"] = {"total": 0, "buckets": {}, "top_overdue": []}

    try:
        due = payables_due(7, as_of=facts["as_of"], db_path=db)
        facts["payables"] = {"count": len(due), "total": sum(float(p.get("outstanding", 0) or 0) for p in due), "due": due[:5]}
    except Exception:
        facts["payables"] = {"count": 0, "total": 0, "due": []}

    with sqlite3.connect(str(db)) as conn:
        conn.row_factory = sqlite3.Row
        tables = _table_names(conn)

        items: list[dict[str, Any]] = []
        if "items" in tables:
            for row in _dict_rows(conn, "SELECT item_id, name, stock_qty, daily_usage, reorder_level, unit FROM items"):
                try:
                    cover = stock_cover_days(row.get("name"), db_path=db)
                except Exception:
                    cover = None
                items.append({**row, "cover_days": cover})
        items.sort(key=lambda item: (-1 if item.get("cover_days") is None else float(item.get("cover_days"))))
        low_stock = [
            item for item in items
            if item.get("cover_days") is None
            or float(item.get("cover_days") or 0) <= 3
            or float(item.get("reorder_level") or 0) >= float(item.get("stock_qty") or 0)
        ]
        facts["inventory"] = {"total_items": len(items), "items": items[:10], "low_stock": low_stock[:5]}

        payables_rows = _dict_rows(conn, "SELECT i.outstanding,i.issue_date,p.category FROM invoices i JOIN parties p ON p.party_id=i.party_id WHERE i.kind='payable'") if {"invoices", "parties"}.issubset(tables) else []
        invoice_rows = _dict_rows(conn, "SELECT invoice_id,gstin,invoice_no,hsn,tax_amount FROM invoices") if "invoices" in tables else []

        raw_actions = _dict_rows(conn, "SELECT id,action_type,title,rupee_impact,priority_score,reason,rule_cited FROM actions WHERE status='pending' ORDER BY priority_score DESC") if "actions" in tables else []
        pending_actions: list[dict[str, Any]] = []
        seen_actions: set[tuple[Any, ...]] = set()
        for action in raw_actions:
            key = (action.get("title"), action.get("rupee_impact"), action.get("rule_cited"))
            if key in seen_actions:
                continue
            seen_actions.add(key)
            pending_actions.append(action)
        pending_count = 0
        if "actions" in tables:
            try:
                pending_count = int(conn.execute("SELECT COUNT(*) FROM actions WHERE status='pending'").fetchone()[0])
            except sqlite3.Error:
                pending_count = 0
        facts["actions"] = {"pending_count": pending_count, "top": pending_actions[:5]}

        latest_run = None
        if "runs" in tables:
            try:
                row = conn.execute("SELECT id FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()
                latest_run = row[0] if row else None
            except sqlite3.Error:
                latest_run = None
        latest_llm = None
        if "llm_calls" in tables:
            try:
                row = conn.execute("SELECT id FROM llm_calls ORDER BY rowid DESC LIMIT 1").fetchone()
                latest_llm = row[0] if row else None
            except sqlite3.Error:
                latest_llm = None
        facts["app"] = {"latest_run_id": latest_run, "latest_llm_call_id": latest_llm}

    try:
        rules = evaluate_rules({
            "as_of": facts["as_of"],
            "payables": payables_rows,
            "invoices": invoice_rows,
            "consignments": [],
            "licences": [],
        })
        safe_rules = [{k: v for k, v in rule.items() if k != "party"} for rule in rules]
        facts["compliance"] = {"rules": safe_rules, "triggered": [rule for rule in safe_rules if rule.get("triggered")]}
    except Exception:
        facts["compliance"] = {"rules": [], "triggered": []}

    return facts


def _cash_lines(facts: dict[str, Any], language: str) -> list[str]:
    cash = facts.get("cash_position") or {}
    if language == "hi":
        return [
            f"हाथ में नकद: {_inr(cash.get('cash_balance', cash.get('cash_on_hand', 0)))}।",
            f"खुले लेना-देन (receivables): {_inr(cash.get('receivables_outstanding', cash.get('open_receivables', 0)))}।",
            f"खुले देना-देन (payables): {_inr(cash.get('payables_outstanding', cash.get('open_payables', 0)))}।",
            f"नेट पोज़िशन: {_inr(cash.get('net_position', 0))}।",
            "ये संख्याएँ SQL facts से हैं; LLM ने इनकी गणना नहीं की।",
        ]
    return [
        f"Cash on hand: {_inr(cash.get('cash_balance', cash.get('cash_on_hand', 0)))}.",
        f"Open receivables: {_inr(cash.get('receivables_outstanding', cash.get('open_receivables', 0)))}.",
        f"Open payables: {_inr(cash.get('payables_outstanding', cash.get('open_payables', 0)))}.",
        f"Net position: {_inr(cash.get('net_position', 0))}.",
        "These numbers come from SQL facts; the LLM did not calculate them.",
    ]


def _receivables_lines(facts: dict[str, Any], language: str) -> list[str]:
    data = facts.get("receivables_ageing") or {}
    buckets = data.get("buckets") or {}
    top = data.get("top_overdue") or []
    if language == "hi":
        lines = [
            f"कुल बकाया receivables: {_inr(data.get('total', 0))}।",
            "bucket-wise: " + ", ".join(f"{key}: {_inr(value)}" for key, value in buckets.items()) + "।",
        ]
        if top:
            lines.append("सबसे पुराने overdue invoice:")
            for inv in top[:3]:
                lines.append(f"- {inv.get('invoice_id')}: {_inr(inv.get('outstanding', 0))}, {int(inv.get('days_outstanding', 0) or 0)} दिन पुराना।")
        else:
            lines.append("45 दिन से ऊपर कोई overdue invoice नहीं मिला।")
        lines.append("आँकड़े receivables_ageing SQL tool से हैं।")
        return lines
    lines = [
        f"Total open receivables: {_inr(data.get('total', 0))}.",
        "Ageing buckets: " + ", ".join(f"{key}: {_inr(value)}" for key, value in buckets.items()) + ".",
    ]
    if top:
        lines.append("Oldest overdue invoices:")
        for inv in top[:3]:
            lines.append(f"- {inv.get('invoice_id')}: {_inr(inv.get('outstanding', 0))}, {int(inv.get('days_outstanding', 0) or 0)} days old.")
    else:
        lines.append("No invoice is overdue by more than 45 days.")
    lines.append("Figures come from the receivables_ageing SQL tool.")
    return lines


def _payables_lines(facts: dict[str, Any], language: str) -> list[str]:
    data = facts.get("payables") or {}
    due = data.get("due") or []
    if language == "hi":
        lines = [
            f"7 दिन के भीतर देय सूक्ष्म/लघु सप्लायर भुगतान: {int(data.get('count', 0) or 0)}।",
            f"invoices में खुले payable total: {_inr(data.get('total', 0))}।",
        ]
        for item in due[:3]:
            days = int(item.get("days_to_legal_limit", 0) or 0)
            state = "पहले ही कानूनी सीमा पार" if days < 0 else f"कानूनी सीमा में {days} दिन बचे"
            lines.append(f"- {item.get('invoice_id')}: {_inr(item.get('outstanding', 0))}, {state}।")
        lines.append("Rule: MSMED 45-day payment limit / Section 43B(h). Source: payables_due + compliance_rules.json.")
        return lines
    lines = [
        f"Micro/small supplier payables due within 7 days: {int(data.get('count', 0) or 0)}.",
        f"Open payable exposure in those invoices: {_inr(data.get('total', 0))}.",
    ]
    for item in due[:3]:
        days = int(item.get("days_to_legal_limit", 0) or 0)
        state = "already past the legal limit" if days < 0 else f"{days} days to legal limit"
        lines.append(f"- {item.get('invoice_id')}: {_inr(item.get('outstanding', 0))}, {state}.")
    lines.append("Rule: MSMED 45-day payment limit / Section 43B(h). Source: payables_due + compliance_rules.json.")
    return lines


def _inventory_lines(facts: dict[str, Any], language: str) -> list[str]:
    data = facts.get("inventory") or {}
    low = data.get("low_stock") or []
    if language == "hi":
        lines = [f"कुल आइटम: {int(data.get('total_items', 0) or 0)}।"]
        if low:
            lines.append("कम स्टॉक / रिआर्डर ज़रूरत:")
            for item in low[:4]:
                cover = item.get("cover_days")
                cover_text = "अज्ञात" if cover is None else f"{cover} दिन"
                lines.append(f"- {item.get('name')}: {_inr(item.get('base_rate', 0))} प्रति यूनिट, कवर {cover_text}, स्टॉक {item.get('stock_qty', 0)} {item.get('unit') or ''}।")
        else:
            lines.append("3 दिन के कवर नियम में कोई कम-स्टॉक आइटम नहीं मिला।")
        lines.append("आँकड़े items table और stock_cover_days tool से हैं।")
        return lines
    lines = [f"Items tracked: {int(data.get('total_items', 0) or 0)}."]
    if low:
        lines.append("Low stock / reorder candidates:")
        for item in low[:4]:
            cover = item.get("cover_days")
            cover_text = "unknown" if cover is None else f"{cover} days"
            lines.append(f"- {item.get('name')}: cover {cover_text}, stock {item.get('stock_qty', 0)} {item.get('unit') or ''}, reorder level {item.get('reorder_level', 0)}.")
    else:
        lines.append("No low-stock item matched the 3-day cover rule.")
    lines.append("Figures come from the items table and stock_cover_days tool.")
    return lines


def _compliance_lines(facts: dict[str, Any], language: str) -> list[str]:
    data = facts.get("compliance") or {}
    triggered = data.get("triggered") or []
    if language == "hi":
        lines = [f"ट्रिगर हुए नियम: {len(triggered)}।"]
        for rule in triggered[:5]:
            lines.append(f"- {rule.get('rule_id')}: {_inr(rule.get('rupee_exposure', 0))} exposure; source: {rule.get('source')}; deadline: {rule.get('deadline') or 'available on review'}।")
        if not triggered:
            lines.append("कोई नियम ट्रिगर नहीं हुआ।")
        lines.append("सभी नियम/सीमाएँ compliance_rules.json से आती हैं; LLM ने निर्णय नहीं लिया।")
        return lines
    lines = [f"Triggered compliance rules: {len(triggered)}."]
    for rule in triggered[:5]:
        lines.append(f"- {rule.get('rule_id')}: {_inr(rule.get('rupee_exposure', 0))} exposure; source: {rule.get('source')}; deadline: {rule.get('deadline') or 'available on review'}.")
    if not triggered:
        lines.append("No compliance rule is currently triggered.")
    lines.append("All thresholds and citations come from compliance_rules.json; the LLM did not decide compliance.")
    return lines


def _actions_lines(facts: dict[str, Any], language: str) -> list[str]:
    data = facts.get("actions") or {}
    top = data.get("top") or []
    if language == "hi":
        lines = [f"लंबित कार्रवाइयाँ: {int(data.get('pending_count', 0) or 0)}।"]
        for action in top[:4]:
            rule = f", नियम: {action.get('rule_cited')}" if action.get("rule_cited") else ""
            lines.append(f"- {action.get('title')}: {_inr(action.get('rupee_impact', 0))} असर{rule}।")
        lines.append("Approval Inbox में जाकर Approve/Edit/Reject करें; बिना मानव अनुमोदन कुछ भी नहीं चलेगा।")
        return lines
    lines = [f"Pending actions: {int(data.get('pending_count', 0) or 0)}."]
    for action in top[:4]:
        rule = f", rule: {action.get('rule_cited')}" if action.get("rule_cited") else ""
        lines.append(f"- {action.get('title')}: {_inr(action.get('rupee_impact', 0))} impact{rule}.")
    lines.append("Use Approval Inbox to Approve/Edit/Reject; nothing executes without human approval.")
    return lines


def _help_lines(facts: dict[str, Any], language: str) -> list[str]:
    app = facts.get("app") or {}
    if language == "hi":
        return [
            "ऐप इस तरह इस्तेमाल करें: Ingest से invoice/PDF/Excel/voice डालें; Intake Review में low-confidence डेटा सुधारें; Command Center में cash/stock/compliance देखें; Approval Inbox में Approve/Edit/Reject करें; Live Trace में run id डालकर agent steps देखें; LLM Audit में llm call id से masked prompt देखें; Learning Loop में outcome दर्ज करें.",
            f"नवीनतम run id: {app.get('latest_run_id') or 'अभी कोई run नहीं'}।",
            f"नवीनतम llm call id: {app.get('latest_llm_call_id') or 'अभी कोई LLM call नहीं'}।",
            "साइडबार के EN/HI बटन से भाषा बदली जाती है; मैं उसी भाषा में उत्तर देता हूँ।",
        ]
    return [
        "Use Ingest for invoices/PDF/Excel/voice; Intake Review to fix low-confidence data; Command Center for cash/stock/compliance; Approval Inbox for Approve/Edit/Reject; Live Trace with a run id for agent steps; LLM Audit with an llm call id for masked prompts; Learning Loop for outcomes.",
        f"Latest run id: {app.get('latest_run_id') or 'no run yet'}.",
        f"Latest LLM call id: {app.get('latest_llm_call_id') or 'no LLM call yet'}.",
        "Use the EN/HI toggle in the sidebar to change language; I answer in that language.",
    ]


def _language_lines(language: str) -> list[str]:
    if language == "hi":
        return [
            f"मैं अभी {language.upper()} में उत्तर दे रहा हूँ।",
            "साइडबार में EN/HI बटन दबाएँ या मुझसे 'answer in English' या 'हिंदी में उत्तर दो' कहें।",
        ]
    return [
        f"I am answering in {language.upper()} right now.",
        "Use the EN/HI toggle in the sidebar, or ask me 'answer in Hindi' / 'answer in English'.",
    ]


def _summary_lines(facts: dict[str, Any], language: str) -> list[str]:
    cash = facts.get("cash_position") or {}
    rec = facts.get("receivables_ageing") or {}
    pay = facts.get("payables") or {}
    inv = facts.get("inventory") or {}
    comp = facts.get("compliance") or {}
    actions = facts.get("actions") or {}
    if language == "hi":
        return [
            f"आज ({facts.get('as_of')}) का सारांश:",
            f"- नकद: {_inr(cash.get('cash_balance', cash.get('cash_on_hand', 0)))}; receivables: {_inr(rec.get('total', 0))}; payables: {_inr(cash.get('payables_outstanding', cash.get('open_payables', 0)))}।",
            f"- {int(pay.get('count', 0) or 0)} सप्लायर भुगतान 7 दिन में देय; {int(actions.get('pending_count', 0) or 0)} कार्रवाइयाँ लंबित।",
            f"- {len(comp.get('triggered', []))} compliance नियम ट्रिगर; {len(inv.get('low_stock', []))} आइटम कम स्टॉक में।",
            "विस्तार के लिए cash, receivables, payables, stock, compliance या actions पूछें।",
        ]
    return [
        f"Summary for {facts.get('as_of')}:",
        f"- Cash: {_inr(cash.get('cash_balance', cash.get('cash_on_hand', 0)))}; receivables: {_inr(rec.get('total', 0))}; payables: {_inr(cash.get('payables_outstanding', cash.get('open_payables', 0)))}.",
        f"- {int(pay.get('count', 0) or 0)} supplier payments due in 7 days; {int(actions.get('pending_count', 0) or 0)} pending actions.",
        f"- {len(comp.get('triggered', []))} compliance rules triggered; {len(inv.get('low_stock', []))} low-stock items.",
        "Ask about cash, receivables, payables, stock, compliance, or actions for details.",
    ]


def _scope_lines(language: str) -> list[str]:
    if language == "hi":
        return [
            "मैं VyaparOS support assistant हूँ। मैं इसी लोकल MSME डेटा और ऐप के इस्तेमाल से जुड़े प्रश्नों का उत्तर देता हूँ।",
            "पूछें: नकद कितना है? कौन-कौन से invoice overdue हैं? स्टॉक कम है? कौन-कौन से नियम ट्रिगर हुए? कितने actions लंबित हैं? run id या llm call id क्या है?",
            "बाहरी/अनियंत्रित जानकारी के लिए मैं जानबूझकर उत्तर नहीं देता।",
        ]
    return [
        "I am the VyaparOS support assistant. I answer only from this local MSME data and app usage.",
        "Ask: How much cash do we have? Which invoices are overdue? Is stock low? Which rules triggered? How many actions are pending? What is the run id or LLM call id?",
        "I deliberately do not answer unrelated or unverified external questions.",
    ]


def _selected_facts(intent: str, facts: dict[str, Any]) -> dict[str, Any]:
    if intent == "cash":
        return {"cash_position": facts.get("cash_position", {})}
    if intent == "receivables":
        return {"receivables_ageing": facts.get("receivables_ageing", {})}
    if intent == "payables":
        return {"payables": facts.get("payables", {})}
    if intent == "inventory":
        return {"inventory": facts.get("inventory", {})}
    if intent == "compliance":
        return {"compliance": facts.get("compliance", {})}
    if intent == "actions":
        return {"actions": facts.get("actions", {})}
    if intent in {"help", "language"}:
        return {"app": facts.get("app", {})}
    if intent == "summary":
        return {
            "cash_position": facts.get("cash_position", {}),
            "receivables_ageing": {k: facts.get("receivables_ageing", {}).get(k) for k in ("total", "buckets")},
            "payables": {k: facts.get("payables", {}).get(k) for k in ("count", "total")},
            "inventory": {"low_stock": facts.get("inventory", {}).get("low_stock", [])},
            "compliance": {"triggered": facts.get("compliance", {}).get("triggered", [])},
            "actions": {"pending_count": facts.get("actions", {}).get("pending_count", 0)},
        }
    return {}


def _sources(intent: str) -> list[str]:
    if intent == "cash":
        return ["sql_facts.cash_position"]
    if intent == "receivables":
        return ["sql_facts.receivables_ageing"]
    if intent == "payables":
        return ["sql_facts.payables_due", "data/compliance_rules.json"]
    if intent == "inventory":
        return ["items", "sql_facts.stock_cover_days"]
    if intent == "compliance":
        return ["rules_engine.evaluate_rules", "data/compliance_rules.json"]
    if intent == "actions":
        return ["actions", "agents.orchestrator.planner"]
    if intent in {"help", "language"}:
        return ["runs", "llm_calls"]
    if intent == "summary":
        return ["sql_facts", "rules_engine", "actions", "items"]
    return []


def answer(message: str, db_path: str | Path, lang: str | None = None) -> dict[str, Any]:
    text = (message or "").strip()
    language = resolve_language(text, lang)
    intent = detect_intent(text)
    facts = build_facts(db_path)

    if intent == "cash":
        lines = _cash_lines(facts, language)
    elif intent == "receivables":
        lines = _receivables_lines(facts, language)
    elif intent == "payables":
        lines = _payables_lines(facts, language)
    elif intent == "inventory":
        lines = _inventory_lines(facts, language)
    elif intent == "compliance":
        lines = _compliance_lines(facts, language)
    elif intent == "actions":
        lines = _actions_lines(facts, language)
    elif intent == "help":
        lines = _help_lines(facts, language)
    elif intent == "language":
        lines = _language_lines(language)
    elif intent == "summary":
        lines = _summary_lines(facts, language)
    else:
        lines = _scope_lines(language)

    sources = _sources(intent)
    if sources:
        lines.append("Sources: " + ", ".join(sources) + ".")
    return {
        "reply": "\n".join(lines),
        "language": language,
        "intent": intent,
        "facts": _selected_facts(intent, facts),
        "sources": sources,
    }
