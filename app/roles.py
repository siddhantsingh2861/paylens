import json
from collections import defaultdict

from .db import ROOT


def framework():
    return json.loads((ROOT / "rules" / "job_evaluation.json").read_text())


def points(scores, fw):
    total = 0
    for f in fw["factors"]:
        level = scores.get(f["key"])
        if not isinstance(level, int) or not 1 <= level <= len(f["points"]):
            return None
        total += f["points"][level - 1]
    return total


def grade_for(pts, fw):
    if pts is None:
        return None
    for g in fw["grades"]:
        if g["min"] <= pts <= g["max"]:
            return g["grade"]
    return fw["grades"][-1]["grade"]


def grade_mid(grade, fw):
    return next((g["mid"] for g in fw["grades"] if g["grade"] == grade), None)


def load(con):
    out = {}
    for r in con.execute("SELECT * FROM role_profiles"):
        row = dict(r)
        row["scores"] = json.loads(row["scores"] or "{}")
        out[row["role"]] = row
    return out


def catalogue(people, profiles, fw):
    by_role = defaultdict(list)
    for p in people:
        by_role[p["designation"]].append(p)
    rows = []
    for role, members in by_role.items():
        prof = profiles.get(role, {})
        pts = points(prof.get("scores") or {}, fw)
        grades = sorted({m["grade"] for m in members})
        suggested = grade_for(pts, fw)
        missing = [label for label, ok in (("Job description", bool((prof.get("jd") or "").strip())),
                                           ("Profile overview", bool((prof.get("overview") or "").strip())),
                                           ("Role worth", pts is not None)) if not ok]
        rows.append({"role": role, "function": members[0]["function"], "headcount": len(members),
                     "countries": sorted({m["country"] for m in members}), "grades": grades,
                     "points": pts, "suggested_grade": suggested,
                     "mismatch": bool(suggested) and grades != [suggested],
                     "missing": missing, "status": "evaluated" if pts is not None else "missing",
                     "evaluated_by": prof.get("evaluated_by"), "updated_at": prof.get("updated_at")})
    return sorted(rows, key=lambda r: (r["function"], r["grades"][0] if r["grades"] else "", r["role"]))


def employee_points(person, profiles, fw):
    pts = points((profiles.get(person["designation"]) or {}).get("scores") or {}, fw)
    if pts is not None:
        return pts, "evaluated"
    return grade_mid(person["grade"], fw), "estimated from grade"
