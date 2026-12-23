import os
import random
import secrets
from datetime import date, timedelta

from . import analytics, auth, db, merit, paymodel
from . import rules as R

SEED_DATE = date(2026, 12, 1)

COUNTRIES = {
    "India": (650, "INR", 48, 720_000, [("Mumbai", "Maharashtra"), ("Delhi", "Delhi"), ("Bengaluru", "Karnataka")], {"Indian": 1}),
    "United States": (220, "USD", 40, 52_000, [("San Francisco", "California"), ("New York City", "New York"), ("Newark", "New Jersey"), ("Austin", "Texas")], {"American": 8, "Indian": 1, "Mexican": 1}),
    "United Kingdom": (160, "GBP", 37.5, 30_000, [("London", ""), ("Manchester", "")], {"British": 8, "Indian": 1, "Polish": 1}),
    "Germany": (130, "EUR", 40, 36_000, [("Berlin", ""), ("Munich", "")], {"German": 8, "Turkish": 1, "Indian": 1}),
    "UAE": (140, "AED", 45, 100_000, [("Dubai", ""), ("Abu Dhabi", "")], {"Indian": 5, "Emirati": 2, "Filipino": 2, "British": 1}),
    "Saudi Arabia": (100, "SAR", 45, 96_000, [("Riyadh", ""), ("Jeddah", "")], {"Saudi": 4, "Indian": 4, "Egyptian": 2}),
    "France": (110, "EUR", 35, 36_000, [("Paris", ""), ("Lyon", "")], {"French": 8, "Algerian": 1, "Indian": 1}),
    "Netherlands": (70, "EUR", 40, 40_000, [("Amsterdam", ""), ("Rotterdam", "")], {"Dutch": 8, "German": 1, "Indian": 1}),
    "Spain": (80, "EUR", 40, 30_000, [("Madrid", ""), ("Barcelona", "")], {"Spanish": 8, "Colombian": 1, "Indian": 1}),
    "Ireland": (60, "EUR", 39, 42_000, [("Dublin", ""), ("Cork", "")], {"Irish": 7, "Indian": 2, "Brazilian": 1}),
    "Poland": (90, "PLN", 40, 96_000, [("Warsaw", ""), ("Krakow", "")], {"Polish": 9, "Ukrainian": 1}),
}
GRADES = {"G1": (1.0, 30, "Associate"), "G2": (1.4, 27, "Executive"), "G3": (2.0, 20, "Senior Executive"),
          "G4": (2.9, 13, "Manager"), "G5": (4.2, 7, "Senior Manager"), "G6": (6.2, 3, "Director")}
FUNCTIONS = {"Sales": (1.0, "Sales"), "Operations": (0.92, "Operations"), "Technology": (1.14, "Engineering"),
             "Finance": (1.05, "Finance"), "HR": (0.96, "People")}
BUS = ["Consumer Health", "Pharma", "Digital"]
FX = {"INR": 1.0, "USD": 88.0, "GBP": 116.0, "EUR": 102.0, "AED": 24.0, "SAR": 23.5, "PLN": 24.0}
FIRST = {"Female": ["Diya", "Fatima", "Emma", "Anna", "Priya", "Sara", "Mia", "Layla"],
         "Male": ["Aarav", "Omar", "James", "Lukas", "Noah", "Ravi", "Yusuf", "Arjun"]}
LAST = ["Sharma", "Khan", "Smith", "Weber", "Patel", "Brown", "Haddad", "Iyer", "Schmidt", "Jones", "Nair", "Mansour"]


