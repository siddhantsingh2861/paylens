import math
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np

from . import compliance as C

GRADE_ORDER = ["G1", "G2", "G3", "G4", "G5", "G6"]
POOL_STATES = ("not_started", "draft", "submitted", "approved", "returned")
EDITABLE = ("not_started", "draft", "returned")
LIMITS = {"merit_pct": 30.0, "promotion_pct": 40.0, "correction_pct": 50.0, "award_pct": 200.0}
KINDS = {"salary_review": "Salary review", "bonus": "Bonus", "lti": "Long-term incentive"}
AWARD_KINDS = ("bonus", "lti")
STAGES = ("propose_by", "approve_by")

DEFAULT_MATRIX = {
    "bands": [0.85, 0.95, 1.05, 1.15],
    "labels": ["Below 0.85", "0.85 to 0.95", "0.95 to 1.05", "1.05 to 1.15", "Above 1.15"],
    "rows": {"5": [1.8, 1.6, 1.4, 1.2, 1.0], "4": [1.4, 1.25, 1.1, 0.95, 0.8], "3": [1.0, 0.9, 0.8, 0.7, 0.5],
             "2": [0.5, 0.4, 0.3, 0.2, 0.0], "1": [0.0, 0.0, 0.0, 0.0, 0.0]},
}
DEFAULT_BUDGETS = {"India": 9.5, "United States": 3.5, "United Kingdom": 3.5, "Germany": 3.2, "France": 3.0,
                   "Netherlands": 3.2, "Spain": 3.0, "Ireland": 3.5, "Poland": 5.5, "UAE": 4.0, "Saudi Arabia": 4.0}
DEFAULT_BUDGET = 3.5
RATING_FACTORS = {"5": 1.5, "4": 1.2, "3": 1.0, "2": 0.5, "1": 0.0}
DEFAULT_SETTINGS = {
    "salary_review": {},
    "bonus": {"company_factor": 1.0, "rating_factors": RATING_FACTORS, "period_start": "", "period_end": ""},
    "lti": {"grades": {"G4": 10, "G5": 20, "G6": 35}, "rating_factors": RATING_FACTORS, "vesting_years": 3,
            "instrument": "Restricted stock units"},
}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def load_cycle(con, cycle_id):
    row = con.execute("SELECT * FROM cycles WHERE id=?", (cycle_id,)).fetchone()
    if not row:
        return None
    cycle = dict(row)
    cycle["kind"] = cycle.get("kind") or "salary_review"
    cycle["matrix"] = json.loads(cycle["matrix"] or "{}") or DEFAULT_MATRIX
    cycle["country_budgets"] = json.loads(cycle["country_budgets"] or "{}")
    cycle["stages"] = json.loads(cycle.get("stages") or "{}")
    cycle["settings"] = {**DEFAULT_SETTINGS[cycle["kind"]], **json.loads(cycle.get("settings") or "{}")}
    return cycle


def max_pct(cycle):
    return 30.0 if cycle["kind"] == "salary_review" else 200.0


def default_pct(cycle, country):
    if cycle["kind"] == "bonus":
        return round(100 * float(cycle["settings"]["company_factor"]), 2)
    if cycle["kind"] == "lti":
        return 100.0
    return DEFAULT_BUDGETS.get(country, DEFAULT_BUDGET)


def stage(cycle, today=None):
    today = today or date.today().isoformat()
    if cycle["status"] == "applied":
        return "Done"
    if cycle["status"] == "draft":
        return "Plan"
    if cycle["status"] == "closed":
        return "Apply"
    due = cycle["stages"].get("propose_by")
    return "Review and approve" if due and today > due else "Propose"


def band(matrix, compa):
    if compa is None:
        return 2
    return sum(compa >= edge for edge in matrix["bands"])


def guideline(matrix, budget_pct, rating, compa):
    row = matrix["rows"].get(str(int(rating or 3)), matrix["rows"]["3"])
    return round(row[band(matrix, compa)] * budget_pct, 1)


