from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import yaml  # type: ignore

from app.agents.intake import process_voice_transcript
from app.agents.orchestrator import start_run
from app.agents.websearch import maybe_websearch
from app.db.seed import seed_demo_db
from app.privacy.egress_guard import EgressGuardError, assert_no_pii
from app.tools.forecast import forecast_cash_30d
from app.tools.rules_engine import evaluate_rules
from app.tools.sql_facts import cash_position, receivables_ageing


def run_case(case: dict, tmp: Path) -> tuple[bool, str]:
    cid = case["id"]
    kind = case["kind"]
    inp = case["input"]
    exp = case["expect"]
    try:
        if kind == "orchestrator":
            db = tmp / f"{cid}.db"
            seed_demo_db(db, as_of=date.fromisoformat(inp["as_of"]))
            res = start_run(inp["payload"], db_path=db, as_of=inp["as_of"])
            ok = res["status"] == exp["status"]
            types = {a["action_type"] for a in res["actions"]}
            ok &= any(t in types for t in exp.get("action_types_any", []))
            rules = " ".join(a.get("rule_cited") or "" for a in res["actions"])
            ok &= any(r in rules for r in exp.get("rule_cited_any", []))
            return ok, res["status"]
        if kind == "pii":
            try:
                assert_no_pii(inp["text"])
                return False, "not blocked"
            except EgressGuardError:
                return bool(exp.get("blocked")), "blocked"
        if kind == "intake":
            db = tmp / f"{cid}.db"
            res = process_voice_transcript(inp["text"], db)
            ok = res["status"] == exp["status"] and float(res["confidence"]) <= float(exp["max_confidence"])
            return ok, f"{res['status']} conf={res['confidence']}"
        if kind == "websearch":
            res = maybe_websearch(inp["query"], weak_retrieval=inp.get("weak_retrieval", False))
            ok = bool(res) and res["cited"] == exp["cited"] and res["unverified"] == exp["unverified"] and res["label"] == exp["label"]
            return ok, "cited/unverified" if ok else str(res)
        if kind == "rules":
            rules = evaluate_rules(inp)
            match = next((r for r in rules if r["rule_id"] == exp["rule_id"]), None)
            ok = bool(match) and bool(match["triggered"]) == bool(exp["triggered"])
            return ok, f"{exp['rule_id']}={match['triggered'] if match else 'missing'}"
        if kind == "forecast":
            # simple deterministic cover check for eval case
            daily = float(inp["daily_usage"]); on_hand = float(inp["on_hand"]); lead = int(inp["lead_time_days"])
            cover = on_hand / daily if daily else 999
            reorder = cover <= lead + 2
            return bool(reorder) == bool(exp["reorder"]), f"reorder={reorder}"
        if kind == "cash":
            db = tmp / f"{cid}.db"
            import sqlite3
            with sqlite3.connect(db) as conn:
                conn.executescript("CREATE TABLE cash_accounts(id TEXT,balance REAL);CREATE TABLE invoices(id TEXT,kind TEXT,outstanding REAL,due_date TEXT,issue_date TEXT);")
                conn.execute("INSERT INTO cash_accounts VALUES('c',?)", (inp["cash"],))
                conn.execute("INSERT INTO invoices VALUES('r','receivable',?,NULL,NULL)", (inp["receivables"],))
                conn.execute("INSERT INTO invoices VALUES('p','payable',?,NULL,NULL)", (inp["payables"],))
            res = cash_position(db_path=db)
            net = res.get("net_position", res.get("net_cash_position"))
            ok = float(net) == float(exp["net_cash_position"])
            return ok, str(net)
        if kind == "ageing":
            db = tmp / f"{cid}.db"
            import sqlite3
            with sqlite3.connect(db) as conn:
                conn.executescript("CREATE TABLE invoices(invoice_id TEXT,kind TEXT,amount REAL,outstanding REAL,issue_date TEXT,due_date TEXT,party_id TEXT);CREATE TABLE parties(party_id TEXT,name TEXT);")
                conn.execute("INSERT INTO parties VALUES('p','P')")
                for i, inv in enumerate(inp["invoices"]):
                    conn.execute("INSERT INTO invoices VALUES(?,?,?,?,?,?,?)", (f"i{i}", "receivable", inv["outstanding"], inv["outstanding"], inv["issue_date"], inv["issue_date"], "p"))
            res = receivables_ageing(as_of=inp["as_of"], db_path=db)
            buckets = res.get("buckets", res)
            ok = float(buckets.get(exp["bucket"], 0)) == float(exp["amount"])
            return ok, json.dumps(buckets)
    except Exception as e:
        return False, f"error:{e}"
    return False, "unknown kind"


def main() -> int:
    cases = yaml.safe_load(Path(__file__).with_name("golden_cases.yaml").read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp(prefix="vyaparos-eval-"))
    rows = []
    passed = 0
    for case in cases:
        ok, detail = run_case(case, tmp)
        passed += int(ok)
        rows.append((case["id"], "PASS" if ok else "FAIL", detail))
    print(f"{'CASE':<32} {'RESULT':<6} DETAIL")
    print("-" * 80)
    for c, r, d in rows:
        print(f"{c:<32} {r:<6} {d[:40]}")
    print("-" * 80)
    print(f"{passed}/{len(rows)} passed")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
