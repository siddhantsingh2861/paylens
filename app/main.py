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
from . import compliance as C
from . import roles as J
from . import insights as I
from . import rules as R

db.init()
app = FastAPI(title="PayFair", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=db.ROOT / "static"), name="static")

COOKIE = "payfair_session"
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
             "statutory_rules.json": "application/json", "payfair_base_data.zip": "application/zip"}


@app.get("/api/download/{name}")
def download(name: str, user=Depends(not_function_head)):
    if name not in DOWNLOADS:
        raise HTTPException(404, "No such download")
    files = _base_files(user)
    if name.endswith(".zip"):
        scope = f"country={user['country'] or 'all'}, bu={user['bu'] or 'all'}, function={user.get('function') or 'all'}"
        files["README.txt"] = (f"PayFair base data, exported {date.today().isoformat()} by {user['username']} ({scope}).\n"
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
        cycle = con.execute("SELECT id FROM cycles WHERE status IN ('open','closed') AND kind='salary_review' ORDER BY id DESC LIMIT 1").fetchone()
        if cycle:
            c = merit.load_cycle(con, cycle["id"])
            pool = con.execute('SELECT * FROM pools WHERE cycle_id=? AND country=? AND "function"=?',
                               (c["id"], person["country"], person["function"])).fetchone()
            prop = con.execute("SELECT * FROM proposals WHERE cycle_id=? AND emp_id=?", (c["id"], emp_id)).fetchone()
            data["cycle"] = {"name": c["name"], "status": c["status"], "eligible": merit.eligible(person, c),
                             "pool_status": pool["status"] if pool else None,
                             "guideline": merit.guideline(c["matrix"], pool["budget_pct"], person["rating"], person["compa_ratio"]) if pool else None,
                             "proposal": dict(prop) if prop else None}
        data["awards"] = [{**dict(r), "vesting": json.loads(r["vesting"] or "[]"), "kind_label": merit.KINDS.get(r["kind"], r["kind"])}
                          for r in con.execute("SELECT a.*, c.name AS cycle FROM awards a JOIN cycles c ON c.id=a.cycle_id "
                                               "WHERE a.emp_id=? ORDER BY a.effective_date DESC", (emp_id,))]
        data["requests"] = [dict(r) for r in con.execute("SELECT * FROM requests WHERE emp_id=? ORDER BY id DESC", (emp_id,))]
        data["can_request"] = user["role"] in ("admin", "function_head")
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
        out.append(merit.summarise(pool, merit.pool_members(pool, people, cycle), proposals, cycle))
    return out


def _fx(con):
    return {r["currency"]: r["inr_per_unit"] for r in con.execute("SELECT * FROM fx")}


def _statutory(cycle, pools, people, proposals, fx):
    if cycle["kind"] != "salary_review":
        return None
    rules = R.load_rules()
    result = merit.statutory(cycle, pools, people, proposals, rules["rules"], rules["eu_pay_transparency"])
    to_inr = reporting(fx, "INR")
    result["total_inr"] = round(sum(to_inr(i["topup"], i["currency"]) for i in result["items"]))
    result["people"] = len(result["items"])
    result.update(merit.compliance_state(cycle, result["total_inr"], result["people"]))
    by_country = defaultdict(lambda: {"people": 0, "topup": 0.0, "currency": ""})
    for i in result["items"]:
        row = by_country[i["country"]]
        row["people"] += 1
        row["topup"] += i["topup"]
        row["currency"] = i["currency"]
    result["by_country"] = [{"country": k, **v, "topup": round(v["topup"]), "topup_inr": round(to_inr(v["topup"], v["currency"]))}
                            for k, v in sorted(by_country.items())]
    return result


def _unfunded(stat, keys):
    if not stat or stat["state"] in ("none", "approved"):
        return []
    return [i for i in stat["items"] if (i["country"], i["function"]) in keys]


def _cycle_brief(cycle):
    return {k: cycle[k] for k in ("id", "name", "kind", "status", "effective_date", "eligibility_cutoff", "stages")} | {
        "kind_label": merit.KINDS[cycle["kind"]], "stage": merit.stage(cycle)}


@app.get("/api/cycles")
def cycles(user=Depends(merit_user)):
    with db.connect() as con:
        if user["role"] == "admin":
            ids = [r["id"] for r in con.execute("SELECT id FROM cycles ORDER BY id DESC")]
        else:
            ids = [r["id"] for r in con.execute("SELECT DISTINCT c.id FROM cycles c JOIN pools p ON p.cycle_id=c.id "
                                                "WHERE p.owner=? AND c.status != 'draft' ORDER BY c.id DESC", (user["username"],))]
        return [_cycle_brief(merit.load_cycle(con, i)) for i in ids]


class Confirm(BaseModel):
    confirm: str


class NewCycle(BaseModel):
    name: str
    effective_date: str
    eligibility_cutoff: str
    kind: str = "salary_review"
    country_budgets: dict | None = None
    stages: dict | None = None
    settings: dict | None = None


def _check_dates(values):
    for v in values:
        if v:
            try:
                date.fromisoformat(v)
            except ValueError:
                raise HTTPException(422, "Dates must be YYYY-MM-DD")


def _clean_settings(kind, settings):
    base = {**merit.DEFAULT_SETTINGS[kind]}
    s = settings or {}
    if kind == "bonus":
        factor = s.get("company_factor", base["company_factor"])
        if not isinstance(factor, (int, float)) or not 0 <= factor <= 2:
            raise HTTPException(422, "Company factor must be between 0 and 2")
        _check_dates([s.get("period_start"), s.get("period_end")])
        base.update(company_factor=round(float(factor), 3), period_start=s.get("period_start", ""), period_end=s.get("period_end", ""))
    if kind == "lti":
        grades = s.get("grades", base["grades"])
        if not isinstance(grades, dict) or not grades or not all(g in merit.GRADE_ORDER and isinstance(v, (int, float)) and 0 < v <= 200 for g, v in grades.items()):
            raise HTTPException(422, "Give each eligible grade a target between 0% and 200% of fixed pay")
        years = s.get("vesting_years", base["vesting_years"])
        if not isinstance(years, int) or not 1 <= years <= 6:
            raise HTTPException(422, "Vesting must be 1 to 6 years")
        base.update(grades={g: float(v) for g, v in grades.items()}, vesting_years=years)
    if kind in merit.AWARD_KINDS and "rating_factors" in s:
        rf = s["rating_factors"]
        if set(rf) != {"1", "2", "3", "4", "5"} or not all(isinstance(v, (int, float)) and 0 <= v <= 3 for v in rf.values()):
            raise HTTPException(422, "Rating factors need a value from 0 to 3 for ratings 1 to 5")
        base["rating_factors"] = {k: float(v) for k, v in rf.items()}
    return base


@app.get("/api/cycles/preview")
def cycle_preview(cutoff: str, currency: str = "INR", kind: str = "salary_review", company_factor: float = 1.0,
                  user=Depends(admin_only)):
    if kind not in merit.KINDS:
        raise HTTPException(422, "Unknown cycle type")
    _check_dates([cutoff])
    with db.connect() as con:
        fx = _fx(con)
    convert = reporting(fx, currency)
    settings = {"company_factor": company_factor} if kind == "bonus" else {}
    cycle = {"kind": kind, "settings": {**merit.DEFAULT_SETTINGS[kind], **settings}}
    rows = sorted(merit.eligible_payroll(_everyone(), cutoff, kind, settings).values(), key=lambda r: r["country"])
    for r in rows:
        r["payroll"] = round(r["payroll"])
        r["payroll_reporting"] = round(convert(r["payroll"], r["currency"]))
        r["default_pct"] = merit.default_pct(cycle, r["country"])
    return {"currency": currency, "kind": kind, "countries": rows}


@app.post("/api/cycles")
def create_cycle(body: NewCycle, user=Depends(admin_only)):
    if body.kind not in merit.KINDS:
        raise HTTPException(422, "Unknown cycle type")
    stages = {k: v for k, v in (body.stages or {}).items() if k in merit.STAGES and v}
    _check_dates([body.effective_date, body.eligibility_cutoff, *stages.values()])
    if not body.name.strip():
        raise HTTPException(422, "Give the cycle a name")
    settings = _clean_settings(body.kind, body.settings)
    probe = {"kind": body.kind, "settings": settings}
    limit = 30 if body.kind == "salary_review" else 200
    people = _everyone()
    defaults = {p["country"]: merit.default_pct(probe, p["country"]) for p in people}
    try:
        budgets = {**defaults, **merit.validate_budgets(body.country_budgets or {}, limit)}
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    with db.connect() as con:
        cur = con.execute("INSERT INTO cycles (name, status, effective_date, eligibility_cutoff, matrix, country_budgets, created_by, kind, stages, settings) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?)", (body.name.strip(), "draft", body.effective_date, body.eligibility_cutoff,
                                                           json.dumps(merit.DEFAULT_MATRIX), json.dumps(budgets), user["username"],
                                                           body.kind, json.dumps(stages), json.dumps(settings)))
        cycle = merit.load_cycle(con, cur.lastrowid)
        merit.allocate(con, cycle, people, _heads(con), user["username"])
        db.audit(con, user["username"], "create cycle", f"{merit.KINDS[body.kind]}: {body.name}")
    return {"id": cycle["id"]}


def _applied_spend(con, cycle, convert):
    if cycle["kind"] in merit.AWARD_KINDS:
        rows = con.execute("SELECT * FROM awards WHERE cycle_id=?", (cycle["id"],)).fetchall()
        spent = sum(convert(r["amount"], r["currency"]) for r in rows)
        base = sum(convert(r["target"], r["currency"]) for r in rows)
        return {"spent": spent, "base": base, "people": sum(r["amount"] > 0 for r in rows), "promotions": 0, "statutory": 0}
    events = con.execute("SELECT h.*, e.currency FROM comp_history h JOIN employees e USING (emp_id) "
                         "WHERE h.effective_date=? AND h.note LIKE ? AND h.event != 'Hire'",
                         (cycle["effective_date"], cycle["name"] + "%")).fetchall()
    merit_events = [e for e in events if e["event"] != "Statutory correction"]
    return {"spent": sum(convert(e["fixed_after"] - e["fixed_before"], e["currency"]) for e in merit_events),
            "base": sum(convert(e["fixed_before"], e["currency"]) for e in merit_events if e["event"] == "Annual revision"),
            "people": len({e["emp_id"] for e in merit_events if (e["pct"] or 0) > 0}),
            "promotions": sum(e["event"] == "Promotion" for e in merit_events),
            "statutory": sum(convert(e["fixed_after"] - e["fixed_before"], e["currency"]) for e in events if e["event"] == "Statutory correction")}


@app.get("/api/cycles/summary")
def cycles_summary(currency: str = "INR", user=Depends(admin_only)):
    people = _everyone()
    with db.connect() as con:
        convert = reporting(_fx(con), currency)
        out = []
        for row in con.execute("SELECT id FROM cycles ORDER BY effective_date DESC, id DESC").fetchall():
            cycle = merit.load_cycle(con, row["id"])
            proposals = _proposals(con, cycle["id"])
            pools = _pool_summaries(con, cycle, people, proposals)
            budget = sum(convert(p["amount"], p["currency"]) for p in pools)
            if cycle["status"] == "applied":
                done = _applied_spend(con, cycle, convert)
                spent, base, raised, promotions = done["spent"], done["base"], done["people"], done["promotions"]
            else:
                spent = sum(convert(p["spent"], p["currency"]) for p in pools)
                base = sum(convert(p["payroll"], p["currency"]) for p in pools)
                raised = sum(1 for pr in proposals.values() if (pr["award_pct"] if cycle["kind"] in merit.AWARD_KINDS else merit.total_pct(pr)) > 0)
                promotions = sum(1 for pr in proposals.values() if pr["promotion"])
            out.append({**_cycle_brief(cycle), "created_by": cycle["created_by"], "created_at": cycle["created_at"],
                        "eligible": sum(p["headcount"] for p in pools), "pools": len(pools),
                        "approved": sum(p["status"] == "approved" for p in pools),
                        "budget": round(budget), "spent": round(spent), "used_pct": round(100 * spent / budget, 1) if budget else 0,
                        "avg_increase": round(100 * spent / base, 2) if base else 0,
                        "people_raised": raised, "promotions": promotions})
    return {"currency": currency, "cycles": out}


def _tracker(cycle, pools):
    due = cycle["stages"].get("propose_by")
    today = date.today().isoformat()
    for p in pools:
        p["due"] = due
        p["overdue"] = bool(due and today > due and cycle["status"] == "open" and p["status"] in merit.EDITABLE)
    return pools


@app.get("/api/cycles/{cycle_id}")
def cycle_detail(cycle_id: int, currency: str = "INR", user=Depends(admin_only)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        proposals = _proposals(con, cycle_id)
        pools = _tracker(cycle, _pool_summaries(con, cycle, people, proposals))
        fx = _fx(con)
        heads = sorted(r["username"] for r in con.execute("SELECT username FROM users WHERE role='function_head'"))
    convert = reporting(fx, currency)
    for p in pools:
        p["amount_reporting"] = round(convert(p["amount"], p["currency"]))
        p["spent_reporting"] = round(convert(p["spent"], p["currency"]))
    by_id = {p["emp_id"]: p for p in people}
    award = cycle["kind"] in merit.AWARD_KINDS
    rating_rows = []
    for r in range(1, 6):
        vals = [(pr["award_pct"] if award else merit.total_pct(pr)) for e, pr in proposals.items() if e in by_id and int(by_id[e]["rating"] or 0) == r]
        if vals:
            rating_rows.append({"rating": r, "n": len(vals), "avg": round(sum(vals) / len(vals), 2)})
    stat = _statutory(cycle, pools, people, proposals, fx) if cycle["status"] != "applied" else None
    if stat:
        for p in pools:
            p["statutory"] = stat["by_pool"].get(f"{p['country']}|{p['function']}", {"topup": 0, "people": 0})
        per = (fx.get(currency) or 1) if currency != "INR" else 1
        stat["total_reporting"] = round(stat["total_inr"] / per)
        for row in stat["by_country"]:
            row["topup_reporting"] = round(row["topup_inr"] / per)
    applied = None
    if cycle["status"] == "applied":
        with db.connect() as con:
            applied = {k: round(v) for k, v in _applied_spend(con, cycle, convert).items()}
    return {"cycle": {**cycle, "kind_label": merit.KINDS[cycle["kind"]], "stage": merit.stage(cycle)}, "pools": pools, "heads": heads,
            "checks": merit.checks(cycle, pools, people, proposals), "statutory": stat, "applied": applied,
            "by_rating": rating_rows, "promotions": sum(1 for pr in proposals.values() if pr["promotion"]),
            "totals": {"amount": sum(p["amount_reporting"] for p in pools), "spent": sum(p["spent_reporting"] for p in pools),
                       "pools": len(pools), "overdue": sum(p["overdue"] for p in pools),
                       "by_status": {s: sum(p["status"] == s for p in pools) for s in merit.POOL_STATES}}}


@app.get("/api/cycles/{cycle_id}/calibration")
def cycle_calibration(cycle_id: int, request: Request, user=Depends(admin_only)):
    people = _everyone()
    ids = {p["emp_id"] for p in apply_filters(people, request)}
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        proposals = {k: v for k, v in _proposals(con, cycle_id).items() if k in ids}
        pools = [dict(r) for r in con.execute("SELECT * FROM pools WHERE cycle_id=?", (cycle_id,))]
    return {"cycle": _cycle_brief(cycle), **merit.calibration(cycle, pools, people, proposals)}


@app.post("/api/cycles/{cycle_id}/compliance/approve")
def approve_compliance(cycle_id: int, user=Depends(admin_only)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        if cycle["kind"] != "salary_review" or cycle["status"] == "applied":
            raise HTTPException(409, "Only an unapplied salary review has a compliance budget")
        proposals = _proposals(con, cycle_id)
        pools = _pool_summaries(con, cycle, people, proposals)
        stat = _statutory(cycle, pools, people, proposals, _fx(con))
        settings = json.loads(con.execute("SELECT settings FROM cycles WHERE id=?", (cycle_id,)).fetchone()["settings"] or "{}")
        settings["compliance_approved"] = {"by": user["username"], "at": merit.now(), "amount_inr": stat["total_inr"], "people": stat["people"]}
        con.execute("UPDATE cycles SET settings=? WHERE id=?", (json.dumps(settings), cycle_id))
        db.audit(con, user["username"], "approve compliance budget", f"{cycle['name']}: {stat['people']} people, INR {stat['total_inr']:,}")
    return {"approved": settings["compliance_approved"]}


class CycleUpdate(BaseModel):
    name: str | None = None
    status: str | None = None
    matrix: dict | None = None
    country_budgets: dict | None = None
    total_budget: float | None = None
    currency: str = "INR"
    stages: dict | None = None
    settings: dict | None = None


@app.put("/api/cycles/{cycle_id}")
def update_cycle(cycle_id: int, body: CycleUpdate, user=Depends(admin_only)):
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        limit = merit.max_pct(cycle)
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
        if body.stages is not None:
            stages = {k: v for k, v in body.stages.items() if k in merit.STAGES}
            _check_dates(stages.values())
            cycle["stages"] = {**cycle["stages"], **{k: v for k, v in stages.items() if v}}
            for k, v in stages.items():
                if not v:
                    cycle["stages"].pop(k, None)
        if body.settings is not None:
            kept = {k: v for k, v in cycle["settings"].items() if k == "compliance_approved"}
            merged = {**{k: v for k, v in cycle["settings"].items() if k != "compliance_approved"}, **body.settings}
            cycle["settings"] = {**_clean_settings(cycle["kind"], merged), **kept}
            if cycle["kind"] == "bonus" and "company_factor" in body.settings:
                pct = round(100 * cycle["settings"]["company_factor"], 2)
                cycle["country_budgets"] = {k: pct for k in cycle["country_budgets"]}
                con.execute("UPDATE pools SET budget_pct=? WHERE cycle_id=?", (pct, cycle_id))
        if body.country_budgets is not None:
            if not all(isinstance(v, (int, float)) and 0 <= v <= limit for v in body.country_budgets.values()):
                raise HTTPException(422, f"Budgets must be between 0% and {limit:g}%")
            cycle["country_budgets"].update({k: float(v) for k, v in body.country_budgets.items()})
            for country, pct in body.country_budgets.items():
                con.execute("UPDATE pools SET budget_pct=? WHERE cycle_id=? AND country=?", (float(pct), cycle_id, country))
        if body.total_budget is not None:
            convert = reporting(_fx(con), body.currency)
            pools = [dict(r) for r in con.execute("SELECT * FROM pools WHERE cycle_id=?", (cycle_id,))]
            current = sum(convert(p["amount"], p["currency"]) for p in pools)
            if body.total_budget <= 0 or not current:
                raise HTTPException(422, "Enter a total budget above zero")
            factor = body.total_budget / current
            if any(p["budget_pct"] * factor > limit for p in pools):
                raise HTTPException(422, f"That total would push some budgets above {limit:g}%")
            for p in pools:
                con.execute('UPDATE pools SET budget_pct=? WHERE cycle_id=? AND country=? AND "function"=?',
                            (round(p["budget_pct"] * factor, 4), cycle_id, p["country"], p["function"]))
            cycle["country_budgets"] = {k: round(v * factor, 2) for k, v in cycle["country_budgets"].items()}
        con.execute("UPDATE cycles SET name=?, status=?, matrix=?, country_budgets=?, stages=?, settings=? WHERE id=?",
                    ((body.name or cycle["name"]).strip(), body.status or cycle["status"], json.dumps(cycle["matrix"]),
                     json.dumps(cycle["country_budgets"]), json.dumps(cycle["stages"]), json.dumps(cycle["settings"]), cycle_id))
        merit.allocate(con, merit.load_cycle(con, cycle_id), _everyone(), _heads(con), user["username"])
        db.audit(con, user["username"], "update cycle", f"{cycle_id} {body.status or ''}".strip())
    return {"ok": True}


@app.post("/api/cycles/{cycle_id}/delete")
def delete_cycle(cycle_id: int, body: Confirm, user=Depends(admin_only)):
    if body.confirm != "DELETE":
        raise HTTPException(422, "Type DELETE to confirm")
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        for table in ("proposals", "pools", "awards"):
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
        limit = merit.max_pct(cycle)
        if cycle["status"] == "applied":
            raise HTTPException(409, "This cycle has been applied and can no longer change")
        heads = {r["username"] for r in con.execute("SELECT username FROM users WHERE role='function_head'")}
        for item in body:
            if item.budget_pct is not None:
                if not 0 <= item.budget_pct <= limit:
                    raise HTTPException(422, f"Budget must be between 0% and {limit:g}%")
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
        if user["role"] != "admin" and cycle["status"] == "draft":
            raise HTTPException(404, "No such cycle")
        pools = _tracker(cycle, _pool_summaries(con, cycle, people, _proposals(con, cycle_id), None if user["role"] == "admin" else user["username"]))
    return {"cycle": {**_cycle_brief(cycle), "matrix": cycle["matrix"], "settings": {k: v for k, v in cycle["settings"].items() if k != "compliance_approved"}},
            "pools": pools}


@app.get("/api/cycles/{cycle_id}/worksheet")
def worksheet(cycle_id: int, country: str, function: str, user=Depends(merit_user)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        pool = _pool_for(con, cycle_id, country, function, user)
        proposals = _proposals(con, cycle_id)
    members = merit.pool_members(pool, people, cycle)
    editable = cycle["status"] == "open" and (pool["status"] in merit.EDITABLE or user["role"] == "admin")
    rules = R.load_rules()["rules"] if cycle["kind"] == "salary_review" else None
    return {"cycle": {**_cycle_brief(cycle), "matrix": cycle["matrix"], "settings": {k: v for k, v in cycle["settings"].items() if k != "compliance_approved"}},
            "pool": merit.summarise(pool, members, proposals, cycle), "editable": editable,
            "rows": merit.worksheet_rows(pool, members, proposals, cycle, rules)}


class ProposalRow(BaseModel):
    emp_id: str
    merit_pct: float = 0
    promotion: bool = False
    promotion_pct: float = 0
    correction_pct: float = 0
    award_pct: float = 0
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
        award = cycle["kind"] in merit.AWARD_KINDS
        fields = ("award_pct",) if award else ("merit_pct", "promotion_pct", "correction_pct")
        for row in body.rows:
            if row.emp_id not in members:
                raise HTTPException(422, f"{row.emp_id} is not in this budget")
            for field in fields:
                limit = merit.LIMITS[field]
                if not 0 <= getattr(row, field) <= limit:
                    raise HTTPException(422, f"{row.emp_id}: {field.replace('_', ' ')} must be between 0 and {limit:g}%")
            if not award and row.promotion and not members[row.emp_id]["grade"] in merit.GRADE_ORDER[:-1]:
                raise HTTPException(422, f"{row.emp_id} is already in the top grade")
            con.execute("INSERT OR REPLACE INTO proposals (cycle_id, emp_id, merit_pct, promotion, promotion_pct, correction_pct, comment, "
                        "updated_by, updated_at, award_pct) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (cycle_id, row.emp_id, 0 if award else round(row.merit_pct, 2), 0 if award else int(row.promotion),
                         0 if award else round(row.promotion_pct if row.promotion else 0, 2), 0 if award else round(row.correction_pct, 2),
                         row.comment[:300], user["username"], merit.now(), round(row.award_pct, 1) if award else 0))
        if pool["status"] in ("not_started", "returned"):
            con.execute('UPDATE pools SET status=\'draft\' WHERE cycle_id=? AND country=? AND "function"=?', (cycle_id, body.country, body.function))
        db.audit(con, user["username"], "save proposals", f"{body.function} {body.country}: {len(body.rows)}")
    return {"saved": len(body.rows)}


class PoolAction(BaseModel):
    country: str
    function: str
    action: str
    note: str = ""


def _block_message(items, effective):
    names = ", ".join(f"{i['name']} ({i['emp_id']})" for i in items[:3]) + (f" and {len(items) - 3} more" if len(items) > 3 else "")
    return (f"{len(items)} {'person' if len(items) == 1 else 'people'} would be below a minimum wage on or after {effective}: {names}. "
            "Approve the compliance budget first, so their statutory top-ups are funded.")


@app.post("/api/cycles/{cycle_id}/pools/action")
def pool_action(cycle_id: int, body: PoolAction, user=Depends(merit_user)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        pool = _pool_for(con, cycle_id, body.country, body.function, user)
        proposals = _proposals(con, cycle_id)
        summary = merit.summarise(pool, merit.pool_members(pool, people, cycle), proposals, cycle)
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
        if body.action == "approve" and cycle["kind"] == "salary_review":
            stat = _statutory(cycle, [summary], people, proposals, _fx(con))
            blocked = _unfunded(stat, {(pool["country"], pool["function"])})
            if blocked:
                raise HTTPException(409, _block_message(blocked, cycle["effective_date"]))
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
        proposals = _proposals(con, cycle_id)
        items = None
        if cycle["kind"] == "salary_review":
            summaries = _pool_summaries(con, cycle, people, proposals)
            stat = _statutory(cycle, summaries, people, proposals, _fx(con))
            approved_keys = {(p["country"], p["function"]) for p in pools if p["status"] == "approved"}
            blocked = _unfunded(stat, approved_keys)
            if blocked:
                raise HTTPException(409, _block_message(blocked, cycle["effective_date"]))
            items = stat["items"]
        count = merit.apply(con, cycle, pools, people, proposals, user["username"], statutory_items=items)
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
         "PayFair fits log fixed pay on role points, function and location for each country. R² is the share of pay differences the line explains.",
         ["Open pay model", "#/paymodel"], model_rows)
    range_rows = [{"label": c, "value": "Uploaded" if c in uploaded_countries else "Modelled" if c in models else "None"} for c in countries]
    no_range = [r for r in range_rows if r["value"] == "None"]
    item("Pay ranges", "A range for every country", "done" if not no_range else "missing",
         "Uploaded ranges are your policy and are always used. Where none are uploaded, PayFair uses the modelled range so compa-ratios still work.",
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
         f"{small:,} people ({100 * small / n:.0f}%) have fewer than {I.MIN_PEERS} peers in the same country, grade and function. PayFair widens to country and grade for them.")
    score = round(100 * sum(i["status"] == "done" for i in items) / len(items))
    return {"items": items, "score": score}


REQUEST_TYPES = ("Promotion", "Market adjustment", "Retention")


def _ranges():
    with db.connect() as con:
        models, _, _ = paymodel.get(con)
        ranges, _ = paymodel.merged_ranges(con, models)
    return ranges


def _request_view(r, e, rules, ranges):
    new_grade = r["new_grade"] or e["grade"]
    new_fixed = e["fixed"] * (1 + (r["pct"] or 0) / 100)
    band = R.range_for({**e, "grade": new_grade}, ranges)
    start, end = C.window(r["effective_date"])
    short, binding = C.topup(C.floors(e, rules, start, end), r["pct"] or 0)
    needed = math.ceil(10 * (r["pct"] + 100 * short / e["fixed"])) / 10 if short > 0 and e["fixed"] else None
    issues = []
    if short > 0:
        issues.append({"severity": "high", "blocking": True,
                       "text": f"Still below the {binding['rule']} from {binding['from']}. At least {needed}% is needed."})
    if band and new_fixed < band["min"]:
        issues.append({"severity": "medium", "blocking": False, "text": f"New pay is below the {new_grade} range minimum of {C.money(band['min'], e['currency'])}."})
    if band and new_fixed > band["max"]:
        issues.append({"severity": "medium", "blocking": False, "text": f"New pay is above the {new_grade} range maximum of {C.money(band['max'], e['currency'])}."})
    if (e["rating"] or 3) <= 2:
        issues.append({"severity": "medium", "blocking": False, "text": f"Rated {int(e['rating'])}. Off-cycle raises usually go to strong performers."})
    return {**r, "name": e["name"], "country": e["country"], "function": e["function"], "grade": e["grade"], "currency": e["currency"],
            "fixed": e["fixed"], "new_fixed": round(new_fixed), "cost": round(new_fixed - e["fixed"]), "rating": e["rating"],
            "compa": e["compa_ratio"], "new_compa": round(new_fixed / band["mid"], 2) if band else None, "issues": issues,
            "blocked": any(i["blocking"] for i in issues)}


@app.get("/api/requests")
def list_requests(request: Request, status: str = "", type: str = "", q: str = "", user=Depends(current_user)):
    people, fx = load_people(user, None, date.today())
    by_id = {p["emp_id"]: p for p in apply_filters(people, request)}
    rules, ranges = R.load_rules()["rules"], _ranges()
    with db.connect() as con:
        raw = [dict(r) for r in con.execute("SELECT * FROM requests ORDER BY id DESC")]
    rows = [_request_view(r, by_id[r["emp_id"]], rules, ranges) for r in raw if r["emp_id"] in by_id]
    to_inr = reporting(fx, "INR")
    year = str(date.today().year)
    spend = sum(to_inr(r["cost"], r["currency"]) for r in rows if r["status"] == "approved" and (r["decided_at"] or "").startswith(year))
    counts = {s: sum(r["status"] == s for r in rows) for s in ("pending", "approved", "rejected")}
    needle = q.strip().lower()
    shown = [r for r in rows if (not status or r["status"] == status) and (not type or r["type"] == type)
             and (not needle or needle in r["name"].lower() or needle in r["emp_id"].lower())]
    return {"rows": shown, "total": len(shown), "all": len(rows), "counts": counts, "spend_inr": round(spend),
            "types": list(REQUEST_TYPES), "can_raise": user["role"] in ("admin", "function_head"), "can_decide": user["role"] == "admin"}


class NewRequest(BaseModel):
    emp_id: str
    type: str
    pct: float
    effective_date: str
    reason: str


@app.post("/api/requests")
def raise_request(body: NewRequest, user=Depends(current_user)):
    if user["role"] not in ("admin", "function_head"):
        raise HTTPException(403, "Only the rewards team and function heads raise requests")
    if body.type not in REQUEST_TYPES:
        raise HTTPException(422, "Pick a request type")
    if not 0 < body.pct <= 50:
        raise HTTPException(422, "The increase must be above 0% and at most 50%")
    _check_dates([body.effective_date])
    if len(body.reason.strip()) < 10:
        raise HTTPException(422, "Give a reason of at least a short sentence")
    people, _ = load_people(user, None, date.today())
    e = next((p for p in people if p["emp_id"] == body.emp_id), None)
    if not e:
        raise HTTPException(404, "No employee with that ID in your scope")
    new_grade = None
    if body.type == "Promotion":
        if e["grade"] not in merit.GRADE_ORDER[:-1]:
            raise HTTPException(422, f"{e['name']} is already in the top grade")
        new_grade = merit.GRADE_ORDER[merit.GRADE_ORDER.index(e["grade"]) + 1]
    with db.connect() as con:
        if con.execute("SELECT 1 FROM requests WHERE emp_id=? AND status='pending'", (body.emp_id,)).fetchone():
            raise HTTPException(409, f"{e['name']} already has a request waiting for a decision")
        cur = con.execute("INSERT INTO requests (emp_id, type, new_grade, pct, effective_date, reason, requested_by) VALUES (?,?,?,?,?,?,?)",
                          (body.emp_id, body.type, new_grade, round(body.pct, 2), body.effective_date, body.reason.strip()[:600], user["username"]))
        db.audit(con, user["username"], "raise request", f"{body.type} {body.emp_id} {body.pct}%")
    return {"id": cur.lastrowid}


class Decision(BaseModel):
    decision: str
    note: str = ""


@app.post("/api/requests/{request_id}/decide")
def decide_request(request_id: int, body: Decision, user=Depends(admin_only)):
    if body.decision not in ("approve", "reject"):
        raise HTTPException(422, "Decision must be approve or reject")
    people, _ = load_people(user, None, date.today())
    by_id = {p["emp_id"]: p for p in people}
    with db.connect() as con:
        row = con.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
        if not row:
            raise HTTPException(404, "No such request")
        r = dict(row)
        if r["status"] != "pending":
            raise HTTPException(409, f"This request was already {r['status']}")
        e = by_id[r["emp_id"]]
        if body.decision == "reject":
            if len(body.note.strip()) < 5:
                raise HTTPException(422, "Say why it was rejected, so the requester knows")
        else:
            view = _request_view(r, e, R.load_rules()["rules"], _ranges())
            if view["blocked"]:
                raise HTTPException(409, next(i["text"] for i in view["issues"] if i["blocking"]))
            factor = 1 + r["pct"] / 100
            event = "Promotion" if r["type"] == "Promotion" else "Correction"
            con.execute("INSERT INTO comp_history VALUES (?,?,?,?,?,?,?,?,?)",
                        (e["emp_id"], r["effective_date"], event, e["grade"], r["new_grade"] or e["grade"], round(e["fixed"]),
                         round(e["fixed"] * factor), r["pct"], f"Off-cycle {r['type'].lower()}. {r['reason']}"[:300]))
            con.execute("UPDATE employees SET base=?, da=?, allowances=?, grade=? WHERE emp_id=?",
                        (round(e["base"] * factor), round((e["da"] or 0) * factor), round((e["allowances"] or 0) * factor),
                         r["new_grade"] or e["grade"], e["emp_id"]))
        con.execute("UPDATE requests SET status=?, decided_by=?, decided_at=?, decision_note=? WHERE id=?",
                    ("approved" if body.decision == "approve" else "rejected", user["username"], merit.now(), body.note.strip()[:300], request_id))
        db.audit(con, user["username"], f"{body.decision} request", f"{r['type']} {r['emp_id']}")
    return {"status": "approved" if body.decision == "approve" else "rejected"}


@app.get("/api/home")
def home(request: Request, currency: str = "INR", user=Depends(not_function_head)):
    today = date.today()
    people, everyone, fx, _, ctx = load_full(user, request, today)
    keys = {(p["country"], p["function"]) for p in people}
    ids = {p["emp_id"] for p in people}
    convert = reporting(fx, currency)
    rules = R.load_rules()
    out = {"currency": currency, "cycles": [], "approvals": [], "requests_pending": 0}
    next_effective = None
    if user["role"] == "admin":
        with db.connect() as con:
            for row in con.execute("SELECT id FROM cycles WHERE status != 'applied' ORDER BY effective_date, id").fetchall():
                cycle = merit.load_cycle(con, row["id"])
                proposals = _proposals(con, cycle["id"])
                every_pool = _tracker(cycle, _pool_summaries(con, cycle, everyone, proposals))
                pools = [p for p in every_pool if (p["country"], p["function"]) in keys]
                if not pools:
                    continue
                budget = sum(convert(p["amount"], p["currency"]) for p in pools)
                spent = sum(convert(p["spent"], p["currency"]) for p in pools)
                stat = _statutory(cycle, every_pool, everyone, proposals, fx) if cycle["kind"] == "salary_review" else None
                if stat:
                    mine = [i for i in stat["items"] if i["emp_id"] in ids]
                    to_inr = reporting(fx, "INR")
                    stat = {**stat, "people": len(mine), "total_inr": sum(to_inr(i["topup"], i["currency"]) for i in mine)}
                if cycle["kind"] == "salary_review" and (next_effective is None or cycle["effective_date"] < next_effective):
                    next_effective = cycle["effective_date"]
                out["cycles"].append({**_cycle_brief(cycle), "budget": round(budget), "spent": round(spent),
                                      "used_pct": round(100 * spent / budget, 1) if budget else 0, "pools": len(pools),
                                      "by_status": {s: sum(p["status"] == s for p in pools) for s in merit.POOL_STATES},
                                      "overdue": [{"owner": p["owner"], "function": p["function"], "country": p["country"]} for p in pools if p["overdue"]],
                                      "statutory": {"people": stat["people"], "state": stat["state"], "total": round(convert(stat["total_inr"], "INR"))} if stat else None})
                out["approvals"] += [{"cycle_id": cycle["id"], "cycle": cycle["name"], "function": p["function"], "country": p["country"],
                                      "owner": p["owner"], "spent": p["spent"], "amount": p["amount"], "currency": p["currency"], "used_pct": p["used_pct"]}
                                     for p in pools if p["status"] == "submitted" and cycle["status"] == "open"]
            out["requests_pending"] = sum(r["emp_id"] in ids for r in con.execute("SELECT emp_id FROM requests WHERE status='pending'"))
            out["recent"] = [_cycle_brief(merit.load_cycle(con, r["id"])) for r in
                             con.execute("SELECT id FROM cycles WHERE status='applied' ORDER BY effective_date DESC LIMIT 3")]
    breach = lambda p, day: any(f["severity"] == "breach" for f in R.statutory_findings(p, rules["rules"], day))
    upcoming = []
    for rule in rules["rules"]:
        start = date.fromisoformat(rule["effective_from"])
        if today < start <= today.replace(year=today.year + 1) and rule["type"].startswith("min_") and rule["severity"] == "breach":
            affected = sum(1 for p in people if p["country"] == rule["country"] and not breach(p, today) and breach(p, start))
            upcoming.append({"country": rule["country"], "rule": rule["name"], "from": rule["effective_from"], "amount": rule["amount"],
                             "unit": C.UNITS[rule["type"]], "affected": affected})
    out["compliance"] = {"today": sum(1 for p in people if breach(p, today)),
                         "next_effective": next_effective,
                         "at_next": sum(1 for p in people if breach(p, date.fromisoformat(next_effective))) if next_effective else None,
                         "upcoming": sorted(upcoming, key=lambda u: u["from"])}
    with_range = [p for p in people if p["compa_ratio"] is not None]
    cases = I.all_cases(people, ctx)
    out["health"] = {"people": len(people), "avg_compa": round(float(sum(p["compa_ratio"] for p in with_range) / len(with_range)), 2) if with_range else None,
                     "below_min": sum(p["status"] == "below" for p in people), "above_max": sum(p["status"] == "above" for p in people),
                     "with_cases": len({c["emp_id"] for c in cases})}
    return out


def _letter_body(cycle, e, draft, con, proposal, topup):
    from html import escape as h
    first = h(e["name"].split()[0])
    rows, intro = [], ""
    if cycle["kind"] == "salary_review":
        if draft:
            pct = merit.total_pct(proposal or {})
            before, steps = e["fixed"], []
            if proposal and proposal.get("merit_pct"):
                steps.append(("Merit increase", proposal["merit_pct"]))
            if proposal and proposal.get("promotion"):
                steps.append((f"Promotion to {merit.GRADE_ORDER[merit.GRADE_ORDER.index(e['grade']) + 1]}", proposal["promotion_pct"]))
            if proposal and proposal.get("correction_pct"):
                steps.append(("Market correction", proposal["correction_pct"]))
            after = before * (1 + pct / 100) + topup
            new_grade = merit.GRADE_ORDER[merit.GRADE_ORDER.index(e["grade"]) + 1] if proposal and proposal.get("promotion") else e["grade"]
        else:
            events = con.execute("SELECT * FROM comp_history WHERE emp_id=? AND effective_date=? AND note LIKE ? ORDER BY rowid",
                                 (e["emp_id"], cycle["effective_date"], cycle["name"] + "%")).fetchall()
            if not events:
                return None
            before, after, new_grade = events[0]["fixed_before"], events[-1]["fixed_after"], events[-1]["grade_to"]
            steps = [({"Annual revision": "Merit increase", "Promotion": f"Promotion to {ev['grade_to']}", "Correction": "Market correction",
                       "Statutory correction": "Adjustment to the statutory minimum"}.get(ev["event"], ev["event"]), ev["pct"]) for ev in events]
            topup = 0
        if topup > 0:
            steps.append(("Adjustment to the statutory minimum", round(100 * topup / (after - topup), 2)))
        intro = (f"Following the {h(cycle['name'])}, your annual fixed pay changes from <strong>{C.money(before, e['currency'])}</strong> "
                 f"to <strong>{C.money(after, e['currency'])}</strong>, an increase of {100 * (after / before - 1):.1f}%, effective {cycle['effective_date']}.")
        if new_grade != e["grade"] or (not draft and any("Promotion" in s[0] for s in steps)):
            intro += f" Your grade becomes <strong>{h(new_grade)}</strong>."
        rows = [(h(name), f"{pct:.2f}%") for name, pct in steps if pct]
    else:
        if draft:
            target, pct = merit.target(cycle, e), (proposal or {}).get("award_pct") or 0
            amount, vest = target * pct / 100, merit.vesting(cycle, target * pct / 100) if cycle["kind"] == "lti" else []
        else:
            a = con.execute("SELECT * FROM awards WHERE cycle_id=? AND emp_id=?", (cycle["id"], e["emp_id"])).fetchone()
            if not a:
                return None
            target, pct, amount, vest = a["target"], a["pct"], a["amount"], json.loads(a["vesting"] or "[]")
        if cycle["kind"] == "bonus":
            intro = (f"Your bonus under the {h(cycle['name'])} is <strong>{C.money(amount, e['currency'])}</strong>, "
                     f"{pct:.0f}% of your target of {C.money(target, e['currency'])}. It will be paid on {cycle['effective_date']}.")
            rows = [("Target bonus", C.money(target, e["currency"])), ("Company factor", f"{cycle['settings']['company_factor']:.2f}"),
                    ("Payout, % of target", f"{pct:.0f}%"), ("Bonus", C.money(amount, e["currency"]))]
        else:
            intro = (f"Under the {h(cycle['name'])}, you have been granted {h(cycle['settings'].get('instrument', 'a long-term incentive'))} "
                     f"worth <strong>{C.money(amount, e['currency'])}</strong> at grant, dated {cycle['effective_date']}. It vests as shown below, "
                     "as long as you are still employed on each date.")
            rows = [(f"Vests {v['date']}", C.money(v["amount"], e["currency"])) for v in vest]
    table = "".join(f"<tr><th>{a}</th><td>{b}</td></tr>" for a, b in rows)
    flag = '<p class="draft">Draft. Not yet applied.</p>' if draft else ""
    table_html = f"<table>{table}</table>" if table else ""
    return (f'<article class="letter">{flag}'
            f'<header><p class="org">PayFair Demo Co.</p><p>Private and confidential</p><p>{cycle["effective_date"]}</p></header>'
            f'<p>{h(e["name"])} ({h(e["emp_id"])})<br>{h(e["designation"])}, {h(e["function"])}, {h(e["location"])}</p>'
            f'<p>Dear {first},</p><p>{intro}</p>{table_html}'
            '<p>Thank you for your contribution this year. If you have questions, speak to your manager or the rewards team.</p>'
            '<p class="sign">Rewards team</p><footer>Generated by PayFair. Every person and figure in this demo is synthetic.</footer></article>')


@app.get("/api/letters/{cycle_id}")
def letters(cycle_id: int, emp_id: str = "", country: str = "", function: str = "", user=Depends(merit_user)):
    people = _everyone()
    with db.connect() as con:
        cycle = _cycle_or_404(con, cycle_id)
        pools = [dict(r) for r in con.execute("SELECT * FROM pools WHERE cycle_id=?", (cycle_id,))]
        if user["role"] != "admin":
            pools = [p for p in pools if p["owner"] == user["username"]]
        open_pools = {(p["country"], p["function"]) for p in pools if cycle["status"] == "applied" or p["status"] == "approved"}
        if not open_pools:
            raise HTTPException(409, "Letters are ready once a budget is approved")
        proposals = _proposals(con, cycle_id)
        draft = cycle["status"] != "applied"
        topups = {}
        if draft and cycle["kind"] == "salary_review":
            stat = _statutory(cycle, [merit.summarise(p, merit.pool_members(p, people, cycle), proposals, cycle) for p in pools],
                              people, proposals, _fx(con))
            topups = {i["emp_id"]: i["topup"] for i in stat["items"]}
        chosen = [p for p in people if (p["country"], p["function"]) in open_pools and merit.eligible(p, cycle)
                  and (not emp_id or p["emp_id"] == emp_id) and (not country or p["country"] == country) and (not function or p["function"] == function)
                  and (p["emp_id"] in proposals or p["emp_id"] in topups or not draft)]
        if not chosen:
            raise HTTPException(404, "No letters match")
        bodies = [b for b in (_letter_body(cycle, p, draft, con, proposals.get(p["emp_id"]), topups.get(p["emp_id"], 0)) for p in chosen) if b]
        db.audit(con, user["username"], "letters", f"{cycle['name']}: {len(bodies)}")
    if not bodies:
        raise HTTPException(404, "No letters match")
    from html import escape as h
    page = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{h(cycle["name"])} letters</title>'
            f'<link rel="stylesheet" href="/static/letter.css"></head><body><p class="hint">{len(bodies)} letter{"s" if len(bodies) != 1 else ""}. '
            'Use your browser\'s Print command to save as PDF. Each letter starts on a new page.</p>' + "".join(bodies) + "</body></html>")
    return Response(page, media_type="text/html")