def rating_factor(cycle, rating):
    factors = cycle["settings"].get("rating_factors", RATING_FACTORS)
    return float(factors.get(str(int(rating or 3)), 1.0))


def award_guideline(cycle, pool_pct, rating, scale=1.0):
    return math.floor(pool_pct * rating_factor(cycle, rating) * scale * 10 + 1e-6) / 10


def award_scales(cycle, people):
    sums = defaultdict(lambda: [0.0, 0.0])
    for e in people:
        if eligible(e, cycle):
            t = target(cycle, e)
            sums[(e["country"], e["function"])][0] += t
            sums[(e["country"], e["function"])][1] += t * rating_factor(cycle, e["rating"])
    return {k: (a / b if b else 1.0) for k, (a, b) in sums.items()}


def proration(cycle, person):
    start, end = cycle["settings"].get("period_start"), cycle["settings"].get("period_end")
    if not start or not end or person["hire_date"] <= start:
        return 1.0
    total = (date.fromisoformat(end) - date.fromisoformat(start)).days
    worked = (date.fromisoformat(end) - date.fromisoformat(person["hire_date"])).days
    return max(0.0, min(1.0, worked / total)) if total > 0 else 1.0


def target(cycle, person):
    if cycle["kind"] == "bonus":
        return round((person["variable"] or 0) * proration(cycle, person), 2)
    if cycle["kind"] == "lti":
        return round(person["fixed"] * float(cycle["settings"]["grades"].get(person["grade"], 0)) / 100, 2)
    return person["fixed"]


def eligible(person, cycle):
    if person["hire_date"] > cycle["eligibility_cutoff"]:
        return False
    if cycle.get("kind") == "bonus":
        return (person["variable"] or 0) > 0
    if cycle.get("kind") == "lti":
        return person["grade"] in cycle["settings"]["grades"]
    return True


def total_pct(p):
    return (p.get("merit_pct") or 0) + (p.get("correction_pct") or 0) + ((p.get("promotion_pct") or 0) if p.get("promotion") else 0)


def cost(cycle, person, prop):
    if cycle["kind"] in AWARD_KINDS:
        return target(cycle, person) * (prop.get("award_pct") or 0) / 100
    return person["fixed"] * total_pct(prop) / 100


def allocate(con, cycle, people, heads, by):
    base = defaultdict(float)
    currency = {}
    for p in people:
        if eligible(p, cycle):
            base[(p["country"], p["function"])] += target(cycle, p)
            currency[(p["country"], p["function"])] = p["currency"]
    existing = {(r["country"], r["function"]): dict(r) for r in
                con.execute("SELECT * FROM pools WHERE cycle_id=?", (cycle["id"],))}
    for key, amount in base.items():
        country, function = key
        old = existing.get(key)
        pct = old["budget_pct"] if old else cycle["country_budgets"].get(country, default_pct(cycle, country))
        owner = old["owner"] if old and old["owner"] else heads.get(function, "")
        state = old["status"] if old else "not_started"
        con.execute('INSERT OR REPLACE INTO pools (cycle_id, country, "function", currency, budget_pct, amount, owner, status, note) '
                    'VALUES (?,?,?,?,?,?,?,?,?)',
                    (cycle["id"], country, function, currency[key], pct, round(amount * pct / 100), owner, state,
                     old["note"] if old else ""))
    return len(base)


def eligible_payroll(people, cutoff, kind="salary_review", settings=None):
    cycle = {"kind": kind, "eligibility_cutoff": cutoff, "settings": {**DEFAULT_SETTINGS[kind], **(settings or {})}}
    out = {}
    for p in people:
        if eligible(p, cycle):
            row = out.setdefault(p["country"], {"country": p["country"], "currency": p["currency"], "headcount": 0, "payroll": 0.0})
            row["headcount"] += 1
            row["payroll"] += target(cycle, p)
    return out


