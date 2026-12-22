import csv
import io
import json
import math
import os
import time
import zipfile
from collections import defaultdict
from datetime import date

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import analytics as A
from . import auth, db, importer, merit, paymodel
from . import roles as J
from . import insights as I
from . import rules as R

db.init()
app = FastAPI(title="PayLens", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=db.ROOT / "static"), name="static")

COOKIE = "paylens_session"
_failures = defaultdict(list)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


def current_user(request: Request):
    with db.connect() as con:
        user = auth.user_for(con, request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Sign in first")
    return user


def not_function_head(user=Depends(current_user)):
    if user["role"] == "function_head":
        raise HTTPException(403, "Not available for function heads")
    return user


def admin_only(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admins only")
    return user


def parse_as_of(value: str | None) -> date:
    try:
        return date.fromisoformat(value) if value else date.today()
    except ValueError:
        raise HTTPException(422, "as_of must be YYYY-MM-DD")


FILTERS = ("region", "country", "state", "location", "bu", "function", "grade", "gender", "nationality", "designation", "position")
FACETS = ("region", "country", "state", "location", "bu", "function", "grade")


def scoped_employees(con, user):
    where, params = [], []
    for column in ("country", "bu", "function"):
        if user.get(column):
            where.append(f'"{column}"=?')
            params.append(user[column])
    sql = "SELECT * FROM employees" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY emp_id"
    return con.execute(sql, params).fetchall()


def scoped_ranges(con, user):
    sql, params = "SELECT * FROM pay_ranges WHERE 1=1", []
    if user["country"]:
        sql, params = sql + " AND country=?", params + [user["country"]]
    if user["bu"]:
        sql, params = sql + " AND bu IN ('*', ?)", params + [user["bu"]]
    return con.execute(sql + " ORDER BY country, grade, bu", params).fetchall()


def apply_filters(people, request):
    for key in FILTERS:
        wanted = request.query_params.get(key) if request else None
        if wanted:
            people = [p for p in people if str(p[key]) == wanted]
    return people


def load_people(user, request: Request | None, as_of: date):
    with db.connect() as con:
        rows = scoped_employees(con, user)
        models, profiles, fw = paymodel.get(con)
        ranges, _ = paymodel.merged_ranges(con, models)
        fx = {r["currency"]: r["inr_per_unit"] for r in con.execute("SELECT * FROM fx")}
    people = A.enrich(rows, ranges, R.load_rules(), as_of)
    for p in people:
        paymodel.annotate(p, models, profiles, fw)
    return apply_filters(people, request), fx


def load_full(user, request: Request | None, as_of: date):
    everyone, fx = load_people(user, None, as_of)
    ids = {p["emp_id"] for p in everyone}
    with db.connect() as con:
        rows = [r for r in con.execute("SELECT * FROM comp_history") if r["emp_id"] in ids]
    history = I.history_index(rows)
    ctx = I.build_context(everyone, history, as_of)
    return apply_filters(everyone, request), everyone, fx, history, ctx


def reporting(fx, currency):
    if currency not in fx:
        raise HTTPException(422, "Unknown reporting currency")
    return A.converter(fx, currency)


class Login(BaseModel):
    username: str
    password: str


@app.get("/")
def index():
    return FileResponse(db.ROOT / "static" / "index.html")


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    key = (request.client.host if request.client else "", body.username)
    _failures[key] = [t for t in _failures[key] if t > time.time() - 300]
    if len(_failures[key]) >= 5:
        raise HTTPException(429, "Too many attempts. Wait five minutes.")
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE username=?", (body.username,)).fetchone()
        if not row or not auth.verify_password(body.password, row["password_hash"]):
            _failures[key].append(time.time())
            raise HTTPException(401, "Wrong user name or password")
        token = auth.create_session(con, body.username)
        db.audit(con, body.username, "login")
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax",
                        secure=os.environ.get("COOKIE_SECURE") == "1", max_age=auth.SESSION_SECONDS)
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    with db.connect() as con:
        auth.destroy_session(con, request.cookies.get(COOKIE, ""))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/meta")
def meta(request: Request, user=Depends(current_user)):
    with db.connect() as con:
        fx = [r["currency"] for r in con.execute("SELECT currency FROM fx ORDER BY currency")]
    scoped, _ = load_people(user, None, date.today())
    config = R.load_rules()
    regions = [r for r in config["region_order"] if any(p["region"] == r for p in scoped)]
    with db.connect() as con:
        cycle = con.execute("SELECT id, name, status FROM cycles WHERE status IN ('open','closed') ORDER BY id DESC LIMIT 1").fetchone()
    return {"user": user, "currencies": fx, "dimensions": A.DIMENSIONS, "today": date.today().isoformat(),
            "case_types": I.CASE_TYPES, "cycle": dict(cycle) if cycle else None,
            "filters": {"region": regions, **{k: sorted({str(p[k]) for p in scoped if p[k]}) for k in FACETS[1:]}},
            "facets": {"keys": list(FACETS), "rows": sorted({tuple(str(p[k] or "") for k in FACETS) for p in scoped})}}


@app.get("/api/overview")
def overview(request: Request, currency: str = "INR", as_of: str | None = None, user=Depends(not_function_head)):
    people, fx = load_people(user, request, parse_as_of(as_of))
    return A.overview(people, reporting(fx, currency))


@app.get("/api/explore")
def explore(request: Request, group_by: str = "country", metric: str = "fixed", currency: str = "INR",
            as_of: str | None = None, user=Depends(current_user)):
    groups = group_by.split(",")
    if not 1 <= len(groups) <= 2 or any(g not in A.DIMENSIONS for g in groups) or metric not in A.METRICS:
        raise HTTPException(422, "Unknown group or metric")
    everyone, fx = load_people(user, None, parse_as_of(as_of))
    people = apply_filters(everyone, request)
    return {"rows": A.explore(people, groups, metric, reporting(fx, currency), user["role"] != "admin"),
            "min_group": A.MIN_GROUP, "people": len(people), "all": len(everyone)}


def exception_rows(people):
    for p in people:
        base = {k: p[k] for k in ("emp_id", "name", "country", "location", "bu", "grade", "designation", "currency", "fixed")}
        for f in p["findings"]:
            yield {**base, "type": f["severity"], "issue": f["rule"], "actual": f["actual"], "required": f["required"],
                   "unit": f["unit"], "annual_cost": f["annual_gap"], "source": f["source"], "note": f["note"]}
        if p["status"] in ("below", "above"):
            limit = p["range"]["min" if p["status"] == "below" else "max"]
            yield {**base, "type": "range", "issue": f"{p['status'].title()} pay range", "actual": p["fixed"],
                   "required": limit, "unit": "per year", "annual_cost": p["to_min"], "source": "", "note": ""}


ORDER = {"breach": 0, "warning": 1, "range": 2}


def sort_rows(rows, key, desc, allowed):
    if key not in allowed:
        raise HTTPException(422, "Unknown sort")

    def value(r):
        v = r.get(key)
        return (0, v.lower()) if isinstance(v, str) else (0, v) if v is not None else (1, 0)

    present = sorted((r for r in rows if r.get(key) is not None), key=value, reverse=desc)
    return present + [r for r in rows if r.get(key) is None]


EXCEPTION_SORTS = {"type", "emp_id", "name", "country", "location", "bu", "grade", "designation", "issue", "actual", "required", "annual_cost"}
CASE_SORTS = {"severity", "emp_id", "name", "country", "function", "grade", "type", "category", "cost", "detail"}


@app.get("/api/exceptions")
def exceptions(request: Request, kind: str = "", page: int = 1, sort: str = "", desc: bool = False, as_of: str | None = None,
               user=Depends(not_function_head)):
    everyone, _ = load_people(user, None, parse_as_of(as_of))
    ids = {p["emp_id"] for p in apply_filters(everyone, request)}
    every_row = list(exception_rows(everyone))
    rows = sorted((r for r in every_row if r["emp_id"] in ids and (not kind or r["type"] == kind)),
                  key=lambda r: (ORDER[r["type"]], r["country"], r["emp_id"]))
    if sort == "type":
        rows = sorted(rows, key=lambda r: ORDER[r["type"]], reverse=desc)
    elif sort:
        rows = sort_rows(rows, sort, desc, EXCEPTION_SORTS)
    page = max(1, page)
    return {"total": len(rows), "all": len(every_row), "page": page, "per_page": 50, "rows": rows[(page - 1) * 50: page * 50]}


@app.get("/api/exceptions.csv")
def exceptions_csv(request: Request, kind: str = "", as_of: str | None = None, user=Depends(not_function_head)):
    people, _ = load_people(user, request, parse_as_of(as_of))
    columns = ["type", "emp_id", "name", "country", "location", "bu", "grade", "designation", "issue",
               "actual", "required", "unit", "currency", "annual_cost", "source"]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, columns, extrasaction="ignore")
    writer.writeheader()
    for row in exception_rows(people):
        if not kind or row["type"] == kind:
            writer.writerow({k: importer.csv_safe(v) for k, v in row.items()})
    with db.connect() as con:
        db.audit(con, user["username"], "export", kind or "all exceptions")
    return StreamingResponse(iter([buffer.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=exceptions.csv"})


@app.get("/api/equity")
def equity(request: Request, as_of: str | None = None, dimension: str = "nationality", user=Depends(not_function_head)):
    if dimension not in A.DIMENSIONS:
        raise HTTPException(422, "Unknown dimension")
    people, _, _, _, _ = load_full(user, request, parse_as_of(as_of))
    return {**A.equity(people, R.load_rules()["eu_pay_transparency"]), "extra": I.equity_extra(people, dimension)}


@app.get("/api/rules")
def rules(user=Depends(current_user)):
    return R.load_rules()


@app.post("/api/import/preview")
async def import_preview(file: UploadFile = File(...), user=Depends(admin_only)):
    try:
        headers, rows = importer.read_csv(await file.read(importer.MAX_BYTES + 1))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return {"headers": headers, "rows": len(rows), "mapping": importer.suggest_mapping(headers),
            "fields": [{"name": f, "required": req} for f, (_, req) in db.EMPLOYEE_FIELDS.items()]}


@app.post("/api/import/commit")
async def import_commit(file: UploadFile = File(...), mapping: str = Form(...), mode: str = Form("upsert"),
                        user=Depends(admin_only)):
    if mode not in ("upsert", "replace"):
        raise HTTPException(422, "Unknown import mode")
    try:
        chosen = json.loads(mapping)
        if not isinstance(chosen, dict):
            raise ValueError("Bad column mapping")
        _, rows = importer.read_csv(await file.read(importer.MAX_BYTES + 1))
        with db.connect() as con:
            currencies = {r["currency"] for r in con.execute("SELECT currency FROM fx")}
        good, errors = importer.validate(rows, chosen, currencies)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if mode == "replace" and errors:
        return {"imported": 0, "rejected": len(errors), "errors": errors[:50]}
    with db.connect() as con:
        if mode == "replace":
            con.execute("DELETE FROM employees")
        db.insert_employees(con, good)
        db.audit(con, user["username"], "import", f"{mode}: {len(good)} ok, {len(errors)} rejected")
    return {"imported": len(good), "rejected": len(errors), "errors": errors[:50]}


@app.post("/api/import/ranges")
async def import_ranges(file: UploadFile = File(...), user=Depends(admin_only)):
    try:
        headers, rows = importer.read_csv(await file.read(importer.MAX_BYTES + 1))
        records = []
        for line, r in enumerate(rows, start=2):
            low, mid, high = (float(r[k]) for k in ("min", "mid", "max"))
            if not 0 < low <= mid <= high:
                raise ValueError(f"Line {line}: need 0 < min <= mid <= max")
            records.append((r["country"].strip(), r["bu"].strip() or "*", r["grade"].strip(),
                            r["currency"].strip().upper(), low, mid, high))
    except (KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(422, "Columns needed: country, bu, grade, currency, min, mid, max") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    with db.connect() as con:
        con.executemany("INSERT OR REPLACE INTO pay_ranges VALUES (?,?,?,?,?,?,?)", records)
        db.audit(con, user["username"], "import ranges", str(len(records)))
    return {"imported": len(records)}


@app.post("/api/import/history")
async def import_history(file: UploadFile = File(...), user=Depends(admin_only)):
    try:
        _, rows = importer.read_csv(await file.read(importer.MAX_BYTES + 1))
        records = []
        for line, r in enumerate(rows, start=2):
            date.fromisoformat(r["effective_date"].strip())
            if r["event"].strip() not in ("Hire", "Annual revision", "Promotion", "Correction"):
                raise ValueError(f"Line {line}: event must be Hire, Annual revision, Promotion or Correction")
            num = lambda v: float(v.replace(",", "")) if v and v.strip() else None
            records.append({**{k: (r.get(k) or "").strip() for k in ("emp_id", "effective_date", "event", "grade_from", "grade_to", "note")},
                            "fixed_before": num(r.get("fixed_before")), "fixed_after": num(r["fixed_after"]), "pct": num(r.get("pct"))})
    except KeyError as exc:
        raise HTTPException(422, "Columns needed: " + ", ".join(db.HISTORY_FIELDS)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    with db.connect() as con:
        for emp_id in {r["emp_id"] for r in records}:
            con.execute("DELETE FROM comp_history WHERE emp_id=?", (emp_id,))
        db.insert_history(con, records)
        db.audit(con, user["username"], "import history", str(len(records)))
    return {"imported": len(records)}


@app.get("/api/template.csv")
def template(user=Depends(admin_only)):
    return Response(",".join(db.EMPLOYEE_FIELDS) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=employee_template.csv"})


@app.get("/api/audit")
def audit_log(user=Depends(admin_only)):
    with db.connect() as con:
        total = con.execute("SELECT count(*) FROM audit").fetchone()[0]
        return {"total": total, "rows": [dict(r) for r in con.execute("SELECT * FROM audit ORDER BY rowid DESC LIMIT 100")]}


@app.get("/api/headcount")
def headcount(request: Request, user=Depends(current_user)):
    regions = R.load_rules()["regions"]
    with db.connect() as con:
        rows = [dict(r) for r in scoped_employees(con, user)]
    for r in rows:
        r["region"] = regions.get(r["country"], "Other")
    return {"shown": len(apply_filters(rows, request)), "all": len(rows)}


def _csv(header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow([importer.csv_safe(row[k]) for k in header])
    return buffer.getvalue()


def _base_files(user):
    with db.connect() as con:
        employees = _csv(list(db.EMPLOYEE_FIELDS), scoped_employees(con, user))
        ranges = _csv(["country", "bu", "grade", "currency", "min", "mid", "max"], scoped_ranges(con, user))
        fx = _csv(["currency", "inr_per_unit"], con.execute("SELECT * FROM fx ORDER BY currency"))
        ids = {r["emp_id"] for r in scoped_employees(con, user)}
        history = _csv(db.HISTORY_FIELDS, [r for r in con.execute("SELECT * FROM comp_history ORDER BY emp_id, effective_date") if r["emp_id"] in ids])
        models, _, fw = paymodel.get(con)
        profiles = J.load(con)
        countries = {r["country"] for r in scoped_employees(con, user)}
        modelled = _csv(["country", "bu", "grade", "currency", "min", "mid", "max"],
                        [r for m in models.values() if m.country in countries for r in m.structure().values()])
        role_rows = [{"role": r, "function": v["function"], "jd": v["jd"], "overview": v["overview"],
                      **{f["key"]: v["scores"].get(f["key"], "") for f in fw["factors"]}} for r, v in sorted(profiles.items())]
        roles_csv = _csv(ROLE_COLUMNS(fw), role_rows)
    rules_text = (db.ROOT / "rules" / "statutory.json").read_text()
    return {"modelled_ranges.csv": modelled, "role_profiles.csv": roles_csv, "employees.csv": employees, "pay_history.csv": history, "pay_ranges.csv": ranges, "exchange_rates.csv": fx,
            "statutory_rules.json": rules_text}


DOWNLOADS = {"modelled_ranges.csv": "text/csv", "role_profiles.csv": "text/csv", "employees.csv": "text/csv", "pay_history.csv": "text/csv", "pay_ranges.csv": "text/csv", "exchange_rates.csv": "text/csv",
             "statutory_rules.json": "application/json", "paylens_base_data.zip": "application/zip"}


@app.get("/api/download/{name}")
def download(name: str, user=Depends(not_function_head)):
    if name not in DOWNLOADS:
        raise HTTPException(404, "No such download")
    files = _base_files(user)
    if name.endswith(".zip"):
        scope = f"country={user['country'] or 'all'}, bu={user['bu'] or 'all'}, function={user.get('function') or 'all'}"
        files["README.txt"] = (f"PayLens base data, exported {date.today().isoformat()} by {user['username']} ({scope}).\n"
                               "employees.csv uses the import template columns, so it can be edited and imported again.\n"
                               "Money fields are annual amounts in each employee's own currency.\n")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for filename, text in files.items():
                archive.writestr(filename, text)
        body = buffer.getvalue()
    else:
        body = files[name].encode()
    with db.connect() as con:
        db.audit(con, user["username"], "download", name)
    return Response(body, media_type=DOWNLOADS[name], headers={"Content-Disposition": f"attachment; filename={name}"})


SORTS = {"emp_id", "name", "country", "location", "bu", "function", "grade", "designation", "gender", "fixed", "compa", "peer_pct", "rating",
         "tenure", "cases", "months_since_increase", "model_gap", "role_points"}


@app.get("/api/employees")
def employees(request: Request, q: str = "", sort: str = "emp_id", desc: bool = False, page: int = 1,
              flagged: bool = False, as_of: str | None = None, currency: str = "INR", user=Depends(current_user)):
    if sort not in SORTS:
        raise HTTPException(422, "Unknown sort")
    people, everyone, fx, _, ctx = load_full(user, request, parse_as_of(as_of))
    convert = reporting(fx, currency)
    needle = q.strip().lower()
    if needle:
        people = [p for p in people if needle in p["emp_id"].lower() or needle in p["name"].lower() or needle in p["designation"].lower()]
    rows = [I.directory_row(p, I.cases_for(p, ctx)) for p in people]
    for r in rows:
        r["fixed_reporting"] = convert(r["fixed"], r["currency"])
    if flagged:
        rows = [r for r in rows if r["cases"]]
    rows = sort_rows(rows, "fixed_reporting" if sort == "fixed" else sort, desc, SORTS | {"fixed_reporting"})
    page = max(1, page)
    return {"total": len(rows), "all": len(everyone), "page": page, "per_page": 50, "rows": rows[(page - 1) * 50: page * 50]}


@app.get("/api/employee/{emp_id}")
def employee(emp_id: str, as_of: str | None = None, user=Depends(current_user)):
    when = parse_as_of(as_of)
    _, everyone, _, history, ctx = load_full(user, None, when)
    person = next((p for p in everyone if p["emp_id"] == emp_id), None)
    if not person:
        raise HTTPException(404, "No employee with that ID in your scope")
    data = I.profile(person, everyone, ctx, history.get(emp_id, []), I.cases_for(person, ctx), show_points=True)
    with db.connect() as con:
        cycle = con.execute("SELECT id FROM cycles WHERE status IN ('open','closed') ORDER BY id DESC LIMIT 1").fetchone()
        if cycle:
            c = merit.load_cycle(con, cycle["id"])
            pool = con.execute('SELECT * FROM pools WHERE cycle_id=? AND country=? AND "function"=?',
                               (c["id"], person["country"], person["function"])).fetchone()
            prop = con.execute("SELECT * FROM proposals WHERE cycle_id=? AND emp_id=?", (c["id"], emp_id)).fetchone()
            data["cycle"] = {"name": c["name"], "status": c["status"], "eligible": merit.eligible(person, c),
                             "pool_status": pool["status"] if pool else None,
                             "guideline": merit.guideline(c["matrix"], pool["budget_pct"], person["rating"], person["compa_ratio"]) if pool else None,
                             "proposal": dict(prop) if prop else None}
        db.audit(con, user["username"], "view employee", emp_id)
    return data


def _cases(user, request, as_of, with_all=False):
    people, everyone, fx, _, ctx = load_full(user, request, parse_as_of(as_of))
    every_case = I.all_cases(everyone, ctx)
    ids = {p["emp_id"] for p in people}
    rows = [c for c in every_case if c["emp_id"] in ids]
    return (rows, fx, len(every_case)) if with_all else (rows, fx)


@app.get("/api/cases")
def cases(request: Request, type: str = "", category: str = "", severity: str = "", page: int = 1, sort: str = "", desc: bool = False,
          currency: str = "INR", as_of: str | None = None, user=Depends(current_user)):
    rows, fx, every = _cases(user, request, as_of, with_all=True)
    convert = reporting(fx, currency)
    summary = I.case_summary(rows, convert)
    rows = [c for c in rows if (not type or c["type"] == type) and (not category or c["category"] == category)
            and (not severity or c["severity"] == severity)]
    if sort == "severity":
        rows = sorted(rows, key=lambda c: I.SEVERITY_ORDER[c["severity"]], reverse=desc)
    elif sort == "cost":
        rows = sorted(rows, key=lambda c: convert(c["cost"], c["currency"]), reverse=desc)
    elif sort:
        rows = sort_rows(rows, sort, desc, CASE_SORTS)
    page = max(1, page)
    return {"summary": summary, "total": len(rows), "all": every, "page": page, "per_page": 50, "rows": rows[(page - 1) * 50: page * 50]}


@app.get("/api/cases.csv")
def cases_csv(request: Request, type: str = "", category: str = "", severity: str = "", as_of: str | None = None,
              user=Depends(current_user)):
    rows, _ = _cases(user, request, as_of)
    rows = [c for c in rows if (not type or c["type"] == type) and (not category or c["category"] == category)
            and (not severity or c["severity"] == severity)]
    columns = ["severity", "category", "type", "emp_id", "name", "country", "bu", "function", "grade", "gender", "detail", "cost", "currency"]
    with db.connect() as con:
        db.audit(con, user["username"], "export", "cases")
    return Response(_csv(columns, rows), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=cases.csv"})


@app.get("/api/insights")
def insights(request: Request, as_of: str | None = None, user=Depends(current_user)):
    when = parse_as_of(as_of)
    people, _, _, history, _ = load_full(user, request, when)
    return I.insights(people, {p["emp_id"]: history.get(p["emp_id"], []) for p in people}, when)


def merit_user(user=Depends(current_user)):
    if user["role"] not in ("admin", "function_head"):
        raise HTTPException(403, "Only the rewards team and function heads use merit cycles")
    return user


def _cycle_or_404(con, cycle_id):
    cycle = merit.load_cycle(con, cycle_id)
    if not cycle:
        raise HTTPException(404, "No such cycle")
    return cycle


def _heads(con):
    return {r["function"]: r["username"] for r in con.execute('SELECT username, "function" FROM users WHERE role=\'function_head\'')}


def _proposals(con, cycle_id):
    return {r["emp_id"]: dict(r) for r in con.execute("SELECT * FROM proposals WHERE cycle_id=?", (cycle_id,))}


def _everyone(as_of=None):
    people, _ = load_people({"country": "", "bu": "", "function": ""}, None, as_of or date.today())
    return people


def _pool_summaries(con, cycle, people, proposals, owner=None):
    sql, params = "SELECT * FROM pools WHERE cycle_id=?", [cycle["id"]]
    if owner:
        sql, params = sql + " AND owner=?", params + [owner]
    out = []
    for pool in con.execute(sql + ' ORDER BY "function", country', params):
        pool = dict(pool)
        out.append(merit.summarise(pool, merit.pool_members(pool, people, cycle), proposals))
    return out


@app.get("/api/cycles")
def cycles(user=Depends(merit_user)):
    with db.connect() as con:
        if user["role"] == "admin":
            rows = con.execute("SELECT id, name, status, effective_date, eligibility_cutoff FROM cycles ORDER BY id DESC")
        else:
            rows = con.execute("SELECT DISTINCT c.id, c.name, c.status, c.effective_date, c.eligibility_cutoff FROM cycles c "
                               "JOIN pools p ON p.cycle_id=c.id WHERE p.owner=? ORDER BY c.id DESC", (user["username"],))
        return [dict(r) for r in rows]


class Confirm(BaseModel):
    confirm: str


class NewCycle(BaseModel):
    name: str
    effective_date: str
    eligibility_cutoff: str
    country_budgets: dict | None = None


@app.get("/api/cycles/preview")
def cycle_preview(cutoff: str, currency: str = "INR", user=Depends(admin_only)):
    try:
        date.fromisoformat(cutoff)
    except ValueError:
        raise HTTPException(422, "Cut-off must be YYYY-MM-DD")
    with db.connect() as con:
        fx = {r["currency"]: r["inr_per_unit"] for r in con.execute("SELECT * FROM fx")}
    convert = reporting(fx, currency)
    rows = sorted(merit.eligible_payroll(_everyone(), cutoff).values(), key=lambda r: r["country"])
    for r in rows:
        r["payroll"] = round(r["payroll"])
        r["payroll_reporting"] = round(convert(r["payroll"], r["currency"]))
        r["default_pct"] = merit.DEFAULT_BUDGETS.get(r["country"], merit.DEFAULT_BUDGET)
    return {"currency": currency, "countries": rows}


@app.post("/api/cycles")
def create_cycle(body: NewCycle, user=Depends(admin_only)):
    try:
        date.fromisoformat(body.effective_date), date.fromisoformat(body.eligibility_cutoff)
    except ValueError:
        raise HTTPException(422, "Dates must be YYYY-MM-DD")
    if not body.name.strip():
        raise HTTPException(422, "Give the cycle a name")
    try:
        budgets = {**merit.DEFAULT_BUDGETS, **merit.validate_budgets(body.country_budgets or {})}
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    with db.connect() as con:
        cur = con.execute("INSERT INTO cycles (name, status, effective_date, eligibility_cutoff, matrix, country_budgets, created_by) "
                          "VALUES (?,?,?,?,?,?,?)", (body.name.strip(), "draft", body.effective_date, body.eligibility_cutoff,
                                                     json.dumps(merit.DEFAULT_MATRIX), json.dumps(budgets), user["username"]))
        cycle = merit.load_cycle(con, cur.lastrowid)
        merit.allocate(con, cycle, _everyone(), _heads(con), user["username"])
        db.audit(con, user["username"], "create cycle", body.name)
    return {"id": cycle["id"]}


@app.get("/api/cycles/summary")
def cycles_summary(currency: str = "INR", user=Depends(admin_only)):
    people = _everyone()
    with db.connect() as con:
        fx = {r["currency"]: r["inr_per_unit"] for r in con.execute("SELECT * FROM fx")}
        convert = reporting(fx, currency)
        out = []
        for row in con.execute("SELECT id FROM cycles ORDER BY effective_date DESC, id DESC").fetchall():
            cycle = merit.load_cycle(con, row["id"])
            proposals = _proposals(con, cycle["id"])
            pools = _pool_summaries(con, cycle, people, proposals)
            budget = sum(convert(p["amount"], p["currency"]) for p in pools)
            if cycle["status"] == "applied":
                events = con.execute("SELECT h.*, e.currency FROM comp_history h JOIN employees e USING (emp_id) "
                                     "WHERE h.effective_date=? AND h.note LIKE ? AND h.event != 'Hire'",
                                     (cycle["effective_date"], cycle["name"] + "%")).fetchall()
                spent = sum(convert(e["fixed_after"] - e["fixed_before"], e["currency"]) for e in events)
                payroll = sum(convert(e["fixed_before"], e["currency"]) for e in events if e["event"] == "Annual revision")
                people_raised = len({e["emp_id"] for e in events if (e["pct"] or 0) > 0})
                promotions = sum(e["event"] == "Promotion" for e in events)
            else:
                spent = sum(convert(p["spent"], p["currency"]) for p in pools)
                by_id = {p["emp_id"]: p for p in people}
                payroll = sum(convert(by_id[e]["fixed"], by_id[e]["currency"]) for e in proposals if e in by_id)
                people_raised = sum(1 for pr in proposals.values() if merit.total_pct(pr) > 0)
                promotions = sum(1 for pr in proposals.values() if pr["promotion"])
            out.append({"id": cycle["id"], "name": cycle["name"], "status": cycle["status"],
                        "effective_date": cycle["effective_date"], "eligibility_cutoff": cycle["eligibility_cutoff"],
                        "created_by": cycle["created_by"], "created_at": cycle["created_at"],
                        "eligible": sum(p["headcount"] for p in pools), "pools": len(pools),
                        "approved": sum(p["status"] == "approved" for p in pools),
                        "budget": round(budget), "spent": round(spent), "used_pct": round(100 * spent / budget, 1) if budget else 0,
                        "avg_increase": round(100 * spent / payroll, 2) if payroll else 0,
                        "people_raised": people_raised, "promotions": promotions})
    return {"currency": currency, "cycles": out}


@app.get("/api/cycles/{cycle_id}")
def cycle_detail(cycle_id: int, currency: str = "INR", user=Depends(admin_only)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        proposals = _proposals(con, cycle_id)
        pools = _pool_summaries(con, cycle, people, proposals)
        fx = {r["currency"]: r["inr_per_unit"] for r in con.execute("SELECT * FROM fx")}
        heads = sorted(r["username"] for r in con.execute("SELECT username FROM users WHERE role='function_head'"))
    convert = reporting(fx, currency)
    for p in pools:
        p["amount_reporting"] = round(convert(p["amount"], p["currency"]))
        p["spent_reporting"] = round(convert(p["spent"], p["currency"]))
    by_id = {p["emp_id"]: p for p in people}
    rating_rows = []
    for r in range(1, 6):
        vals = [merit.total_pct(pr) for e, pr in proposals.items() if e in by_id and int(by_id[e]["rating"] or 0) == r]
        if vals:
            rating_rows.append({"rating": r, "n": len(vals), "avg": round(sum(vals) / len(vals), 2)})
    return {"cycle": cycle, "pools": pools, "heads": heads, "checks": merit.checks(cycle, pools, people, proposals),
            "by_rating": rating_rows, "promotions": sum(1 for pr in proposals.values() if pr["promotion"]),
            "totals": {"amount": sum(p["amount_reporting"] for p in pools), "spent": sum(p["spent_reporting"] for p in pools),
                       "pools": len(pools), "by_status": {s: sum(p["status"] == s for p in pools) for s in merit.POOL_STATES}}}


class CycleUpdate(BaseModel):
    name: str | None = None
    status: str | None = None
    matrix: dict | None = None
    country_budgets: dict | None = None
    total_budget: float | None = None
    currency: str = "INR"


@app.put("/api/cycles/{cycle_id}")
def update_cycle(cycle_id: int, body: CycleUpdate, user=Depends(admin_only)):
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        if cycle["status"] == "applied":
            raise HTTPException(409, "This cycle has been applied and can no longer change")
        if body.status and body.status not in ("draft", "open", "closed"):
            raise HTTPException(422, "Status must be draft, open or closed")
        if body.matrix is not None:
            rows = body.matrix.get("rows", {})
            ok = set(rows) == {"1", "2", "3", "4", "5"} and all(
                len(v) == len(merit.DEFAULT_MATRIX["labels"]) and all(isinstance(x, (int, float)) and 0 <= x <= 5 for x in v) for v in rows.values())
            if not ok:
                raise HTTPException(422, "The matrix needs five ratings with a multiplier from 0 to 5 for each compa-ratio band")
            cycle["matrix"]["rows"] = {k: [float(x) for x in v] for k, v in rows.items()}
        if body.country_budgets is not None:
            if not all(isinstance(v, (int, float)) and 0 <= v <= 30 for v in body.country_budgets.values()):
                raise HTTPException(422, "Budgets must be between 0% and 30%")
            cycle["country_budgets"].update({k: float(v) for k, v in body.country_budgets.items()})
            for country, pct in body.country_budgets.items():
                con.execute("UPDATE pools SET budget_pct=? WHERE cycle_id=? AND country=?", (float(pct), cycle_id, country))
        if body.total_budget is not None:
            fx = {r["currency"]: r["inr_per_unit"] for r in con.execute("SELECT * FROM fx")}
            convert = reporting(fx, body.currency)
            pools = [dict(r) for r in con.execute("SELECT * FROM pools WHERE cycle_id=?", (cycle_id,))]
            current = sum(convert(p["amount"], p["currency"]) for p in pools)
            if body.total_budget <= 0 or not current:
                raise HTTPException(422, "Enter a total budget above zero")
            factor = body.total_budget / current
            if any(p["budget_pct"] * factor > 30 for p in pools):
                raise HTTPException(422, "That total would push some budgets above 30% of payroll")
            for p in pools:
                con.execute('UPDATE pools SET budget_pct=? WHERE cycle_id=? AND country=? AND "function"=?',
                            (round(p["budget_pct"] * factor, 4), cycle_id, p["country"], p["function"]))
            cycle["country_budgets"] = {k: round(v * factor, 2) for k, v in cycle["country_budgets"].items()}
        con.execute("UPDATE cycles SET name=?, status=?, matrix=?, country_budgets=? WHERE id=?",
                    ((body.name or cycle["name"]).strip(), body.status or cycle["status"], json.dumps(cycle["matrix"]),
                     json.dumps(cycle["country_budgets"]), cycle_id))
        merit.allocate(con, merit.load_cycle(con, cycle_id), _everyone(), _heads(con), user["username"])
        db.audit(con, user["username"], "update cycle", f"{cycle_id} {body.status or ''}".strip())
    return {"ok": True}


@app.post("/api/cycles/{cycle_id}/delete")
def delete_cycle(cycle_id: int, body: Confirm, user=Depends(admin_only)):
    if body.confirm != "DELETE":
        raise HTTPException(422, "Type DELETE to confirm")
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        for table in ("proposals", "pools"):
            con.execute(f"DELETE FROM {table} WHERE cycle_id=?", (cycle_id,))
        con.execute("DELETE FROM cycles WHERE id=?", (cycle_id,))
        db.audit(con, user["username"], "delete cycle", f"{cycle['name']} ({cycle['status']})")
    return {"deleted": cycle_id}


class PoolUpdate(BaseModel):
    country: str
    function: str
    budget_pct: float | None = None
    owner: str | None = None


@app.put("/api/cycles/{cycle_id}/pools")
def update_pools(cycle_id: int, body: list[PoolUpdate], user=Depends(admin_only)):
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        if cycle["status"] == "applied":
            raise HTTPException(409, "This cycle has been applied and can no longer change")
        heads = {r["username"] for r in con.execute("SELECT username FROM users WHERE role='function_head'")}
        for item in body:
            if item.budget_pct is not None:
                if item.budget_pct is not None and not 0 <= item.budget_pct <= 30:
                    raise HTTPException(422, "Budget must be between 0% and 30%")
                con.execute('UPDATE pools SET budget_pct=? WHERE cycle_id=? AND country=? AND "function"=?',
                            (item.budget_pct, cycle_id, item.country, item.function))
            if item.owner is not None:
                if item.owner and item.owner not in heads:
                    raise HTTPException(422, f"{item.owner} is not a function head")
                con.execute('UPDATE pools SET owner=? WHERE cycle_id=? AND country=? AND "function"=?',
                            (item.owner, cycle_id, item.country, item.function))
        merit.allocate(con, cycle, _everyone(), _heads(con), user["username"])
        db.audit(con, user["username"], "update pools", f"{cycle_id}: {len(body)}")
    return {"ok": True}


def _pool_for(con, cycle_id, country, function, user):
    pool = con.execute('SELECT * FROM pools WHERE cycle_id=? AND country=? AND "function"=?', (cycle_id, country, function)).fetchone()
    if not pool:
        raise HTTPException(404, "No such budget pool")
    if user["role"] != "admin" and pool["owner"] != user["username"]:
        raise HTTPException(403, "This budget belongs to someone else")
    return dict(pool)


@app.get("/api/cycles/{cycle_id}/pools")
def my_pools(cycle_id: int, user=Depends(merit_user)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        pools = _pool_summaries(con, cycle, people, _proposals(con, cycle_id), None if user["role"] == "admin" else user["username"])
    return {"cycle": {k: cycle[k] for k in ("id", "name", "status", "effective_date", "eligibility_cutoff", "matrix")}, "pools": pools}


@app.get("/api/cycles/{cycle_id}/worksheet")
def worksheet(cycle_id: int, country: str, function: str, user=Depends(merit_user)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        pool = _pool_for(con, cycle_id, country, function, user)
        proposals = _proposals(con, cycle_id)
    members = merit.pool_members(pool, people, cycle)
    editable = cycle["status"] == "open" and (pool["status"] in merit.EDITABLE or user["role"] == "admin")
    return {"cycle": {k: cycle[k] for k in ("id", "name", "status", "effective_date", "matrix")},
            "pool": merit.summarise(pool, members, proposals), "editable": editable,
            "rows": merit.worksheet_rows(pool, members, proposals, cycle)}


class ProposalRow(BaseModel):
    emp_id: str
    merit_pct: float = 0
    promotion: bool = False
    promotion_pct: float = 0
    correction_pct: float = 0
    comment: str = ""


class ProposalSave(BaseModel):
    country: str
    function: str
    rows: list[ProposalRow]


@app.put("/api/cycles/{cycle_id}/proposals")
def save_proposals(cycle_id: int, body: ProposalSave, user=Depends(merit_user)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        pool = _pool_for(con, cycle_id, body.country, body.function, user)
        if cycle["status"] != "open":
            raise HTTPException(409, "The cycle is not open for changes")
        if pool["status"] not in merit.EDITABLE and user["role"] != "admin":
            raise HTTPException(409, "This budget has been submitted. Ask the rewards team to return it for changes")
        members = {m["emp_id"]: m for m in merit.pool_members(pool, people, cycle)}
        for row in body.rows:
            if row.emp_id not in members:
                raise HTTPException(422, f"{row.emp_id} is not in this budget")
            for field, limit in merit.LIMITS.items():
                if not 0 <= getattr(row, field) <= limit:
                    raise HTTPException(422, f"{row.emp_id}: {field.replace('_', ' ')} must be between 0 and {limit:g}%")
            if row.promotion and not members[row.emp_id]["grade"] in merit.GRADE_ORDER[:-1]:
                raise HTTPException(422, f"{row.emp_id} is already in the top grade")
            con.execute("INSERT OR REPLACE INTO proposals VALUES (?,?,?,?,?,?,?,?,?)",
                        (cycle_id, row.emp_id, round(row.merit_pct, 2), int(row.promotion), round(row.promotion_pct if row.promotion else 0, 2),
                         round(row.correction_pct, 2), row.comment[:300], user["username"], merit.now()))
        if pool["status"] in ("not_started", "returned"):
            con.execute('UPDATE pools SET status=\'draft\' WHERE cycle_id=? AND country=? AND "function"=?', (cycle_id, body.country, body.function))
        db.audit(con, user["username"], "save proposals", f"{body.function} {body.country}: {len(body.rows)}")
    return {"saved": len(body.rows)}


class PoolAction(BaseModel):
    country: str
    function: str
    action: str
    note: str = ""


@app.post("/api/cycles/{cycle_id}/pools/action")
def pool_action(cycle_id: int, body: PoolAction, user=Depends(merit_user)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        pool = _pool_for(con, cycle_id, body.country, body.function, user)
        summary = merit.summarise(pool, merit.pool_members(pool, people, cycle), _proposals(con, cycle_id))
        moves = {"submit": (merit.EDITABLE, "submitted", ("admin", "function_head")),
                 "approve": (("submitted",), "approved", ("admin",)),
                 "return": (("submitted", "approved"), "returned", ("admin",))}
        if body.action not in moves:
            raise HTTPException(422, "Action must be submit, approve or return")
        allowed_from, to, roles = moves[body.action]
        if user["role"] not in roles:
            raise HTTPException(403, "Only the rewards team can do that")
        if cycle["status"] != "open":
            raise HTTPException(409, "The cycle is not open")
        if pool["status"] not in allowed_from:
            raise HTTPException(409, f"This budget is {pool['status'].replace('_', ' ')}")
        if body.action == "submit" and summary["spent"] > pool["amount"] * 1.0001:
            raise HTTPException(409, f"Proposals use {summary['used_pct']}% of the budget. Bring them within 100% before submitting")
        con.execute('UPDATE pools SET status=?, note=? WHERE cycle_id=? AND country=? AND "function"=?',
                    (to, body.note[:300], cycle_id, body.country, body.function))
        db.audit(con, user["username"], f"{body.action} budget", f"{body.function} {body.country}")
    return {"status": to}


@app.post("/api/cycles/{cycle_id}/apply")
def apply_cycle(cycle_id: int, body: Confirm, user=Depends(admin_only)):
    if body.confirm != "APPLY":
        raise HTTPException(422, "Type APPLY to confirm")
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        if cycle["status"] != "closed":
            raise HTTPException(409, "Close the cycle before applying it")
        pools = [dict(r) for r in con.execute("SELECT * FROM pools WHERE cycle_id=?", (cycle_id,))]
        count = merit.apply(con, cycle, pools, people, _proposals(con, cycle_id), user["username"])
        db.audit(con, user["username"], "apply cycle", f"{cycle['name']}: {count} people")
    return {"applied": count}


def ROLE_COLUMNS(fw):
    return ["role", "function", "jd", "overview"] + [f["key"] for f in fw["factors"]]


def analyst_or_admin(user=Depends(current_user)):
    if user["role"] not in ("admin", "analyst"):
        raise HTTPException(403, "Not available for this role")
    return user


@app.get("/api/roles")
def role_list(user=Depends(not_function_head)):
    with db.connect() as con:
        people = [dict(r) for r in scoped_employees(con, user)]
        profiles = J.load(con)
    fw = J.framework()
    rows = J.catalogue(people, profiles, fw)
    return {"framework": fw, "rows": rows, "evaluated": sum(r["status"] == "evaluated" for r in rows),
            "headcount_covered": sum(r["headcount"] for r in rows if r["status"] == "evaluated"),
            "headcount": sum(r["headcount"] for r in rows), "can_edit": user["role"] == "admin"}


@app.get("/api/roles/template.csv")
def role_template(user=Depends(admin_only)):
    fw = J.framework()
    return Response(",".join(ROLE_COLUMNS(fw)) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=role_profiles_template.csv"})


@app.get("/api/role")
def role_detail(name: str, as_of: str | None = None, user=Depends(not_function_head)):
    people, _ = load_people(user, None, parse_as_of(as_of))
    members = [p for p in people if p["designation"] == name]
    if not members:
        raise HTTPException(404, "No one in your scope holds this role")
    with db.connect() as con:
        profile = J.load(con).get(name, {"role": name, "function": members[0]["function"], "jd": "", "overview": "", "scores": {}})
    fw = J.framework()
    pts = J.points(profile.get("scores") or {}, fw)
    by = defaultdict(lambda: {"n": 0, "fixed": []})
    for p in members:
        b = by[(p["country"], p["grade"], p["currency"])]
        b["n"] += 1
        b["fixed"].append(p["fixed"])
    spread = [{"country": c, "grade": g, "currency": cur, "n": v["n"],
               "median": float(sorted(v["fixed"])[len(v["fixed"]) // 2]) if v["n"] >= 3 else None,
               "model_pay": next((p["model_pay"] for p in members if p["country"] == c and p["grade"] == g), None) if pts is not None else None}
              for (c, g, cur), v in sorted(by.items())]
    return {"profile": profile, "framework": fw, "points": pts, "suggested_grade": J.grade_for(pts, fw),
            "grades": sorted({p["grade"] for p in members}), "headcount": len(members), "spread": spread,
            "can_edit": user["role"] == "admin"}


class RoleUpdate(BaseModel):
    function: str = ""
    jd: str = ""
    overview: str = ""
    scores: dict[str, int] = {}


def _clean_scores(scores, fw):
    out = {}
    for f in fw["factors"]:
        level = scores.get(f["key"])
        if level in (None, "", 0):
            continue
        level = int(level)
        if not 1 <= level <= len(f["points"]):
            raise ValueError(f"{f['name']} must be a level from 1 to {len(f['points'])}")
        out[f["key"]] = level
    return out


@app.put("/api/role")
def role_update(name: str, body: RoleUpdate, user=Depends(admin_only)):
    fw = J.framework()
    if len(body.jd) > 8000 or len(body.overview) > 4000 or not name.strip():
        raise HTTPException(422, "Text is too long")
    try:
        scores = _clean_scores(body.scores, fw)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO role_profiles VALUES (?,?,?,?,?,?,datetime('now'))",
                    (name, body.function, body.jd.strip(), body.overview.strip(), json.dumps(scores), user["username"]))
        db.audit(con, user["username"], "evaluate role", name)
    pts = J.points(scores, fw)
    return {"points": pts, "suggested_grade": J.grade_for(pts, fw)}


@app.post("/api/import/roles")
async def import_roles(file: UploadFile = File(...), user=Depends(admin_only)):
    fw = J.framework()
    try:
        headers, rows = importer.read_csv(await file.read(importer.MAX_BYTES + 1))
        if "role" not in headers:
            raise KeyError("role")
        records = []
        for line, r in enumerate(rows, start=2):
            role = (r.get("role") or "").strip()
            if not role:
                raise ValueError(f"Line {line}: role is empty")
            try:
                scores = _clean_scores({f["key"]: int(r[f["key"]]) for f in fw["factors"] if (r.get(f["key"]) or "").strip()}, fw)
            except ValueError as exc:
                raise ValueError(f"Line {line}: {exc}")
            records.append((role, (r.get("function") or "").strip(), (r.get("jd") or "").strip(), (r.get("overview") or "").strip(),
                            json.dumps(scores), user["username"]))
    except KeyError as exc:
        raise HTTPException(422, "Columns needed: " + ", ".join(ROLE_COLUMNS(fw))) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    with db.connect() as con:
        con.executemany("INSERT OR REPLACE INTO role_profiles VALUES (?,?,?,?,?,?,datetime('now'))", records)
        db.audit(con, user["username"], "import roles", str(len(records)))
    return {"imported": len(records)}


@app.get("/api/paymodel")
def pay_model(country: str = "", as_of: str | None = None, user=Depends(analyst_or_admin)):
    people, _ = load_people(user, None, parse_as_of(as_of))
    countries = sorted({p["country"] for p in people})
    with db.connect() as con:
        models, _, fw = paymodel.get(con)
        uploaded = {(r["country"], r["grade"]): dict(r) for r in con.execute("SELECT * FROM pay_ranges WHERE bu='*'")}
    gap_limit = fw["model"]["disagreement_pct"]
    summaries = []
    for c in countries:
        m = models.get(c)
        if not m:
            summaries.append({"country": c, "n": sum(p["country"] == c for p in people), "fitted": False})
            continue
        s = m.summary()
        gaps = [abs(uploaded[(c, g)]["mid"] / r["mid"] - 1) * 100 for g, r in m.structure().items() if (c, g) in uploaded]
        s.update(fitted=True, ranges="uploaded" if gaps else "modelled", disagreements=sum(g > gap_limit for g in gaps),
                 warnings=[w for w, bad in (("Fewer than 30 people", m.n < 30), ("Weak fit (R² below 0.6)", (m.r2 or 0) < 0.6),
                                            ("Role worth estimated from grade for over a quarter of people", m.estimated > 0.25 * m.n)) if bad])
        s.pop("outliers")
        s["outliers"] = len(m.outliers)
        summaries.append(s)
    sizes = {c: sum(p["country"] == c for p in people) for c in countries}
    country = country if country in countries else (max(countries, key=lambda c: sizes[c]) if countries else "")
    detail = None
    m = models.get(country)
    if m:
        structure = []
        for g, r in m.structure().items():
            u = uploaded.get((country, g))
            structure.append({"grade": g, "currency": m.currency, "points": J.grade_mid(g, fw), "model": r,
                              "uploaded": {k: u[k] for k in ("min", "mid", "max")} if u else None,
                              "gap": round(100 * (u["mid"] / r["mid"] - 1), 1) if u else None,
                              "people": sum(p["country"] == country and p["grade"] == g for p in people)})
        lo, hi = 80, fw["grades"][-1]["mid"] + 140
        mix = m.mix.copy()
        line = []
        for pts in range(lo, hi + 1, 20):
            mix[1] = math.log(pts)
            line.append({"points": pts, "pay": round(float(math.exp(mix @ m.beta)))})
        dots = [{"points": p["role_points"], "fixed": p["fixed"], "grade": p["grade"], "function": p["function"],
                 "evaluated": p["points_source"] == "evaluated", "z": p.get("model_z"),
                 "emp_id": p["emp_id"] if user["role"] == "admin" else None}
                for p in people if p["country"] == country and p["role_points"] is not None]
        detail = {"country": country, "currency": m.currency, "summary": next(s for s in summaries if s["country"] == country),
                  "structure": structure, "line": line, "dots": dots, "grades": fw["grades"], "gap_limit": gap_limit}
    return {"countries": summaries, "country": country, "detail": detail}


@app.get("/api/readiness")
def readiness(user=Depends(admin_only)):
    as_of = date.today()
    people, everyone, fx, history, ctx = load_full(user, None, as_of)
    with db.connect() as con:
        models, profiles, fw = paymodel.get(con)
        uploaded_countries = {r["country"] for r in con.execute("SELECT DISTINCT country FROM pay_ranges")}
        history_ids = {r["emp_id"] for r in con.execute("SELECT DISTINCT emp_id FROM comp_history")}
    n = len(people)
    items = []

    def item(area, title, status, detail, action=None, rows=None):
        items.append({"area": area, "title": title, "status": status, "detail": detail, "action": action, "rows": rows or []})

    countries = sorted({p["country"] for p in people})
    item("Employee data", "Employee records", "done" if n else "missing",
         f"{n:,} people in {len(countries)} countries." if n else "Upload the employee file first.", ["Upload data", "#/data"])
    if not n:
        return {"items": items, "score": 0}
    optional = {"rating": "Performance rating", "birth_date": "Date of birth", "nationality": "Nationality", "location": "Location",
                "state": "State or province", "weekly_hours": "Weekly hours", "skill_level": "Skill level", "gender": "Gender"}
    gaps = []
    for field, label in optional.items():
        filled = sum(p.get(field) not in (None, "") for p in people)
        if filled < n:
            gaps.append({"label": label, "value": f"{100 * filled / n:.0f}% filled, {n - filled:,} missing"})
    item("Employee data", "Optional fields", "done" if not gaps else "attention",
         "All optional fields are filled." if not gaps else "Some analysis needs these fields. Equity needs gender, minimum wage checks need state, hours and skill level.",
         ["Upload data", "#/data"], gaps)
    covered = sum(p["emp_id"] in history_ids for p in people)
    item("Employee data", "Pay history", "done" if covered >= 0.95 * n else "attention",
         f"{covered:,} of {n:,} people have pay history. Growth, time in grade and increase cases need it.", ["Upload history", "#/data"])
    evaluated = [r for r in J.catalogue(people, profiles, fw)]
    done_roles = [r for r in evaluated if r["status"] == "evaluated"]
    pending = sorted([r for r in evaluated if r["missing"]], key=lambda r: -r["headcount"])
    head_done = sum(r["headcount"] for r in done_roles)
    item("Roles", "Role worth", "done" if len(done_roles) == len(evaluated) else "attention" if done_roles else "missing",
         f"{len(done_roles)} of {len(evaluated)} roles scored, covering {100 * head_done / n:.0f}% of people. Unscored roles use the midpoint of their grade, which assumes the grade is right.",
         ["Score roles", "#/roles"], [{"label": r["role"], "value": "Needs " + ", ".join(r["missing"]).lower(), "people": r["headcount"], "link": "#/role/" + r["role"]} for r in pending[:8]])
    mismatched = [r for r in done_roles if r["mismatch"]]
    item("Roles", "Grades that match role worth", "done" if not mismatched else "attention",
         "Every scored role sits in the grade its points suggest." if not mismatched else
         f"{len(mismatched)} scored roles sit in a different grade from the one their points suggest. Review the grade or the scores.",
         ["Review roles", "#/roles"], [{"label": r["role"], "value": f"{', '.join(r['grades'])} now, points suggest {r['suggested_grade']}", "link": "#/role/" + r["role"]} for r in mismatched])
    model_rows, weak = [], 0
    for c in countries:
        m = models.get(c)
        if not m:
            model_rows.append({"label": c, "value": f"Not fitted: needs {fw['model']['min_people']} people"})
            weak += 1
            continue
        issues = [w for w, bad in (("few people", m.n < 30), ("weak fit", (m.r2 or 0) < 0.6)) if bad]
        weak += bool(issues)
        model_rows.append({"label": c, "value": f"R² {m.r2:.2f} on {m.n} people" + (f": {', '.join(issues)}" if issues else "")})
    item("Pay model", "Pay line per country", "done" if not weak else "attention",
         "PayLens fits log fixed pay on role points, function and location for each country. R² is the share of pay differences the line explains.",
         ["Open pay model", "#/paymodel"], model_rows)
    range_rows = [{"label": c, "value": "Uploaded" if c in uploaded_countries else "Modelled" if c in models else "None"} for c in countries]
    no_range = [r for r in range_rows if r["value"] == "None"]
    item("Pay ranges", "A range for every country", "done" if not no_range else "missing",
         "Uploaded ranges are your policy and are always used. Where none are uploaded, PayLens uses the modelled range so compa-ratios still work.",
         ["Upload ranges", "#/data"], range_rows)
    limit = fw["model"]["disagreement_pct"]
    with db.connect() as con:
        up = {(r["country"], r["grade"]): r["mid"] for r in con.execute("SELECT country, grade, mid FROM pay_ranges WHERE bu='*'")}
    disagree = []
    for c in countries:
        m = models.get(c)
        if not m:
            continue
        for g, r in m.structure().items():
            if (c, g) in up and abs(up[(c, g)] / r["mid"] - 1) * 100 > limit:
                disagree.append({"label": f"{c} {g}", "value": f"Uploaded mid {100 * (up[(c, g)] / r['mid'] - 1):+.0f}% vs pay line"})
    item("Pay ranges", "Uploaded ranges vs the pay line", "done" if not disagree else "attention",
         f"Uploaded midpoints within {limit}% of what you actually pay." if not disagree else
         f"{len(disagree)} uploaded midpoints differ from actual pay by more than {limit}%. The range may be out of date or the grade may hold mixed roles.",
         ["Open pay model", "#/paymodel"], disagree)
    unchecked = defaultdict(int)
    for p in people:
        if not p["min_checked"]:
            unchecked[p["country"]] += 1
    item("Compliance", "Statutory minimum rules", "done" if not unchecked else "attention",
         "Every person is covered by a minimum pay rule." if not unchecked else
         f"{sum(unchecked.values()):,} people have no minimum pay rule that applies to them, so they show as not checked.",
         ["View rules", "#/rules"], [{"label": c, "value": f"{k:,} people not checked"} for c, k in sorted(unchecked.items())])
    currencies = sorted({p["currency"] for p in people} - set(fx))
    item("Compliance", "Exchange rates", "done" if not currencies else "missing",
         "Every currency has a rate to INR." if not currencies else f"No rate for {', '.join(currencies)}.", ["Upload data", "#/data"])
    small = sum(len(ctx["groups"].get(I.peer_key(p), [])) < I.MIN_PEERS for p in people)
    item("Analysis", "Peer groups big enough to compare", "done" if small < 0.1 * n else "attention",
         f"{small:,} people ({100 * small / n:.0f}%) have fewer than {I.MIN_PEERS} peers in the same country, grade and function. PayLens widens to country and grade for them.")
    score = round(100 * sum(i["status"] == "done" for i in items) / len(items))
    return {"items": items, "score": score}
