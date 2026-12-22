import json
from datetime import date

from .db import ROOT

WEEKS_PER_YEAR = 52


def load_rules():
    return json.loads((ROOT / "rules" / "statutory.json").read_text())


def fixed_pay(e) -> float:
    return (e["base"] or 0) + (e["da"] or 0) + (e["allowances"] or 0)


def total_pay(e) -> float:
    return fixed_pay(e) + (e["variable"] or 0)


def years_between(start: str, end: date) -> float:
    return (end - date.fromisoformat(start)).days / 365.25


def _active(rule, as_of: date) -> bool:
    start = date.fromisoformat(rule["effective_from"])
    end = date.fromisoformat(rule.get("effective_to", "9999-12-31"))
    return start <= as_of <= end


def _applies(rule, e, as_of: date) -> bool:
    if rule["country"] != e["country"] or not _active(rule, as_of):
        return False
    for rule_key, field in (("state", "state"), ("location", "location"),
                            ("skill", "skill_level"), ("nationality", "nationality")):
        if rule_key in rule and (e[field] or "").lower() != rule[rule_key].lower():
            return False
    age = int(years_between(e["birth_date"], as_of))
    return rule.get("min_age", 0) <= age <= rule.get("max_age", 200)


def has_minimum_rule(e, rules, as_of: date) -> bool:
    return any(r["type"].startswith("min_") and _applies(r, e, as_of) for r in rules)


def statutory_findings(e, rules, as_of: date):
    applicable = [r for r in rules if _applies(r, e, as_of)]
    findings = []

    periods = {"min_hourly": "per hour", "min_monthly": "per month", "min_annual": "per year"}
    for kind, unit in periods.items():
        candidates = [r for r in applicable if r["type"] == kind]
        if not candidates:
            continue
        rule = max(candidates, key=lambda r: r["amount"])
        annual = (e["base"] or 0) + (e["da"] or 0) if rule["pay_basis"] == "base_da" else fixed_pay(e)
        annual_factor = {"min_hourly": e["weekly_hours"] * WEEKS_PER_YEAR, "min_monthly": 12, "min_annual": 1}[kind]
        actual = annual / annual_factor
        if actual + 1e-9 < rule["amount"]:
            findings.append({
                "rule_id": rule["id"], "rule": rule["name"], "severity": rule["severity"],
                "actual": round(actual, 2), "required": rule["amount"], "unit": unit,
                "pay_counted": "base + DA" if rule["pay_basis"] == "base_da" else "fixed pay",
                "annual_gap": round((rule["amount"] - actual) * annual_factor, 2),
                "note": rule.get("note", ""), "source": rule["source"]})

    for rule in (r for r in applicable if r["type"] == "wage_share"):
        total = total_pay(e)
        wages = (e["base"] or 0) + (e["da"] or 0)
        if total and wages / total + 1e-9 < rule["min_share"]:
            findings.append({
                "rule_id": rule["id"], "rule": rule["name"], "severity": rule["severity"],
                "actual": round(100 * wages / total, 1), "required": 100 * rule["min_share"], "unit": "% of total",
                "annual_gap": 0, "wage_add_back": round(total * rule["min_share"] - wages, 2),
                "note": rule.get("note", ""), "source": rule["source"]})
    return findings


def range_for(e, ranges):
    return ranges.get((e["country"], e["bu"], e["grade"])) or ranges.get((e["country"], "*", e["grade"]))


def range_position(e, ranges):
    band = range_for(e, ranges)
    if not band:
        return {"status": "no_range", "compa_ratio": None, "to_min": 0, "range": None}
    pay = fixed_pay(e)
    status = "below" if pay < band["min"] else "above" if pay > band["max"] else "within"
    return {"status": status, "compa_ratio": round(pay / band["mid"], 3),
            "to_min": round(max(0, band["min"] - pay), 2),
            "range": {**{k: band[k] for k in ("min", "mid", "max")}, "source": band.get("source", "uploaded")}}