def validate_budgets(budgets, limit=30):
    if not isinstance(budgets, dict) or not all(isinstance(v, (int, float)) and 0 <= v <= limit for v in budgets.values()):
        raise ValueError(f"Budgets must be between 0% and {limit:g}%")
    return {k: round(float(v), 2) for k, v in budgets.items()}


def pool_members(pool, people, cycle):
    return [p for p in people if p["country"] == pool["country"] and p["function"] == pool["function"] and eligible(p, cycle)]


def summarise(pool, members, proposals, cycle=None):
    cycle = cycle or {"kind": "salary_review", "settings": {}}
    spent = sum(cost(cycle, m, proposals.get(m["emp_id"], {})) for m in members)
    filled = sum(1 for m in members if m["emp_id"] in proposals)
    base = sum(target(cycle, m) for m in members)
    return {**pool, "headcount": len(members), "filled": filled, "payroll": round(base),
            "spent": round(spent), "remaining": round(pool["amount"] - spent),
            "used_pct": round(100 * spent / pool["amount"], 1) if pool["amount"] else 0,
            "avg_increase": round(100 * spent / base, 2) if base else 0}


def worksheet_rows(pool, members, proposals, cycle, rules=None):
    rows = []
    start, end = C.window(cycle["effective_date"]) if cycle["kind"] == "salary_review" else (None, None)
    for m in sorted(members, key=lambda m: (GRADE_ORDER.index(m["grade"]) if m["grade"] in GRADE_ORDER else 9, m["name"])):
        prop = proposals.get(m["emp_id"], {})
        row = {"emp_id": m["emp_id"], "name": m["name"], "designation": m["designation"], "grade": m["grade"],
               "bu": m["bu"], "location": m["location"], "gender": m["gender"], "rating": m["rating"], "fixed": m["fixed"],
               "compa": m["compa_ratio"], "range": m["range"], "tenure": m["tenure"],
               "comment": prop.get("comment", "") or "", "saved": m["emp_id"] in proposals}
        if cycle["kind"] in AWARD_KINDS:
            scale = award_scales(cycle, members).get((pool["country"], pool["function"]), 1.0)
            row.update(target=target(cycle, m), guideline=award_guideline(cycle, pool["budget_pct"], m["rating"], scale),
                       award_pct=prop.get("award_pct", 0) or 0, proration=round(proration(cycle, m), 3))
        else:
            fl = [f for f in C.floors(m, rules or [], start, end) if f["severity"] == "breach"] if rules else []
            row.update(guideline=guideline(cycle["matrix"], pool["budget_pct"], m["rating"], m["compa_ratio"]),
                       merit_pct=prop.get("merit_pct", 0) or 0, promotion=bool(prop.get("promotion")),
                       promotion_pct=prop.get("promotion_pct", 0) or 0, correction_pct=prop.get("correction_pct", 0) or 0,
                       can_promote=m["grade"] in GRADE_ORDER[:-1],
                       floors=[{"required": f["required"], "now": f["now"], "rule": f["rule"], "from": f["from"],
                                "amount": f["amount"], "unit": f["unit"]} for f in fl])
        rows.append(row)
    return rows


