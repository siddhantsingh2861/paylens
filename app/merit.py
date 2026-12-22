import json
from collections import defaultdict
from datetime import date, datetime, timezone

import numpy as np

GRADE_ORDER = ["G1", "G2", "G3", "G4", "G5", "G6"]
POOL_STATES = ("not_started", "draft", "submitted", "approved", "returned")
EDITABLE = ("not_started", "draft", "returned")
LIMITS = {"merit_pct": 30.0, "promotion_pct": 40.0, "correction_pct": 50.0}

DEFAULT_MATRIX = {
    "bands": [0.85, 0.95, 1.05, 1.15],
    "labels": ["Below 0.85", "0.85 to 0.95", "0.95 to 1.05", "1.05 to 1.15", "Above 1.15"],
    "rows": {"5": [1.8, 1.6, 1.4, 1.2, 1.0], "4": [1.4, 1.25, 1.1, 0.95, 0.8], "3": [1.0, 0.9, 0.8, 0.7, 0.5],
             "2": [0.5, 0.4, 0.3, 0.2, 0.0], "1": [0.0, 0.0, 0.0, 0.0, 0.0]},
}
DEFAULT_BUDGETS = {"India": 9.5, "United States": 3.5, "United Kingdom": 3.5, "Germany": 3.2, "France": 3.0,
                   "Netherlands": 3.2, "Spain": 3.0, "Ireland": 3.5, "Poland": 5.5, "UAE": 4.0, "Saudi Arabia": 4.0}
DEFAULT_BUDGET = 3.5


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def load_cycle(con, cycle_id):
    row = con.execute("SELECT * FROM cycles WHERE id=?", (cycle_id,)).fetchone()
    if not row:
        return None
    cycle = dict(row)
    cycle["matrix"] = json.loads(cycle["matrix"])
    cycle["country_budgets"] = json.loads(cycle["country_budgets"])
    return cycle


def band(matrix, compa):
    if compa is None:
        return 2
    return sum(compa >= edge for edge in matrix["bands"])


def guideline(matrix, budget_pct, rating, compa):
    row = matrix["rows"].get(str(int(rating or 3)), matrix["rows"]["3"])
    return round(row[band(matrix, compa)] * budget_pct, 1)


def eligible(person, cycle):
    return person["hire_date"] <= cycle["eligibility_cutoff"]


def total_pct(p):
    return (p.get("merit_pct") or 0) + (p.get("correction_pct") or 0) + ((p.get("promotion_pct") or 0) if p.get("promotion") else 0)


def allocate(con, cycle, people, heads, by):
    payroll = defaultdict(float)
    currency = {}
    for p in people:
        if eligible(p, cycle):
            payroll[(p["country"], p["function"])] += p["fixed"]
            currency[(p["country"], p["function"])] = p["currency"]
    existing = {(r["country"], r["function"]): dict(r) for r in
                con.execute("SELECT * FROM pools WHERE cycle_id=?", (cycle["id"],))}
    for key, amount in payroll.items():
        country, function = key
        old = existing.get(key)
        pct = old["budget_pct"] if old else cycle["country_budgets"].get(country, DEFAULT_BUDGET)
        owner = old["owner"] if old and old["owner"] else heads.get(function, "")
        state = old["status"] if old else "not_started"
        con.execute('INSERT OR REPLACE INTO pools VALUES (?,?,?,?,?,?,?,?,?)',
                    (cycle["id"], country, function, currency[key], pct, round(amount * pct / 100), owner, state,
                     old["note"] if old else ""))
    return len(payroll)


def eligible_payroll(people, cutoff):
    out = {}
    for p in people:
        if p["hire_date"] <= cutoff:
            row = out.setdefault(p["country"], {"country": p["country"], "currency": p["currency"], "headcount": 0, "payroll": 0.0})
            row["headcount"] += 1
            row["payroll"] += p["fixed"]
    return out


def validate_budgets(budgets):
    if not isinstance(budgets, dict) or not all(isinstance(v, (int, float)) and 0 <= v <= 30 for v in budgets.values()):
        raise ValueError("Budgets must be between 0% and 30% of payroll")
    return {k: round(float(v), 2) for k, v in budgets.items()}


def pool_members(pool, people, cycle):
    return [p for p in people if p["country"] == pool["country"] and p["function"] == pool["function"] and eligible(p, cycle)]


def summarise(pool, members, proposals):
    spent = sum(m["fixed"] * total_pct(proposals.get(m["emp_id"], {})) / 100 for m in members)
    filled = sum(1 for m in members if m["emp_id"] in proposals)
    payroll = sum(m["fixed"] for m in members)
    return {**pool, "headcount": len(members), "filled": filled, "payroll": round(payroll),
            "spent": round(spent), "remaining": round(pool["amount"] - spent),
            "used_pct": round(100 * spent / pool["amount"], 1) if pool["amount"] else 0,
            "avg_increase": round(100 * spent / payroll, 2) if payroll else 0}


