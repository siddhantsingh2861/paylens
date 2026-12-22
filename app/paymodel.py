import hashlib
import json
import math
from collections import Counter, defaultdict

import numpy as np

from . import roles

_cache = {"key": None, "value": None}


def _fixed(r):
    return (r["base"] or 0) + (r["da"] or 0) + (r["allowances"] or 0)


class CountryModel:
    def __init__(self, country, currency, rows, profiles, fw):
        cfg = fw["model"]
        self.country, self.currency, self.fw = country, currency, fw
        self.functions = [f for f, _ in Counter(r["function"] for r in rows).most_common()]
        self.locations = [l for l, _ in Counter(r["location"] for r in rows).most_common()]
        pts = [roles.employee_points(r, profiles, fw) for r in rows]
        self.estimated = sum(src != "evaluated" for _, src in pts)
        X = np.array([self._x(p, r["function"], r["location"]) for (p, _), r in zip(pts, rows)])
        y = np.log([_fixed(r) for r in rows])
        keep = np.ones(len(y), dtype=bool)
        for _ in range(2):
            beta, *_ = np.linalg.lstsq(X[keep], y[keep], rcond=None)
            resid = y - X @ beta
            sd = float(np.std(resid[keep]))
            new_keep = np.abs(resid) <= cfg["trim_sd"] * sd
            if (new_keep == keep).all():
                break
            keep = new_keep
        self.beta = beta
        fitted = X[keep] @ beta
        ss_res = float(((y[keep] - fitted) ** 2).sum())
        ss_tot = float(((y[keep] - y[keep].mean()) ** 2).sum())
        self.r2 = round(1 - ss_res / ss_tot, 3) if ss_tot else None
        self.sd = round(float(np.std(y[keep] - fitted)), 3)
        self.n, self.used = len(y), int(keep.sum())
        self.outliers = [rows[i]["emp_id"] for i in np.where(~keep)[0]]
        self.mix = X[keep].mean(axis=0)
        self.points = [p for p, _ in pts]

    def _x(self, pts, function, location):
        row = [1.0, math.log(pts)]
        row += [float(function == f) for f in self.functions[1:]]
        row += [float(location == l) for l in self.locations[1:]]
        return row

    def predict(self, pts, function, location):
        return math.exp(float(np.dot(self._x(pts, function, location), self.beta)))

    def structure(self):
        out = {}
        for g in self.fw["grades"]:
            x = self.mix.copy()
            x[1] = math.log(g["mid"])
            mid = math.exp(float(np.dot(x, self.beta)))
            out[g["grade"]] = {"country": self.country, "bu": "*", "grade": g["grade"], "currency": self.currency,
                               "min": round(mid * (1 - g["spread"]), -2), "mid": round(mid, -2),
                               "max": round(mid * (1 + g["spread"]), -2), "source": "model"}
        return out

    def summary(self):
        k = 2 + len(self.functions) - 1
        return {"country": self.country, "currency": self.currency, "n": self.n, "used": self.used,
                "outliers": self.outliers, "r2": self.r2, "sd": self.sd, "estimated_points": self.estimated,
                "elasticity": round(float(self.beta[1]), 2), "per_10pct_points": round(100 * (1.1 ** self.beta[1] - 1), 1),
                "function_premiums": [{"name": self.functions[0], "premium": 0.0, "base": True}] +
                                     [{"name": f, "premium": round(100 * (math.exp(self.beta[2 + i]) - 1), 1)} for i, f in enumerate(self.functions[1:])],
                "location_premiums": [{"name": self.locations[0], "premium": 0.0, "base": True}] +
                                     [{"name": l, "premium": round(100 * (math.exp(self.beta[k + i]) - 1), 1)} for i, l in enumerate(self.locations[1:])]}


def build(rows, profiles, fw):
    by_country = defaultdict(list)
    for r in rows:
        if _fixed(r) > 0:
            by_country[r["country"]].append(r)
    models = {}
    for country, rs in by_country.items():
        if len(rs) >= fw["model"]["min_people"]:
            models[country] = CountryModel(country, rs[0]["currency"], rs, profiles, fw)
    return models


def get(con):
    fw = roles.framework()
    digest = hashlib.sha1()
    for sql in ("SELECT emp_id, country, function, location, grade, designation, base, da, allowances FROM employees ORDER BY emp_id",
                "SELECT role, scores FROM role_profiles ORDER BY role"):
        for row in con.execute(sql):
            digest.update(repr(tuple(row)).encode())
    key = (digest.hexdigest(), json.dumps(fw, sort_keys=True))
    if _cache["key"] != key:
        rows = [dict(r) for r in con.execute("SELECT * FROM employees")]
        profiles = roles.load(con)
        _cache.update(key=key, value=(build(rows, profiles, fw), profiles, fw))
    return _cache["value"]


def merged_ranges(con, models):
    uploaded = {(r["country"], r["bu"], r["grade"]): {**dict(r), "source": "uploaded"} for r in con.execute("SELECT * FROM pay_ranges")}
    modelled = {}
    for m in models.values():
        for g, rng in m.structure().items():
            modelled[(m.country, "*", g)] = rng
    return {**modelled, **uploaded}, modelled


def annotate(person, models, profiles, fw):
    pts, source = roles.employee_points(person, profiles, fw)
    person["role_points"], person["points_source"] = pts, source
    m = models.get(person["country"])
    if m and pts is not None and person["fixed"]:
        model_pay = m.predict(pts, person["function"], person["location"])
        person["model_pay"] = round(model_pay)
        person["model_gap"] = round(100 * (person["fixed"] / model_pay - 1), 1)
        person["model_z"] = round(math.log(person["fixed"] / model_pay) / m.sd, 2) if m.sd else None
        person["model_sd"] = m.sd
    else:
        person["model_pay"], person["model_gap"], person["model_z"], person["model_sd"] = None, None, None, None