def statutory(cycle, pools, people, proposals, rules, eu):
    start, end = C.window(cycle["effective_date"])
    keys = {(p["country"], p["function"]) for p in pools}
    items, impact_rows = [], []
    warnings = defaultdict(lambda: {"people": []})
    by_pool = defaultdict(lambda: {"topup": 0.0, "people": 0})
    for e in people:
        key = (e["country"], e["function"])
        if key not in keys:
            continue
        prop = proposals.get(e["emp_id"], {}) if eligible(e, cycle) else {}
        pct = total_pct(prop)
        person_floors = C.floors(e, rules, start, end)
        amount, binding = C.topup(person_floors, pct)
        if amount > 0:
            by_pool[key]["topup"] += amount
            by_pool[key]["people"] += 1
            items.append({"emp_id": e["emp_id"], "name": e["name"], "country": e["country"], "function": e["function"],
                          "grade": e["grade"], "currency": e["currency"], "fixed": e["fixed"], "pct": pct,
                          "new_fixed": round(e["fixed"] * (1 + pct / 100)), "topup": round(amount),
                          "rule": binding["rule"], "from": binding["from"], "starts_later": binding["starts_later"],
                          "eligible": eligible(e, cycle)})
        warn, wbind = C.topup(person_floors, pct, "warning")
        if warn > 0:
            g = warnings[(e["country"], wbind["rule"])]
            g.update(kind="minimum", currency=e["currency"], date=min(g.get("date") or wbind["from"], wbind["from"]))
            g["people"].append({"emp_id": e["emp_id"], "name": e["name"], "amount": round(warn)})
        share = C.wage_share_gap(e, rules, start, pct, amount)
        if share:
            g = warnings[(e["country"], share["rule"])]
            g.update(kind="wage_share", currency=e["currency"], required=share["required"])
            g["people"].append({"emp_id": e["emp_id"], "name": e["name"], "amount": share["move"]})
        impact_rows.append({"country": e["country"], "grade": e["grade"], "gender": e["gender"], "fixed": e["fixed"],
                            "new_fixed": e["fixed"] * (1 + pct / 100) + amount})
    return {"window": [start.isoformat(), end.isoformat()], "items": sorted(items, key=lambda i: (i["country"], -i["topup"])),
            "by_pool": {f"{k[0]}|{k[1]}": {"topup": round(v["topup"]), "people": v["people"]} for k, v in by_pool.items()},
            "warnings": [_warning(country, check, g) for (country, check), g in sorted(warnings.items())],
            "equity": C.equity_impact(impact_rows, eu)}


def _warning(country, check, g):
    people, total = g["people"], sum(p["amount"] for p in g["people"])
    n = len(people)
    if g["kind"] == "wage_share":
        detail = (f"{n} {'person' if n == 1 else 'people'} would have basic + DA under {g['required']:g}% of total pay. Moving "
                  f"{C.money(total, g['currency'])} in total from allowances to basic fixes it at no extra cost.")
    else:
        detail = (f"{n} {'person' if n == 1 else 'people'} would fall short from {g['date']}, by {C.money(total, g['currency'])} a year in total. "
                  "A warning-level rule, so it does not block approval.")
    return {"country": country, "check": check, "people": n, "detail": detail,
            "ids": [p["emp_id"] for p in sorted(people, key=lambda p: -p["amount"])[:6]]}


def compliance_state(cycle, total_inr, people_count):
    approved = cycle["settings"].get("compliance_approved")
    if not people_count:
        return {"state": "none", "approved": approved}
    if not approved:
        return {"state": "pending", "approved": None}
    stale = total_inr > approved["amount_inr"] * 1.005 + 1 or people_count > approved["people"]
    return {"state": "changed" if stale else "approved", "approved": approved}


