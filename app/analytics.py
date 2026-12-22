from collections import Counter, defaultdict
from datetime import date

import numpy as np

from . import rules as R

MIN_GROUP = 5
MIN_GENDER = 3

DIMENSIONS = ["region", "country", "location", "bu", "function", "grade", "designation", "position",
              "gender", "nationality", "age_band", "tenure_band"]
METRICS = ("fixed", "total", "base", "variable")


def age_band(age):
    return "<30" if age < 30 else "30-39" if age < 40 else "40-49" if age < 50 else "50+"


def tenure_band(years):
    return "<2 yrs" if years < 2 else "2-5 yrs" if years < 5 else "5-10 yrs" if years < 10 else "10+ yrs"


def status(e):
    severities = {f["severity"] for f in e["findings"]}
    if "breach" in severities:
        return "breach"
    if "warning" in severities:
        return "warning"
    return "ok" if e["min_checked"] else "unchecked"


def enrich(rows, ranges, config, as_of: date):
    rules, regions = config["rules"], config["regions"]
    out = []
    for row in rows:
        e = dict(row)
        e["region"] = regions.get(e["country"], "Other")
        e["age"] = int(R.years_between(e["birth_date"], as_of))
        e["tenure"] = round(R.years_between(e["hire_date"], as_of), 1)
        e["age_band"] = age_band(e["age"])
        e["tenure_band"] = tenure_band(e["tenure"])
        e["nationality"] = e["nationality"] or "Not recorded"
        e["fixed"] = R.fixed_pay(e)
        e["total"] = R.total_pay(e)
        e["findings"] = R.statutory_findings(e, rules, as_of)
        e.update(R.range_position(e, ranges))
        e["min_checked"] = R.has_minimum_rule(e, rules, as_of)
        e["compliance"] = status(e)
        out.append(e)
    return out


def converter(fx, currency):
    def convert(amount, source):
        return amount * fx[source] / fx[currency]
    return convert


def explore(people, group_by, metric, convert, suppress):
    groups = defaultdict(list)
    for e in people:
        groups[tuple(str(e[d]) for d in group_by)].append(e)
    result = []
    for key, members in groups.items():
        row = {"keys": list(key), "headcount": len(members)}
        if suppress and len(members) < MIN_GROUP:
            row["suppressed"] = True
        else:
            values = np.array([convert(m[metric] or 0, m["currency"]) for m in members])
            compa = ([(m[metric] or 0) / m["range"]["mid"] for m in members if m["range"]]
                     if metric in ("fixed", "total") else [])
            row.update(min=float(values.min()), p25=float(np.percentile(values, 25)),
                       median=float(np.median(values)), mean=float(values.mean()),
                       p75=float(np.percentile(values, 75)), max=float(values.max()),
                       sum=float(values.sum()),
                       compa=round(float(np.mean(compa)), 2) if compa else None,
                       female_pct=round(100 * sum(m["gender"] == "Female" for m in members) / len(members), 1))
        result.append(row)
    return sorted(result, key=lambda r: -r["headcount"])