def build_employees(rng):
    people, n = [], 0
    for country, (count, currency, hours, g1, places, nations) in COUNTRIES.items():
        for _ in range(count):
            n += 1
            grade = rng.choices(list(GRADES), weights=[w for _, w, _ in GRADES.values()])[0]
            multiple, _, title = GRADES[grade]
            function = rng.choice(list(FUNCTIONS))
            premium, family = FUNCTIONS[function]
            female_share = max(0.18, {"HR": 0.68, "Technology": 0.3, "Sales": 0.32}.get(function, 0.45) - 0.04 * int(grade[1]))
            gender = "Female" if rng.random() < female_share else "Male"
            location, state = rng.choice(places)
            tenure = min(rng.expovariate(1 / 4.5), 22)
            age = int(min(60, max(22, rng.gauss(24 + int(grade[1]) * 3.5 + tenure * 0.4, 4))))
            rating = rng.choices([1, 2, 3, 4, 5], weights=[2, 10, 55, 25, 8])[0]
            fixed = g1 * multiple * premium * rng.lognormvariate(0, 0.11) * (1 + 0.008 * tenure) * (1 + 0.035 * (rating - 3))
            if gender == "Female":
                fixed *= 0.945
            share = rng.uniform(0.47, 0.72) if country == "India" else rng.uniform(0.92, 1.0) if currency in ("USD", "GBP", "EUR", "PLN") else rng.uniform(0.62, 0.9)
            variable = fixed * (0.05 + 0.025 * int(grade[1]))
            base = fixed * share
            da = 0.0
            people.append({
                "emp_id": f"E{n:05d}", "name": f"{rng.choice(FIRST[gender])} {rng.choice(LAST)}", "country": country,
                "state": state, "location": location, "bu": rng.choices(BUS, weights=[5, 3, 2])[0],
                "function": function, "designation": f"{title} - {family}", "position": f"{family} {title} {grade}",
                "grade": grade, "gender": gender,
                "nationality": rng.choices(list(nations), weights=list(nations.values()))[0],
                "birth_date": (SEED_DATE - timedelta(days=int(age * 365.25) + 40)).isoformat(),
                "hire_date": (SEED_DATE - timedelta(days=int(tenure * 365.25) + 5)).isoformat(),
                "skill_level": "Skilled", "weekly_hours": hours, "currency": currency,
                "base": round(base, -1), "da": da, "allowances": round(fixed - base, -1),
                "variable": round(variable, -1), "rating": rating,
            })
    inject_exceptions(people, rng)
    return people


def inject_exceptions(people, rng):
    def pick(k, **match):
        pool = [p for p in people if p["grade"] == "G1" and all(p[f] == v for f, v in match.items())]
        return rng.sample(pool, min(k, len(pool)))

    def set_pay(p, base, allowances):
        p.update(base=round(base), allowances=round(allowances), variable=0)

    for p in pick(6, country="India", location="Delhi"):
        p["skill_level"] = "Unskilled"
        set_pay(p, 17_200 * 12, 2_000 * 12)
    for p in pick(3, country="United States", state="California"):
        set_pay(p, 16.0 * p["weekly_hours"] * 52, 0)
    for p in pick(3, country="United Kingdom"):
        set_pay(p, 12.30 * p["weekly_hours"] * 52, 0)
    for p in pick(3, country="Germany"):
        set_pay(p, 14.20 * p["weekly_hours"] * 52, 0)
    for p in pick(3, country="UAE"):
        p["nationality"] = "Emirati"
        set_pay(p, 4_000 * 12, 1_500 * 12)
    hourly = lambda rate: lambda p: set_pay(p, rate * p["weekly_hours"] * 52, 0)
    for country, apply in (("France", hourly(12.40)),
                           ("Netherlands", hourly(14.85)),
                           ("Ireland", hourly(14.50)),
                           ("Spain", lambda p: set_pay(p, 16_800, 0)),
                           ("Poland", lambda p: set_pay(p, 4_880 * 12, 0))):
        for p in pick(3, country=country):
            apply(p)
    for i, p in enumerate(pick(6, country="Saudi Arabia")):
        p["nationality"] = "Saudi"
        monthly = 3_600 if i < 2 else 4_600
        set_pay(p, monthly * 0.75 * 12, monthly * 0.25 * 12)


HISTORIC_BUDGET = {"India": 9.0, "United States": 3.5, "United Kingdom": 3.5, "Germany": 3.2, "France": 2.8,
                   "Netherlands": 3.0, "Spain": 2.8, "Ireland": 3.2, "Poland": 6.0, "UAE": 4.0, "Saudi Arabia": 4.0}
YEAR_FACTOR = {2020: 0.35, 2021: 0.9, 2022: 1.2, 2023: 1.15, 2024: 1.0, 2025: 0.95, 2026: 0.95}
RATING_FACTOR = {1: 0.0, 2: 0.45, 3: 0.9, 4: 1.25, 5: 1.6}
LAST_REVISION = date(2026, 4, 1)