def checks(cycle, pools, people, proposals):
    by_id = {p["emp_id"]: p for p in people}
    out = []
    for pool in pools:
        if pool["spent"] > pool["amount"] * 1.0001:
            out.append({"severity": "high", "check": "Over budget",
                        "detail": f"{pool['function']} in {pool['country']} is {pool['used_pct']}% of its pool."})
    names = lambda es: ", ".join(f"{e['name']} ({e['emp_id']})" for e in es[:4]) + (f" and {len(es) - 4} more" if len(es) > 4 else "")
    women, men = defaultdict(list), defaultdict(list)
    if cycle["kind"] in AWARD_KINDS:
        zero_high, low_high = [], []
        pool_pct = {(p["country"], p["function"]): p["budget_pct"] for p in pools}
        scales = award_scales(cycle, people)
        for emp_id, prop in proposals.items():
            e = by_id.get(emp_id)
            if not e or not eligible(e, cycle):
                continue
            pct = prop.get("award_pct") or 0
            guide = award_guideline(cycle, pool_pct.get((e["country"], e["function"]), 100), e["rating"], scales.get((e["country"], e["function"]), 1.0))
            if (e["rating"] or 0) >= 4 and pct == 0:
                zero_high.append(e)
            if (e["rating"] or 0) <= 2 and pct > guide + 10:
                low_high.append(e)
            if e["gender"] == "Female":
                women[e["rating"]].append(pct)
            elif e["gender"] == "Male":
                men[e["rating"]].append(pct)
        word = "payout" if cycle["kind"] == "bonus" else "grant"
        if zero_high:
            out.append({"severity": "high", "check": f"Strong performers with no {word}", "detail": names(zero_high), "ids": [e["emp_id"] for e in zero_high]})
        if low_high:
            out.append({"severity": "medium", "check": f"Low performers above the {word} guideline", "detail": names(low_high), "ids": [e["emp_id"] for e in low_high]})
        gap_floor = 5
    else:
        zero_high, low_high, below_min = [], [], []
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
        if zero_high:
            out.append({"severity": "high", "check": "Strong performers with no increase", "detail": names(zero_high), "ids": [e["emp_id"] for e in zero_high]})
        if low_high:
            out.append({"severity": "medium", "check": "Low performers above guideline", "detail": names(low_high), "ids": [e["emp_id"] for e in low_high]})
        if below_min:
            out.append({"severity": "medium", "check": "Still below range minimum after increase", "detail": names(below_min), "ids": [e["emp_id"] for e in below_min]})
        gap_floor = 0.5
    what = {"salary_review": "merit increases", "bonus": "bonus payouts", "lti": "grants"}[cycle["kind"]]
    for rating in sorted(set(women) & set(men)):
        if len(women[rating]) >= 5 and len(men[rating]) >= 5:
            gap = np.mean(men[rating]) - np.mean(women[rating])
            if gap >= gap_floor:
                out.append({"severity": "high", "check": f"Women rated {int(rating)} get smaller {what}",
                            "detail": f"Average {np.mean(women[rating]):.1f}% for women and {np.mean(men[rating]):.1f}% for men."})
    return out


def calibration(cycle, pools, people, proposals):
    by_id = {p["emp_id"]: p for p in people}
    pool_pct = {(p["country"], p["function"]): p["budget_pct"] for p in pools}
    award = cycle["kind"] in AWARD_KINDS
    scales = award_scales(cycle, people) if award else {}
    grid = defaultdict(list)
    functions = defaultdict(lambda: {"n": 0, "pct": [], "by_rating": defaultdict(list)})
    outliers = []
    for emp_id, prop in proposals.items():
        e = by_id.get(emp_id)
        if not e or not eligible(e, cycle) or (e["country"], e["function"]) not in pool_pct:
            continue
        budget = pool_pct[(e["country"], e["function"])]
        if award:
            pct, guide, col = prop.get("award_pct") or 0, award_guideline(cycle, budget, e["rating"], scales.get((e["country"], e["function"]), 1.0)), 0
        else:
            pct, guide, col = total_pct(prop), guideline(cycle["matrix"], budget, e["rating"], e["compa_ratio"]), band(cycle["matrix"], e["compa_ratio"])
        rating = int(e["rating"] or 3)
        grid[(rating, col)].append((pct, guide))
        f = functions[e["function"]]
        f["n"] += 1
        f["pct"].append(pct)
        f["by_rating"][rating].append(pct)
        limit = 25 if award else 2
        if abs(pct - guide) > limit:
            outliers.append({"emp_id": emp_id, "name": e["name"], "function": e["function"], "country": e["country"],
                             "grade": e["grade"], "rating": e["rating"], "compa": e["compa_ratio"], "pct": round(pct, 2),
                             "guideline": guide, "diff": round(pct - guide, 2), "comment": prop.get("comment") or ""})
    labels = ["All"] if award else cycle["matrix"]["labels"]
    cells = [{"rating": r, "cells": [{"n": len(grid[(r, c)]), "avg": round(float(np.mean([x[0] for x in grid[(r, c)]])), 2) if grid[(r, c)] else None,
                                      "guide": round(float(np.mean([x[1] for x in grid[(r, c)]])), 2) if grid[(r, c)] else None}
                                     for c in range(len(labels))]} for r in (5, 4, 3, 2, 1)]
    funcs = [{"function": k, "n": v["n"], "avg": round(float(np.mean(v["pct"])), 2),
              "by_rating": {str(r): round(float(np.mean(v["by_rating"][r])), 2) if v["by_rating"].get(r) else None for r in (5, 4, 3, 2, 1)}}
             for k, v in sorted(functions.items())]
    return {"labels": labels, "grid": cells, "functions": funcs,
            "outliers": sorted(outliers, key=lambda o: -abs(o["diff"])), "limit": 25 if award else 2,
            "unit": "% of target" if award else "% increase"}


