from collections import defaultdict
from datetime import date, timedelta

import numpy as np

from . import rules as R

MINIMUMS = ("min_hourly", "min_monthly", "min_annual")
UNITS = {"min_hourly": "an hour", "min_monthly": "a month", "min_annual": "a year"}


def window(effective_date: str, months: int = 12):
    start = date.fromisoformat(effective_date)
    return start, start + timedelta(days=round(months * 30.44))


def _factor(kind, e):
    return {"min_hourly": (e["weekly_hours"] or 40) * R.WEEKS_PER_YEAR, "min_monthly": 12, "min_annual": 1}[kind]


def floors(e, rules, start: date, end: date):
    country_rules = [r for r in rules if r["country"] == e["country"] and r["type"] in MINIMUMS]
    checkpoints = {start} | {date.fromisoformat(r["effective_from"]) for r in country_rules
                             if start < date.fromisoformat(r["effective_from"]) <= end}
    best = {}
    for day in sorted(checkpoints):
        for kind in MINIMUMS:
            for severity in ("breach", "warning"):
                found = [r for r in country_rules if r["type"] == kind and r["severity"] == severity and R._applies(r, e, day)]
                if not found:
                    continue
                rule = max(found, key=lambda r: r["amount"])
                basis = rule["pay_basis"]
                required = rule["amount"] * _factor(kind, e)
                key = (severity, basis)
                if key not in best or required > best[key]["required"] + 1e-6:
                    best[key] = {"severity": severity, "basis": basis, "required": round(required, 2),
                                 "now": (e["base"] or 0) + (e["da"] or 0) if basis == "base_da" else R.fixed_pay(e),
                                 "rule": rule["name"], "rule_id": rule["id"], "amount": rule["amount"], "unit": UNITS[kind],
                                 "from": max(day, start).isoformat(), "starts_later": day > start}
    return list(best.values())


def topup(person_floors, pct, severity="breach"):
    gap, binding = 0.0, None
    for f in person_floors:
        if f["severity"] != severity:
            continue
        short = f["required"] - f["now"] * (1 + pct / 100)
        if short > gap + 0.005:
            gap, binding = short, f
    return round(gap, 2), binding


def wage_share_gap(e, rules, day: date, pct: float, extra: float):
    for rule in rules:
        if rule["type"] == "wage_share" and R._applies(rule, e, day):
            factor = 1 + pct / 100
            wages = ((e["base"] or 0) + (e["da"] or 0)) * factor + extra
            total = R.fixed_pay(e) * factor + extra + (e["variable"] or 0)
            if total and wages / total + 1e-9 < rule["min_share"]:
                return {"rule": rule["name"], "share": round(100 * wages / total, 1), "required": 100 * rule["min_share"],
                        "move": round(total * rule["min_share"] - wages)}
    return None


def mean_gap(rows, key):
    women = [r[key] for r in rows if r["gender"] == "Female"]
    men = [r[key] for r in rows if r["gender"] == "Male"]
    if len(women) < 3 or len(men) < 3:
        return None
    return round(float(100 * (1 - np.mean(women) / np.mean(men))), 1)


def equity_impact(rows, eu):
    by_country = defaultdict(list)
    for r in rows:
        by_country[r["country"]].append(r)
    out = []
    threshold = eu["gap_threshold_pct"]
    for country, members in sorted(by_country.items()):
        before, after = mean_gap(members, "fixed"), mean_gap(members, "new_fixed")
        if before is None:
            continue
        flagged = []
        if country in eu["countries"]:
            grades = defaultdict(list)
            for m in members:
                grades[m["grade"]].append(m)
            for grade, gm in sorted(grades.items()):
                g_before, g_after = mean_gap(gm, "fixed"), mean_gap(gm, "new_fixed")
                if g_after is not None and abs(g_after) >= threshold:
                    flagged.append({"grade": grade, "before": g_before, "after": g_after})
        out.append({"country": country, "eu": country in eu["countries"], "before": before, "after": after,
                    "change": round(after - before, 1), "women": sum(m["gender"] == "Female" for m in members),
                    "men": sum(m["gender"] == "Male" for m in members), "flagged": flagged})
    return out


def money(amount, currency):
    if currency != "INR":
        return f"{currency} {amount:,.0f}"
    s = str(abs(round(amount)))
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return f"{'-' if amount < 0 else ''}INR {','.join(parts + [tail])}"