def build_history(people, rng):
    history = []
    for p in people:
        hired = date.fromisoformat(p["hire_date"])
        current = (p["base"] or 0) + (p["da"] or 0) + (p["allowances"] or 0)
        grade_idx = int(p["grade"][1])
        first = hired.year + (1 if (hired.month, hired.day) > (1, 1) else 0)
        dates = [date(y, 4, 1) for y in range(first, LAST_REVISION.year + 1) if (date(y, 4, 1) - hired).days >= 90]
        tenure = (SEED_DATE - hired).days / 365.25
        promos = min(grade_idx - 1, sum(rng.random() < 0.4 + 0.1 * ((p["rating"] or 3) - 3) for _ in range(int(tenure // 3))))
        promo_dates = set(rng.sample(dates[1:], min(promos, max(0, len(dates) - 1)))) if len(dates) > 1 else set()
        frozen = set(dates[-rng.choice([2, 3]):]) if dates and rng.random() < 0.05 else set()
        events, grade = [], grade_idx - len(promo_dates)
        for d in dates:
            rating = max(1, min(5, (p["rating"] or 3) + rng.choice([-1, 0, 0, 0, 1])))
            if d in frozen:
                pct = 0.0
                note = "No increase. Performance below threshold" if rating <= 2 else "No increase. Held at top of range"
            else:
                pct = max(0.0, HISTORIC_BUDGET[p["country"]] * YEAR_FACTOR.get(d.year, 1) * RATING_FACTOR[rating] * rng.uniform(0.8, 1.2))
                note = f"Rated {rating}"
            events.append(["Annual revision", d, f"G{grade}", f"G{grade}", pct, note])
            if d in promo_dates:
                events.append(["Promotion", d, f"G{grade}", f"G{grade + 1}", rng.uniform(8, 15), f"Promoted to G{grade + 1}"])
                grade += 1
        if len(dates) >= 2 and rng.random() < 0.09:
            year = rng.choice([d.year for d in dates[:-1]])
            at = next(i for i, e in enumerate(events) if e[1].year > year) if any(e[1].year > year for e in events) else len(events)
            g = events[at - 1][3] if at else f"G{grade}"
            events.insert(at, ["Correction", date(year, 10, 1), g, g, rng.uniform(5, 12),
                               rng.choice(["Market correction", "Internal parity correction", "Retention adjustment"])])
        growth = 1.0
        for e in events:
            growth *= 1 + e[4] / 100
        start = current / growth
        history.append({"emp_id": p["emp_id"], "effective_date": p["hire_date"], "event": "Hire",
                        "grade_from": "", "grade_to": f"G{grade_idx - len(promo_dates)}", "fixed_before": None,
                        "fixed_after": round(start), "pct": None, "note": "Joined"})
        running = start
        for event, d, g_from, g_to, pct, note in events:
            after = running * (1 + pct / 100)
            history.append({"emp_id": p["emp_id"], "effective_date": d.isoformat(), "event": event, "grade_from": g_from,
                            "grade_to": g_to, "fixed_before": round(running), "fixed_after": round(after),
                            "pct": round(pct, 2), "note": note})
            running = after
    return history


UPLOADED_RANGES = ("India", "United Kingdom", "United States")
LEVELS = {"Associate": [2, 1, 1, 1, 1, 1], "Executive": [2, 2, 2, 1, 1, 2], "Senior Executive": [3, 2, 2, 2, 2, 2],
          "Manager": [3, 3, 3, 3, 3, 3], "Senior Manager": [4, 4, 4, 3, 4, 4], "Director": [5, 5, 5, 4, 5, 4]}
LEVEL_OVERRIDES = {"Senior Executive - Engineering": [3, 3, 3, 2, 2, 3], "Manager - People": [3, 2, 2, 2, 3, 3]}
NOT_EVALUATED = {"Associate - Operations", "Executive - Operations", "Senior Executive - Operations", "Director - Finance"}
FACTOR_KEYS = ["knowledge", "problem_solving", "accountability", "scope", "people", "communication"]
DUTIES = {"Sales": "grow revenue in an assigned territory and manage customer relationships",
          "Operations": "run supply, manufacturing and distribution processes safely and on time",
          "Engineering": "design, build and run software and data systems",
          "Finance": "plan, record and control the company's money",
          "People": "hire, develop, reward and support employees"}
SCOPE = {"Associate": "Works on defined tasks under close guidance.", "Executive": "Owns a set of activities and works with some independence.",
         "Senior Executive": "Handles complex work and guides junior colleagues.", "Manager": "Leads a team and owns its results and budget.",
         "Senior Manager": "Leads several teams across locations and shapes plans for the function.", "Director": "Leads the function and sets its strategy."}


def build_roles():
    import json
    out = []
    for title in LEVELS:
        for function, (_, family) in FUNCTIONS.items():
            role = f"{title} - {family}"
            if role in NOT_EVALUATED:
                out.append((role, function, "", "", "{}", None, None))
                continue
            levels = LEVEL_OVERRIDES.get(role, LEVELS[title])
            jd = f"Purpose: {DUTIES[family].capitalize()}. {SCOPE[title]} Reports to the {family} leadership team."
            overview = f"{title} in {function}. Typical background: relevant degree and experience matching the level."
            out.append((role, function, jd, overview, json.dumps(dict(zip(FACTOR_KEYS, levels))), "admin", "2026-11-30 10:00:00"))
    return out


def build_ranges():
    ranges = []
    for country, (_, currency, _, g1, _, _) in COUNTRIES.items():
        if country not in UPLOADED_RANGES:
            continue
        for grade, (multiple, _, _) in GRADES.items():
            for bu, factor in (("*", 1.0), ("Digital", 1.08)):
                mid = g1 * multiple * factor
                ranges.append((country, bu, grade, currency, round(mid * 0.8, -2), round(mid, -2), round(mid * 1.25, -2)))
    return ranges


def seed(password: str | None = None, reset: bool = True):
    generated = not (password or os.environ.get("DEMO_PASSWORD"))
    password = password or os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(9)
    db.init()
    with db.connect() as con:
        if reset:
            for table in ("employees", "pay_ranges", "fx", "users", "sessions", "audit", "comp_history", "cycles", "pools", "proposals", "role_profiles", "awards", "requests"):
                con.execute(f"DELETE FROM {table}")
            con.execute("DELETE FROM sqlite_sequence WHERE name IN ('cycles', 'requests')")
        rng = random.Random(7)
        employees = build_employees(rng)
        db.insert_employees(con, employees)
        db.insert_history(con, build_history(employees, random.Random(11)))
        con.executemany("INSERT OR REPLACE INTO pay_ranges VALUES (?,?,?,?,?,?,?)", build_ranges())
        con.executemany("INSERT OR REPLACE INTO role_profiles VALUES (?,?,?,?,?,?,?)", build_roles())
        con.executemany("INSERT OR REPLACE INTO fx VALUES (?,?)", FX.items())
        for username, role, country, bu, function in USERS:
            con.execute('INSERT OR REPLACE INTO users (username, password_hash, role, country, bu, "function") VALUES (?,?,?,?,?,?)',
                        (username, auth.hash_password(password), role, country, bu, function))
        seed_cycle(con)
    return password, generated


USERS = [("admin", "admin", "", "", ""), ("india.hr", "analyst", "India", "", ""), ("digital.head", "analyst", "", "Digital", ""),
         ("sales.head", "function_head", "", "", "Sales"), ("tech.head", "function_head", "", "", "Technology"),
         ("ops.head", "function_head", "", "", "Operations"), ("finance.head", "function_head", "", "", "Finance"),
         ("hr.head", "function_head", "", "", "HR")]


def _new_cycle(con, name, kind, status, effective, cutoff, budgets, stages, settings):
    import json
    con.execute("INSERT INTO cycles (name, status, effective_date, eligibility_cutoff, matrix, country_budgets, created_by, kind, stages, settings) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)", (name, status, effective, cutoff, json.dumps(merit.DEFAULT_MATRIX), json.dumps(budgets),
                                                 "admin", kind, json.dumps(stages), json.dumps(settings)))
    return merit.load_cycle(con, con.execute("SELECT max(id) FROM cycles").fetchone()[0])


def _propose(con, cycle_id, emp_id, **values):
    cols = ["cycle_id", "emp_id", "merit_pct", "promotion", "promotion_pct", "correction_pct", "comment", "updated_by", "updated_at", "award_pct"]
    row = {"cycle_id": cycle_id, "emp_id": emp_id, "merit_pct": 0, "promotion": 0, "promotion_pct": 0, "correction_pct": 0,
           "comment": "", "updated_by": "seed", "updated_at": merit.now(), "award_pct": 0, **values}
    con.execute(f"INSERT OR REPLACE INTO proposals ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [row[c] for c in cols])


def _apply_awards(con, cycle, people, rng):
    import json
    scales = merit.award_scales(cycle, people)
    for p in people:
        if not merit.eligible(p, cycle):
            continue
        guide = merit.award_guideline(cycle, 96 * cycle["settings"].get("company_factor", 1.0), p["rating"], scales.get((p["country"], p["function"]), 1.0))
        pct = max(0.0, round(guide + rng.choice([-10, -5, 0, 0, 0, 5, 10]), 1)) if guide else 0.0
        target = merit.target(cycle, p)
        amount = round(target * pct / 100)
        vest = merit.vesting(cycle, amount) if cycle["kind"] == "lti" else []
        _propose(con, cycle["id"], p["emp_id"], award_pct=pct)
        con.execute("INSERT OR REPLACE INTO awards VALUES (?,?,?,?,?,?,?,?,?)",
                    (cycle["id"], p["emp_id"], cycle["kind"], cycle["effective_date"], p["currency"], round(target), pct, amount, json.dumps(vest)))
    con.execute("UPDATE pools SET status='approved' WHERE cycle_id=?", (cycle["id"],))


def _request(con, person, kind, pct, effective, reason, by, status="pending", decided_by=None, note=""):
    new_grade = merit.GRADE_ORDER[merit.GRADE_ORDER.index(person["grade"]) + 1] if kind == "Promotion" else None
    con.execute("INSERT INTO requests (emp_id, type, new_grade, pct, effective_date, reason, status, requested_by, requested_at, "
                "decided_by, decided_at, decision_note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (person["emp_id"], kind, new_grade, pct, effective, reason, status, by, "2026-11-20 10:00:00",
                 decided_by, "2026-11-25 09:30:00" if decided_by else None, note))
    if status == "approved":
        factor = 1 + pct / 100
        con.execute("INSERT INTO comp_history VALUES (?,?,?,?,?,?,?,?,?)",
                    (person["emp_id"], effective, "Promotion" if kind == "Promotion" else "Correction", person["grade"], new_grade or person["grade"],
                     round(person["fixed"]), round(person["fixed"] * factor), pct, f"Off-cycle {kind.lower()}. {reason}"))
        con.execute("UPDATE employees SET base=?, da=?, allowances=?, grade=? WHERE emp_id=?",
                    (round(person["base"] * factor), round((person["da"] or 0) * factor), round((person["allowances"] or 0) * factor),
                     new_grade or person["grade"], person["emp_id"]))


def seed_cycle(con):
    models, _, _ = paymodel.get(con)
    ranges, _ = paymodel.merged_ranges(con, models)
    people = analytics.enrich(con.execute("SELECT * FROM employees").fetchall(), ranges, R.load_rules(), SEED_DATE)
    heads = {f: u for u, role, _, _, f in USERS if role == "function_head"}
    rng = random.Random(3)
    full = {c: 100.0 for c in COUNTRIES}

    bonus = _new_cycle(con, "Annual bonus 2025-26", "bonus", "applied", "2026-06-30", "2026-03-31", full,
                       {"propose_by": "2026-05-15", "approve_by": "2026-06-10"},
                       {"company_factor": 1.0, "period_start": "2025-04-01", "period_end": "2026-03-31"})
    merit.allocate(con, bonus, people, heads, "admin")
    _apply_awards(con, bonus, people, rng)
    lti = _new_cycle(con, "Long-term incentive grant 2026", "lti", "applied", "2026-07-01", "2026-03-31", full,
                     {"propose_by": "2026-05-31", "approve_by": "2026-06-20"}, {})
    merit.allocate(con, lti, people, heads, "admin")
    _apply_awards(con, lti, people, rng)

    for p in sorted(people, key=lambda p: p["emp_id"]):
        if p["function"] == "Operations" and p["country"] == "United Kingdom" and (p["rating"] or 0) >= 4 and p["compa_ratio"] and p["compa_ratio"] < 0.95:
            _request(con, p, "Retention", 6.0, "2026-12-01", "Competing offer from a logistics firm. Key person on the Manchester site.",
                     "ops.head", "approved", "admin", "Approved. Retention risk confirmed with the site lead.")
            break
    people = analytics.enrich(con.execute("SELECT * FROM employees").fetchall(), ranges, R.load_rules(), SEED_DATE)
    by_id = {p["emp_id"]: p for p in people}

    cycle = _new_cycle(con, "Annual review 2027", "salary_review", "open", "2027-04-01", "2026-09-30", merit.DEFAULT_BUDGETS,
                       {"propose_by": "2027-01-31", "approve_by": "2027-02-28"}, {})
    merit.allocate(con, cycle, people, heads, "admin")
    for p in people:
        tech = p["function"] == "Technology"
        if not merit.eligible(p, cycle) or not (tech or (p["function"] == "Sales" and p["country"] == "India" and rng.random() < 0.7)):
            continue
        pct = merit.guideline(cycle["matrix"], cycle["country_budgets"][p["country"]], p["rating"], p["compa_ratio"])
        pct = max(0.0, round(pct + rng.choice([-1, -0.5, 0, 0, 0, 0.5, 1]) * (0.6 if p["gender"] == "Female" else 0.3), 1))
        promote = int((p["rating"] or 0) >= 4 and p["grade"] != "G6" and rng.random() < 0.12)
        _propose(con, cycle["id"], p["emp_id"], merit_pct=pct, promotion=promote, promotion_pct=10.0 if promote else 0)
    con.execute("UPDATE pools SET status='submitted' WHERE cycle_id=? AND \"function\"='Technology'", (cycle["id"],))
    con.execute("UPDATE pools SET status='draft' WHERE cycle_id=? AND \"function\"='Sales' AND country='India'", (cycle["id"],))

    nxt = _new_cycle(con, "Annual bonus 2026-27", "bonus", "draft", "2027-06-30", "2027-03-31", full,
                     {"propose_by": "2027-05-15", "approve_by": "2027-06-10"},
                     {"company_factor": 1.0, "period_start": "2026-04-01", "period_end": "2027-03-31"})
    merit.allocate(con, nxt, people, heads, "admin")

    pick = lambda cond: next(p for p in sorted(people, key=lambda p: p["emp_id"]) if cond(p))
    star = pick(lambda p: p["function"] == "Sales" and p["country"] == "India" and p["grade"] == "G2" and (p["rating"] or 0) == 5)
    _request(con, star, "Promotion", 12.0, "2027-01-01", "Has run the Pune territory alone for a year and beat target by 30%.", "sales.head")
    low = pick(lambda p: p["function"] == "Technology" and (p["compa_ratio"] or 1) < 0.85 and (p["rating"] or 0) >= 3)
    _request(con, low, "Market adjustment", 8.0, "2027-01-01", "Paid well below the range for the role. Two recruiters have approached them.", "tech.head")
    from . import compliance as CM
    rules = R.load_rules()["rules"]
    start, end = CM.window("2027-01-01")
    short = pick(lambda p: p["country"] == "Germany" and p["function"] in heads and CM.topup(CM.floors(p, rules, start, end), 2.0)[0] > 0)
    _request(con, short, "Market adjustment", 2.0, "2027-01-01", "Small adjustment to keep pace with the local market.", heads[short["function"]])
    plain = pick(lambda p: p["function"] == "Finance" and (p["rating"] or 0) == 3 and p["grade"] in ("G2", "G3") and p["emp_id"] not in (star["emp_id"],))
    _request(con, plain, "Promotion", 10.0, "2026-12-01", "Asked for a promotion after taking on month-end close.", "finance.head",
             "rejected", "admin", "Not this year. Revisit in the annual review once the role change is formalised.")


if __name__ == "__main__":
    password, generated = seed()
    print("Demo data loaded. Users: " + ", ".join(u[0] for u in USERS))
    print(f"Generated password for every user: {password}" if generated else "Password: the value of DEMO_PASSWORD")