def vesting(cycle, amount):
    years = int(cycle["settings"].get("vesting_years", 3))
    start = date.fromisoformat(cycle["effective_date"])
    return [{"date": start.replace(year=start.year + i).isoformat(), "amount": round(amount / years)} for i in range(1, years + 1)]


def apply(con, cycle, pools, people, proposals, username, rules=None, statutory_items=None):
    approved = {(p["country"], p["function"]) for p in pools if p["status"] == "approved"}
    by_id = {p["emp_id"]: p for p in people}
    applied = 0
    if cycle["kind"] in AWARD_KINDS:
        for emp_id, prop in proposals.items():
            e = by_id.get(emp_id)
            if not e or (e["country"], e["function"]) not in approved or not eligible(e, cycle):
                continue
            amount = round(cost(cycle, e, prop))
            con.execute("INSERT OR REPLACE INTO awards VALUES (?,?,?,?,?,?,?,?,?)",
                        (cycle["id"], emp_id, cycle["kind"], cycle["effective_date"], e["currency"], round(target(cycle, e)),
                         round(prop.get("award_pct") or 0, 1), amount,
                         json.dumps(vesting(cycle, amount) if cycle["kind"] == "lti" else [])))
            applied += 1
        con.execute("UPDATE cycles SET status='applied' WHERE id=?", (cycle["id"],))
        return applied
    topups = {i["emp_id"]: i["topup"] for i in (statutory_items or []) if (i["country"], i["function"]) in approved}
    touched = set(proposals) | set(topups)
    for emp_id in touched:
        e = by_id.get(emp_id)
        if not e or (e["country"], e["function"]) not in approved:
            continue
        prop = proposals.get(emp_id, {}) if eligible(e, cycle) else {}
        before = e["fixed"]
        steps = [("Annual revision", prop.get("merit_pct") or 0, None)] if prop else []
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
        base, da, allowances = e["base"] * factor, (e["da"] or 0) * factor, (e["allowances"] or 0) * factor
        extra = topups.get(emp_id, 0)
        if extra > 0:
            con.execute("INSERT INTO comp_history VALUES (?,?,?,?,?,?,?,?,?)",
                        (emp_id, cycle["effective_date"], "Statutory correction", grade, grade, round(running), round(running + extra),
                         round(100 * extra / running, 2) if running else 0, f"{cycle['name']}. Raised to the statutory minimum, funded from the compliance budget."))
            base += extra
        con.execute('UPDATE employees SET base=?, da=?, allowances=?, grade=? WHERE emp_id=?',
                    (round(base), round(da), round(allowances), grade, emp_id))
        applied += 1
    con.execute("UPDATE cycles SET status='applied' WHERE id=?", (cycle["id"],))
    return applied
