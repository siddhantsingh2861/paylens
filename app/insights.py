import math
from collections import Counter, defaultdict
from datetime import date

import numpy as np

from . import roles
from .merit import GRADE_ORDER

MIN_PEERS = 5
PERIOD_WORD = {"per month": "months", "per hour": "hours", "per year": "year"}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
CATEGORY = {"Statutory breach": "Compliance", "Statutory warning": "Compliance",
            "Below range minimum": "Range", "Above range maximum": "Range",
            "Below peer median": "Parity", "Below modelled pay": "Parity", "Below peers of the other gender": "Parity",
            "New hire paid above tenured peers": "Parity", "Paid above next grade": "Parity",
            "Strong performer low in range": "Performance", "Low performer high in range": "Performance",
            "No increase in 2+ years": "Progression", "Long time in grade": "Progression"}
CASE_TYPES = list(CATEGORY)


def months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month


def history_index(rows):
    index = defaultdict(list)
    for r in rows:
        index[r["emp_id"]].append(dict(r))
    for events in index.values():
        events.sort(key=lambda e: (e["effective_date"], {"Hire": 0, "Annual revision": 1, "Promotion": 2, "Correction": 3}.get(e["event"], 4)))
    return index


def history_metrics(person, events, as_of: date):
    hire = next((e for e in events if e["event"] == "Hire"), None)
    past = [e for e in events if e["effective_date"] <= as_of.isoformat()]
    raises = [e for e in past if e["event"] != "Hire" and (e["pct"] or 0) > 0]
    revisions = [e for e in past if e["event"] == "Annual revision"]
    promos = [e for e in past if e["event"] == "Promotion"]
    last_raise = date.fromisoformat(raises[-1]["effective_date"]) if raises else None
    since = date.fromisoformat(promos[-1]["effective_date"]) if promos else date.fromisoformat(person["hire_date"])
    years = (as_of - date.fromisoformat(person["hire_date"])).days / 365.25
    start = hire["fixed_after"] if hire else None
    cagr = round(100 * ((person["fixed"] / start) ** (1 / years) - 1), 1) if start and years >= 1 else None
    return {
        "increases": len(raises), "promotions": len(promos), "corrections": sum(e["event"] == "Correction" for e in past),
        "avg_revision": round(float(np.mean([e["pct"] for e in revisions])), 1) if revisions else None,
        "last_revision": round(revisions[-1]["pct"], 1) if revisions else None,
        "last_increase": last_raise.isoformat() if last_raise else None,
        "months_since_increase": months_between(last_raise or date.fromisoformat(person["hire_date"]), as_of),
        "years_in_grade": round((as_of - since).days / 365.25, 1),
        "grade_since": since.isoformat(), "grade_since_source": "last promotion" if promos else "hire date",
        "hire_fixed": start, "hire_grade": hire["grade_to"] if hire else None, "cagr": cagr,
        "growth_since_hire": round(100 * (person["fixed"] / start - 1), 1) if start else None,
        "promoted_3y": any((as_of - date.fromisoformat(e["effective_date"])).days <= 3 * 365 for e in promos),
    }


def peer_key(p):
    return (p["country"], p["grade"], p["function"])


def peer_index(people):
    groups = defaultdict(list)
    for p in people:
        groups[peer_key(p)].append(p)
    return groups


def peers_for(person, groups, wide):
    group = groups.get(peer_key(person), [])
    if len(group) >= MIN_PEERS:
        return group, f"{person['grade']} {person['function']} in {person['country']}"
    return wide.get((person["country"], person["grade"]), group), f"{person['grade']} in {person['country']} (all functions)"


def percentile(value, values):
    values = sorted(values)
    if len(values) < 2:
        return None
    below = sum(v < value for v in values)
    equal = sum(v == value for v in values)
    return round(100 * (below + 0.5 * equal) / len(values))


def _median(values):
    return float(np.median(values)) if values else None


def build_context(people, history, as_of):
    groups = peer_index(people)
    wide = defaultdict(list)
    for p in people:
        wide[(p["country"], p["grade"])].append(p)
    by_grade = defaultdict(list)
    for p in people:
        by_grade[(p["country"], p["function"], p["grade"])].append(p["fixed"])
    for p in people:
        p["history"] = history_metrics(p, history.get(p["emp_id"], []), as_of)
        peers, _ = peers_for(p, groups, wide)
        p["peer_n"] = len(peers)
        p["peer_pct"] = percentile(p["fixed"], [q["fixed"] for q in peers]) if len(peers) >= MIN_PEERS else None
    return {"groups": groups, "wide": wide, "by_grade": by_grade, "model_cfg": roles.framework()["model"]}