def overview(people, convert):
    by_country = defaultdict(list)
    for e in people:
        by_country[e["country"]].append(e)
    table = []
    for country, members in sorted(by_country.items()):
        breaches = sum(any(f["severity"] == "breach" for f in m["findings"]) for m in members)
        warnings = sum(any(f["severity"] == "warning" for f in m["findings"]) for m in members)
        states = Counter(m["compliance"] for m in members)
        table.append({
            "country": country, "region": members[0]["region"], "headcount": len(members),
            "breaches": breaches, "warnings": warnings,
            "status": {k: states.get(k, 0) for k in ("breach", "warning", "unchecked", "ok")},
            "breach_cost": sum(convert(sum(f["annual_gap"] for f in m["findings"] if f["severity"] == "breach"), m["currency"])
                               for m in members),
            "not_checked": sum(not m["min_checked"] for m in members),
            "below_range": sum(m["status"] == "below" for m in members),
            "above_range": sum(m["status"] == "above" for m in members),
            "no_range": sum(m["status"] == "no_range" for m in members),
            "payroll": sum(convert(m["total"], m["currency"]) for m in members),
            "statutory_cost": sum(convert(sum(f["annual_gap"] for f in m["findings"]), m["currency"]) for m in members),
            "range_cost": sum(convert(m["to_min"], m["currency"]) for m in members),
        })
    heat = defaultdict(lambda: [0, 0])
    for e in people:
        cell = heat[(e["country"], e["bu"])]
        cell[0] += 1
        cell[1] += bool(e["findings"]) or e["status"] in ("below", "above")
    return {"countries": table,
            "heatmap": [{"country": c, "bu": b, "headcount": n, "exceptions": x} for (c, b), (n, x) in sorted(heat.items())]}


def _gap(members):
    women = [m["fixed"] for m in members if m["gender"] == "Female"]
    men = [m["fixed"] for m in members if m["gender"] == "Male"]
    if len(women) < MIN_GENDER or len(men) < MIN_GENDER:
        return None
    return {"women": len(women), "men": len(men),
            "mean_gap": round(float(100 * (1 - np.mean(women) / np.mean(men))), 1),
            "median_gap": round(float(100 * (1 - np.median(women) / np.median(men))), 1)}


def adjusted_gap(members):
    data = [m for m in members if m["gender"] in ("Female", "Male") and m["fixed"] > 0]
    controls = {k: sorted({m[k] for m in data})[1:] for k in ("grade", "function", "location")}
    width = 4 + sum(len(v) for v in controls.values())
    women = sum(m["gender"] == "Female" for m in data)
    if women < 10 or len(data) - women < 10 or len(data) < width + 20:
        return None
    X = np.array([[1.0, m["gender"] == "Female", m["tenure"], m["rating"] or 0]
                  + [float(m[k] == level) for k, levels in controls.items() for level in levels]
                  for m in data], dtype=float)
    y = np.log([m["fixed"] for m in data])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    residual = y - X @ beta
    dof = len(y) - np.linalg.matrix_rank(X)
    covariance = (residual @ residual / dof) * np.linalg.pinv(X.T @ X)
    se = float(np.sqrt(covariance[1, 1]))
    pct = lambda b: round(float(100 * (1 - np.exp(b))), 1)
    return {"gap": pct(beta[1]), "low": pct(beta[1] + 1.96 * se), "high": pct(beta[1] - 1.96 * se),
            "n": len(data), "significant": bool(abs(beta[1]) > 1.96 * se)}


def equity(people, eu):
    by_country = defaultdict(list)
    for e in people:
        by_country[e["country"]].append(e)
    countries = []
    for country, members in sorted(by_country.items()):
        categories = defaultdict(list)
        for m in members:
            categories[(m["grade"], m["function"])].append(m)
        cohorts, hidden = [], 0
        for (grade, function), group in sorted(categories.items()):
            gap = _gap(group)
            if gap is None:
                hidden += 1
                continue
            cohorts.append({"grade": grade, "function": function, **gap,
                            "over_threshold": abs(gap["mean_gap"]) >= eu["gap_threshold_pct"]})
        countries.append({"country": country, "region": members[0]["region"], "headcount": len(members),
                          "eu": country in eu["countries"],
                          "reporting_required": country in eu["countries"] and len(members) >= eu["reporting_min_employees"],
                          "genders": dict(Counter(m["gender"] for m in members)),
                          "raw": _gap(members), "adjusted": adjusted_gap(members),
                          "cohorts": sorted(cohorts, key=lambda c: -abs(c["mean_gap"])), "cohorts_too_small": hidden})
    return {"threshold": eu["gap_threshold_pct"], "eu_note": eu["note"], "eu_source": eu["source"], "countries": countries}