def worksheet_rows(pool, members, proposals, cycle):
    rows = []
    for m in sorted(members, key=lambda m: (GRADE_ORDER.index(m["grade"]) if m["grade"] in GRADE_ORDER else 9, m["name"])):
        prop = proposals.get(m["emp_id"], {})
        guide = guideline(cycle["matrix"], pool["budget_pct"], m["rating"], m["compa_ratio"])
        rows.append({
            "emp_id": m["emp_id"], "name": m["name"], "designation": m["designation"], "grade": m["grade"],
            "bu": m["bu"], "location": m["location"],
            "gender": m["gender"], "rating": m["rating"], "fixed": m["fixed"], "compa": m["compa_ratio"],
            "range": m["range"], "tenure": m["tenure"], "guideline": guide,
            "merit_pct": prop.get("merit_pct", 0) or 0, "promotion": bool(prop.get("promotion")),
            "promotion_pct": prop.get("promotion_pct", 0) or 0, "correction_pct": prop.get("correction_pct", 0) or 0,
            "comment": prop.get("comment", "") or "", "saved": m["emp_id"] in proposals,
            "can_promote": m["grade"] in GRADE_ORDER[:-1],
        })
    return rows


def checks(cycle, pools, people, proposals):
    by_id = {p["emp_id"]: p for p in people}
    out = []
    for pool in pools:
        if pool["spent"] > pool["amount"] * 1.0001:
            out.append({"severity": "high", "check": "Over budget",
                        "detail": f"{pool['function']} in {pool['country']} is {pool['used_pct']}% of its pool."})
    zero_high, low_high, below_min = [], [], []
    women, men = defaultdict(list), defaultdict(list)
    for emp_id, prop in proposals.items():
        e = by_id.get(emp_id)
        if not e:
            continue
        pct = total_pct(prop)
        guide = guideline(cycle["matrix"], cycle["country_budgets"].get(e["country"], DEFAULT_BUDGET), e["rating"], e["compa_ratio"])
        if (e["rating"] or 0) >= 4 and pct == 0:
            zero_high.append(e)
        if (e["rating"] or 0) <= 2 and pct > guide + 1:
            low_high.append(e)
        if e["range"] and e["fixed"] * (1 + pct / 100) < e["range"]["min"]:
            below_min.append(e)
        if e["gender"] == "Female":
            women[e["rating"]].append(prop.get("merit_pct") or 0)
        elif e["gender"] == "Male":
            men[e["rating"]].append(prop.get("merit_pct") or 0)
    names = lambda es: ", ".join(f"{e['name']} ({e['emp_id']})" for e in es[:4]) + (f" and {len(es) - 4} more" if len(es) > 4 else "")
    if zero_high:
        out.append({"severity": "high", "check": "Strong performers with no increase", "detail": names(zero_high), "ids": [e["emp_id"] for e in zero_high]})
    if low_high:
        out.append({"severity": "medium", "check": "Low performers above guideline", "detail": names(low_high), "ids": [e["emp_id"] for e in low_high]})
    if below_min:
        out.append({"severity": "medium", "check": "Still below range minimum after increase", "detail": names(below_min), "ids": [e["emp_id"] for e in below_min]})
    for rating in sorted(set(women) & set(men)):
        if len(women[rating]) >= 5 and len(men[rating]) >= 5:
            gap = np.mean(men[rating]) - np.mean(women[rating])
            if gap >= 0.5:
                out.append({"severity": "high", "check": f"Women rated {int(rating)} get smaller merit increases",
                            "detail": f"Average merit {np.mean(women[rating]):.1f}% for women and {np.mean(men[rating]):.1f}% for men."})
    return out


def apply(con, cycle, pools, people, proposals, username):
    approved = {(p["country"], p["function"]) for p in pools if p["status"] == "approved"}
    by_id = {p["emp_id"]: p for p in people}
    applied = 0
    for emp_id, prop in proposals.items():
        e = by_id.get(emp_id)
        if not e or (e["country"], e["function"]) not in approved:
            continue
        before = e["fixed"]
        steps = [("Annual revision", prop.get("merit_pct") or 0, None)]
        if prop.get("promotion") and e["grade"] in GRADE_ORDER[:-1]:
            steps.append(("Promotion", prop.get("promotion_pct") or 0, GRADE_ORDER[GRADE_ORDER.index(e["grade"]) + 1]))
        if prop.get("correction_pct"):
            steps.append(("Correction", prop["correction_pct"], None))
        grade, running = e["grade"], before
        for event, pct, new_grade in steps:
            after = running * (1 + pct / 100)
            con.execute("INSERT INTO comp_history VALUES (?,?,?,?,?,?,?,?,?)",
                        (emp_id, cycle["effective_date"], event, grade, new_grade or grade, round(running), round(after),
                         round(pct, 2), f"{cycle['name']}. {prop.get('comment') or ''}".strip()))
            grade, running = new_grade or grade, after
        factor = running / before if before else 1
        con.execute('UPDATE employees SET base=?, da=?, allowances=?, grade=? WHERE emp_id=?',
                    (round(e["base"] * factor), round((e["da"] or 0) * factor), round((e["allowances"] or 0) * factor), grade, emp_id))
        applied += 1
    con.execute("UPDATE cycles SET status='applied' WHERE id=?", (cycle["id"],))
    return applied