def num(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def grouped(v, cur):
    if cur != "INR":
        return f"{v:,.0f}"
    s = str(abs(round(v)))
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ("-" if v < 0 else "") + ",".join(parts + [tail])


def cases_for(p, ctx):
    out = []
    cur = p["currency"]

    def m(v):
        return f"{cur} {grouped(v, cur)}"

    def add(kind, severity, detail, cost=0.0, inputs=(), rule="", working=""):
        cost = round(max(0.0, cost))
        out.append({"emp_id": p["emp_id"], "name": p["name"], "country": p["country"], "function": p["function"],
                    "grade": p["grade"], "bu": p["bu"], "gender": p["gender"], "category": CATEGORY[kind], "type": kind,
                    "severity": severity, "detail": detail, "cost": cost, "currency": cur,
                    "basis": {"inputs": [{"label": a, "value": b} for a, b in inputs], "rule": rule,
                              "cost": working if cost else ""}})

    fixed_line = ("Fixed pay", f"{m(p['fixed'])} (base {grouped(p['base'] or 0, cur)} + DA {grouped(p['da'] or 0, cur)} + allowances {grouped(p['allowances'] or 0, cur)})")
    for f in p["findings"]:
        ins = [("Minimum that applies", f["rule"]), ("Pay counted", f.get("pay_counted", "fixed pay")),
               ("Paid", f"{num(f['actual'])} {f['unit']}"), ("Required", f"{num(f['required'])} {f['unit']}")]
        if f["severity"] == "breach":
            short = f["required"] - f["actual"]
            periods = round(f["annual_gap"] / short) if short else 0
            add("Statutory breach", "high", f"{f['rule']}: paid {num(f['actual'])} against {num(f['required'])} {f['unit']}.", f["annual_gap"],
                ins, "Pay on the rule's basis must be at least the highest minimum that applies to this person on today's date.",
                f"({num(f['required'])} - {num(f['actual'])}) x {periods:,} {PERIOD_WORD.get(f['unit'], 'periods')} a year = {m(f['annual_gap'])}.")
        else:
            add("Statutory warning", "medium", f"{f['rule']}: {f['actual']} against {f['required']} {f['unit']}.", 0, ins,
                "A rule with warning severity, such as an upcoming minimum, is not yet met.")
    rng = p["range"]
    if rng:
        src = "modelled from the pay line" if rng.get("source") == "model" else "uploaded pay range"
        rng_inputs = [fixed_line, ("Range", f"{m(rng['min'])} min, {m(rng['mid'])} mid, {m(rng['max'])} max ({src})")]
    if p["status"] == "below":
        add("Below range minimum", "high", f"Fixed pay {p['fixed']:,.0f} is below the range minimum of {rng['min']:,.0f}.", p["to_min"],
            rng_inputs, "Fixed pay is below the minimum of the grade range.", f"Range minimum {m(rng['min'])} - fixed pay {m(p['fixed'])} = {m(p['to_min'])}.")
    elif p["status"] == "above":
        add("Above range maximum", "low", f"Fixed pay {p['fixed']:,.0f} is above the range maximum of {rng['max']:,.0f}.", 0,
            rng_inputs, "Fixed pay is above the maximum of the grade range.")

    group = ctx["groups"].get(peer_key(p), [])
    others = [q["fixed"] for q in group if q["emp_id"] != p["emp_id"]]
    peer_label = f"{p['grade']} {p['function']} in {p['country']}"
    if len(others) >= MIN_PEERS - 1:
        med = _median(others)
        if p["fixed"] < 0.85 * med:
            add("Below peer median", "high" if p["fixed"] < 0.75 * med else "medium",
                f"Paid {100 * p['fixed'] / med:.0f}% of the median for {len(others)} peers in the same grade and function.", 0.9 * med - p["fixed"],
                [fixed_line, ("Peer group", f"{len(others)} others in {peer_label}"), ("Peer median", m(med)),
                 ("Ratio", f"{m(p['fixed'])} / {m(med)} = {100 * p['fixed'] / med:.1f}%")],
                "Flagged below 85% of the peer median; high below 75%.",
                f"Lift to 90% of the peer median: 0.9 x {m(med)} - {m(p['fixed'])} = {m(0.9 * med - p['fixed'])}.")
        if p["gender"] in ("Female", "Male"):
            other = "Male" if p["gender"] == "Female" else "Female"
            opposite = [q["fixed"] for q in group if q["gender"] == other]
            same = [q["fixed"] for q in group if q["gender"] == p["gender"]]
            if len(opposite) >= 3 and len(same) >= 3:
                omed = _median(opposite)
                if p["fixed"] < 0.9 * omed:
                    add("Below peers of the other gender", "high" if p["fixed"] < 0.85 * omed else "medium",
                        f"Paid {100 * p['fixed'] / omed:.0f}% of the median for {len(opposite)} {other.lower()} peers in the same grade and function.",
                        0.95 * omed - p["fixed"],
                        [fixed_line, ("Comparison group", f"{len(opposite)} {other.lower()} peers in {peer_label}"),
                         (f"{other} median", m(omed)), ("Ratio", f"{100 * p['fixed'] / omed:.1f}%")],
                        "Needs at least 3 women and 3 men in the group. Flagged below 90% of the other gender's median; high below 85%.",
                        f"Lift to 95% of that median: 0.95 x {m(omed)} - {m(p['fixed'])} = {m(0.95 * omed - p['fixed'])}.")
        tenured = [q["fixed"] for q in group if q["tenure"] >= 3 and q["emp_id"] != p["emp_id"]]
        if p["tenure"] < 1.5 and len(tenured) >= 3:
            p75 = float(np.percentile(tenured, 75))
            if p["fixed"] > p75:
                add("New hire paid above tenured peers", "medium",
                    f"Joined {p['tenure']} years ago and is paid more than three quarters of the {len(tenured)} peers with 3+ years of tenure.", 0,
                    [fixed_line, ("Tenure", f"{p['tenure']} years (hired {p['hire_date']})"),
                     ("Tenured peers", f"{len(tenured)} in {peer_label} with 3+ years"), ("Their 75th percentile", m(p75))],
                    "Tenure under 1.5 years and fixed pay above the 75th percentile of peers with 3+ years. Signals compression.")
    gap, z = p.get("model_gap"), p.get("model_z")
    cfg = ctx["model_cfg"]
    if z is not None and z < -cfg["flag_sd"]:
        cut = 100 * (math.exp(-cfg["flag_sd"] * p["model_sd"]) - 1)
        add("Below modelled pay", "high" if z < -cfg["high_sd"] else "medium",
            f"Paid {abs(gap):.0f}% below the pay line for a role of {p['role_points']} points in {p['function']}, {p['location']}.",
            0.9 * p["model_pay"] - p["fixed"],
            [fixed_line, ("Role worth", f"{p['role_points']} points ({'scored role' if p['points_source'] == 'evaluated' else 'estimated from grade'})"),
             ("Modelled pay", f"{m(p['model_pay'])} for {p['function']} in {p['location']}"), ("Gap", f"{gap:.1f}%"),
             ("Model error in this country", f"{p['model_sd']:.3f} on log pay, so this is {abs(z):.1f} standard errors below the line")],
            f"The country pay line predicts pay from role points, function and location. Flagged more than {cfg['flag_sd']} standard errors "
            f"below it (about {cut:.0f}% here); high beyond {cfg['high_sd']}.",
            f"Lift to 90% of modelled pay: 0.9 x {m(p['model_pay'])} - {m(p['fixed'])} = {m(0.9 * p['model_pay'] - p['fixed'])}.")
    if p["grade"] in GRADE_ORDER[:-1]:
        up = GRADE_ORDER[GRADE_ORDER.index(p["grade"]) + 1]
        nxt = ctx["by_grade"].get((p["country"], p["function"], up), [])
        if len(nxt) >= MIN_PEERS and p["fixed"] > _median(nxt):
            add("Paid above next grade", "medium", f"Paid more than the median of the {len(nxt)} people one grade up in the same function.", 0,
                [fixed_line, ("Next grade group", f"{len(nxt)} people in {up} {p['function']}, {p['country']}"), (f"{up} median", m(_median(nxt)))],
                "Fixed pay is above the median of the next grade up. Check the grade or the pay.")
    compa = p["compa_ratio"]
    if compa is not None:
        compa_inputs = [("Rating", int(p["rating"]) if p["rating"] else "none"), fixed_line, ("Range midpoint", m(rng["mid"])),
                        ("Compa-ratio", f"{m(p['fixed'])} / {m(rng['mid'])} = {compa:.2f}")]
        if (p["rating"] or 0) >= 4 and compa < 0.9:
            add("Strong performer low in range", "high", f"Rated {int(p['rating'])} with a compa-ratio of {compa:.2f}.",
                0.95 * rng["mid"] - p["fixed"], compa_inputs, "Rating of 4 or more and compa-ratio below 0.90.",
                f"Lift to a compa-ratio of 0.95: 0.95 x {m(rng['mid'])} - {m(p['fixed'])} = {m(0.95 * rng['mid'] - p['fixed'])}.")
        if (p["rating"] or 5) <= 2 and compa > 1.15:
            add("Low performer high in range", "low", f"Rated {int(p['rating'])} with a compa-ratio of {compa:.2f}.", 0,
                compa_inputs, "Rating of 2 or less and compa-ratio above 1.15.")
    h = p["history"]
    if p["tenure"] >= 2 and h["months_since_increase"] >= 24:
        add("No increase in 2+ years", "high" if h["months_since_increase"] >= 36 else "medium",
            f"Last increase {h['months_since_increase']} months ago" + (f" ({h['last_increase']})." if h["last_increase"] else ", since joining."), 0,
            [("Last increase", h["last_increase"] or f"none since hire on {p['hire_date']}"), ("Months since", h["months_since_increase"]),
             ("Tenure", f"{p['tenure']} years")],
            "Tenure of 2+ years and no pay increase in 24 months; high at 36. Any revision, promotion or correction above 0% counts.")
    if h["years_in_grade"] >= 5 and (p["rating"] or 0) >= 4 and p["grade"] != GRADE_ORDER[-1]:
        add("Long time in grade", "medium", f"{h['years_in_grade']} years in {p['grade']} and rated {int(p['rating'])}.", 0,
            [("In grade since", f"{h['grade_since']} ({h['grade_since_source']})"), ("Years in grade", h["years_in_grade"]),
             ("Rating", int(p["rating"])), ("Promotions in history", h["promotions"])],
            "5+ years in the same grade with a rating of 4 or more, and not in the top grade.")
    return out


def all_cases(people, ctx):
    rows = []
    for p in people:
        rows.extend(cases_for(p, ctx))
    return sorted(rows, key=lambda c: (SEVERITY_ORDER[c["severity"]], c["category"], c["emp_id"]))


def case_summary(cases, convert):
    by_type = defaultdict(lambda: {"count": 0, "people": set(), "cost": 0.0, "high": 0})
    for c in cases:
        b = by_type[c["type"]]
        b["count"] += 1
        b["people"].add(c["emp_id"])
        b["cost"] += convert(c["cost"], c["currency"])
        b["high"] += c["severity"] == "high"
    types = [{"type": t, "category": CATEGORY[t], "count": v["count"], "high": v["high"], "cost": round(v["cost"])}
             for t, v in by_type.items()]
    order = list(CATEGORY)
    return {"types": sorted(types, key=lambda t: order.index(t["type"])),
            "people": len({c["emp_id"] for c in cases}),
            "cost": round(sum(t["cost"] for t in types)),
            "by_category": dict(Counter(c["category"] for c in cases))}


def directory_row(p, cases):
    worst = min((SEVERITY_ORDER[c["severity"]] for c in cases), default=None)
    return {k: p[k] for k in ("emp_id", "name", "country", "location", "bu", "function", "grade", "designation", "gender",
                              "rating", "currency", "fixed", "total", "tenure", "model_gap", "role_points")} | {
        "compa": p["compa_ratio"], "peer_pct": p["peer_pct"], "cases": len(cases),
        "worst": {0: "high", 1: "medium", 2: "low"}.get(worst), "months_since_increase": p["history"]["months_since_increase"]}


def profile(p, people, ctx, events, cases, show_points):
    peers, label = peers_for(p, ctx["groups"], ctx["wide"])
    values = [q["fixed"] for q in peers]
    stats = None
    if len(peers) >= MIN_PEERS:
        women = [q["fixed"] for q in peers if q["gender"] == "Female"]
        men = [q["fixed"] for q in peers if q["gender"] == "Male"]
        same_title = [q["fixed"] for q in peers if q["designation"] == p["designation"]]
        stats = {"n": len(peers), "label": label, "median": _median(values), "p25": float(np.percentile(values, 25)),
                 "p75": float(np.percentile(values, 75)), "min": min(values), "max": max(values),
                 "percentile": percentile(p["fixed"], values),
                 "women_median": _median(women) if len(women) >= 3 else None, "women": len(women),
                 "men_median": _median(men) if len(men) >= 3 else None, "men": len(men),
                 "title_median": _median(same_title) if len(same_title) >= 3 else None,
                 "compa_median": _median([q["compa_ratio"] for q in peers if q["compa_ratio"] is not None]),
                 "points": [{"fixed": q["fixed"], "gender": q["gender"], "self": q["emp_id"] == p["emp_id"],
                             "tenure": q["tenure"], "rating": q["rating"]} for q in peers] if show_points else None}
    rng = p["range"]
    penetration = round(100 * (p["fixed"] - rng["min"]) / (rng["max"] - rng["min"]), 0) if rng and rng["max"] > rng["min"] else None
    nxt = None
    if p["grade"] in GRADE_ORDER[:-1]:
        up = ctx["by_grade"].get((p["country"], p["function"], GRADE_ORDER[GRADE_ORDER.index(p["grade"]) + 1]), [])
        nxt = {"grade": GRADE_ORDER[GRADE_ORDER.index(p["grade"]) + 1], "median": _median(up), "n": len(up)} if len(up) >= 3 else None
    fields = ("emp_id", "name", "country", "state", "location", "region", "bu", "function", "designation", "position", "grade",
              "gender", "nationality", "age", "birth_date", "hire_date", "tenure", "rating", "currency", "weekly_hours",
              "base", "da", "allowances", "variable", "fixed", "total", "compa_ratio", "status", "to_min", "findings", "compliance", "history",
              "role_points", "points_source", "model_pay", "model_gap")
    return {**{k: p[k] for k in fields}, "range": rng, "penetration": penetration, "peers": stats, "next_grade": nxt,
            "events": events, "cases": cases}


def _bucket(value, edges, labels):
    for edge, label in zip(edges, labels):
        if value < edge:
            return label
    return labels[-1]


def insights(people, history, as_of):
    ranged = [p for p in people if p["compa_ratio"] is not None]
    compa = [p["compa_ratio"] for p in ranged]
    edges = [round(0.6 + 0.05 * i, 2) for i in range(21)]
    hist = [0] * (len(edges) + 1)
    for c in compa:
        hist[sum(c >= e for e in edges)] += 1
    bins = [{"label": f"Below {edges[0]:.2f}", "count": hist[0]}] + \
           [{"label": f"{edges[i]:.2f} to {edges[i + 1]:.2f}", "from": edges[i], "count": hist[i + 1]} for i in range(len(edges) - 1)] + \
           [{"label": f"{edges[-1]:.2f} and above", "count": hist[-1]}]

    by_rating = []
    for r in range(1, 6):
        group = [p for p in ranged if int(p["rating"] or 0) == r]
        if group:
            last = [p["history"]["last_revision"] for p in group if p["history"]["last_revision"] is not None]
            by_rating.append({"rating": r, "n": len(group), "compa": round(float(np.mean([p["compa_ratio"] for p in group])), 3),
                              "last_revision": round(float(np.mean(last)), 1) if last else None,
                              "promoted_3y": round(100 * sum(p["history"]["promoted_3y"] for p in group) / len(group), 1)})

    steps = []
    for country in sorted({p["country"] for p in people}):
        row, prev = {"country": country, "currency": next(p["currency"] for p in people if p["country"] == country), "grades": []}, None
        for g in GRADE_ORDER:
            vals = [p["fixed"] for p in people if p["country"] == country and p["grade"] == g]
            med = _median(vals)
            row["grades"].append({"grade": g, "n": len(vals), "median": med,
                                  "step": round(100 * (med / prev - 1), 0) if med and prev else None})
            prev = med or prev
        steps.append(row)

    mix = []
    for g in GRADE_ORDER:
        group = [p for p in people if p["grade"] == g and p["total"]]
        if group:
            mix.append({"grade": g, "n": len(group), "variable_share": round(100 * float(np.mean([(p["variable"] or 0) / p["total"] for p in group])), 1)})

    labels = ["Below min", "Q1", "Q2", "Q3", "Q4", "Above max"]
    penetration = []
    for country in sorted({p["country"] for p in ranged}):
        counts = Counter()
        group = [p for p in ranged if p["country"] == country]
        for p in group:
            r = p["range"]
            pos = (p["fixed"] - r["min"]) / (r["max"] - r["min"])
            counts[labels[0] if pos < 0 else labels[-1] if pos > 1 else labels[1 + min(3, int(pos * 4))]] += 1
        penetration.append({"country": country, "n": len(group), "counts": [counts[l] for l in labels]})

    ids = {p["emp_id"]: p for p in people}
    trend = defaultdict(lambda: defaultdict(list))
    for emp_id, events in history.items():
        p = ids.get(emp_id)
        if not p:
            continue
        for e in events:
            if e["event"] == "Annual revision":
                trend[p["country"]][int(e["effective_date"][:4])].append(e["pct"] or 0)
    years = sorted({y for c in trend.values() for y in c if y >= as_of.year - 6})
    increase_trend = {"years": years, "countries": [
        {"country": c, "values": [round(float(np.mean(trend[c][y])), 1) if len(trend[c][y]) >= 5 else None for y in years]}
        for c in sorted(trend)]}

    since_labels = ["Under 12 months", "12 to 24 months", "24 to 36 months", "36 months or more"]
    since = Counter(_bucket(p["history"]["months_since_increase"], [12, 24, 36], since_labels) for p in people if p["tenure"] >= 1)
    tenure = []
    for band in ("<2 yrs", "2-5 yrs", "5-10 yrs", "10+ yrs"):
        group = [p["compa_ratio"] for p in ranged if p["tenure_band"] == band]
        if group:
            tenure.append({"band": band, "n": len(group), "compa": round(float(np.mean(group)), 3)})
    return {
        "headline": {"n": len(people), "compa_avg": round(float(np.mean(compa)), 3) if compa else None,
                     "compa_median": round(float(np.median(compa)), 3) if compa else None,
                     "below_090": round(100 * sum(c < 0.9 for c in compa) / len(compa), 1) if compa else None,
                     "above_110": round(100 * sum(c > 1.1 for c in compa) / len(compa), 1) if compa else None,
                     "promoted_3y": round(100 * sum(p["history"]["promoted_3y"] for p in people) / len(people), 1) if people else None,
                     "no_raise_24m": sum(p["history"]["months_since_increase"] >= 24 for p in people if p["tenure"] >= 2)},
        "compa_hist": bins, "by_rating": by_rating, "grade_steps": steps, "pay_mix": mix,
        "penetration": {"labels": labels, "rows": penetration}, "increase_trend": increase_trend,
        "since_increase": [{"label": l, "count": since.get(l, 0)} for l in since_labels], "tenure_compa": tenure,
    }


def equity_extra(people, dimension):
    ranged = [p for p in people if p["compa_ratio"] is not None]
    by_grade = []
    for g in GRADE_ORDER:
        w = [p["compa_ratio"] for p in ranged if p["grade"] == g and p["gender"] == "Female"]
        m = [p["compa_ratio"] for p in ranged if p["grade"] == g and p["gender"] == "Male"]
        if len(w) >= 3 and len(m) >= 3:
            by_grade.append({"grade": g, "women": len(w), "men": len(m), "women_compa": round(float(np.mean(w)), 3),
                             "men_compa": round(float(np.mean(m)), 3), "gap": round(float(np.mean(m) - np.mean(w)), 3)})
    increases = []
    for r in range(1, 6):
        w = [p["history"]["last_revision"] for p in people if p["gender"] == "Female" and int(p["rating"] or 0) == r and p["history"]["last_revision"] is not None]
        m = [p["history"]["last_revision"] for p in people if p["gender"] == "Male" and int(p["rating"] or 0) == r and p["history"]["last_revision"] is not None]
        if len(w) >= 5 and len(m) >= 5:
            increases.append({"rating": r, "women": len(w), "men": len(m), "women_pct": round(float(np.mean(w)), 2),
                              "men_pct": round(float(np.mean(m)), 2), "gap": round(float(np.mean(m) - np.mean(w)), 2)})
    promo = {}
    for g in ("Female", "Male"):
        group = [p for p in people if p["gender"] == g]
        if group:
            promo[g] = {"n": len(group), "rate": round(100 * sum(p["history"]["promoted_3y"] for p in group) / len(group), 1)}
    groups = defaultdict(list)
    for p in ranged:
        groups[str(p[dimension])].append(p["compa_ratio"])
    overall = float(np.mean([p["compa_ratio"] for p in ranged])) if ranged else 0
    other = [{"group": k, "n": len(v), "compa": round(float(np.mean(v)), 3), "median": round(float(np.median(v)), 3),
              "vs_all": round(float(np.mean(v)) - overall, 3)} for k, v in groups.items() if len(v) >= MIN_PEERS]
    return {"compa_by_grade": by_grade, "increase_by_rating": increases, "promotion": promo,
            "dimension": dimension, "groups": sorted(other, key=lambda r: r["compa"])}
