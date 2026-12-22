import csv
import io

import pytest

from tests.test_app import PASSWORD, client


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    import os
    os.environ["PAYLENS_DB"] = str(tmp_path_factory.mktemp("model") / "test.db")
    from app.main import app as application
    from app.seed import seed
    seed(PASSWORD)
    return application


def test_point_factor_scoring_and_grade_bands():
    from app import roles
    fw = roles.framework()
    assert roles.points({"knowledge": 2, "problem_solving": 1, "accountability": 1, "scope": 1, "people": 1, "communication": 1}, fw) == 120
    assert roles.points({"knowledge": 2}, fw) is None
    assert roles.grade_for(120, fw) == "G1" and roles.grade_for(365, fw) == "G4" and roles.grade_for(5000, fw) == "G6"


def test_model_fills_missing_ranges_and_uploaded_wins(app):
    admin = client(app, "admin")
    model = admin.get("/api/paymodel", params={"country": "Germany"}).json()
    summary = model["detail"]["summary"]
    assert summary["fitted"] and summary["r2"] > 0.8 and summary["ranges"] == "modelled"
    mids = [s["model"]["mid"] for s in model["detail"]["structure"]]
    assert mids == sorted(mids)
    german = admin.get("/api/employees", params={"country": "Germany"}).json()["rows"]
    assert all(r["compa"] is not None for r in german)
    profile = admin.get(f"/api/employee/{german[0]['emp_id']}").json()
    assert profile["range"]["source"] == "model" and profile["model_pay"] > 0
    india = admin.get("/api/paymodel", params={"country": "India"}).json()["detail"]
    assert india["summary"]["ranges"] == "uploaded" and all(s["uploaded"] for s in india["structure"])
    first = admin.get("/api/employees", params={"country": "India"}).json()["rows"][0]
    assert admin.get(f"/api/employee/{first['emp_id']}").json()["range"]["source"] == "uploaded"


def test_role_evaluation_flags_misgrades_and_moves_the_model(app):
    admin, analyst = client(app, "admin"), client(app, "india.hr")
    roles = admin.get("/api/roles").json()
    assert 0 < roles["evaluated"] < len(roles["rows"])
    mismatched = {r["role"]: r for r in roles["rows"] if r["mismatch"]}
    assert mismatched["Manager - People"]["suggested_grade"] == "G3"
    assert analyst.put("/api/role", params={"name": "Director - Finance"}, json={"scores": {"knowledge": 5}}).status_code == 403
    assert admin.put("/api/role", params={"name": "Director - Finance"}, json={"scores": {"knowledge": 9}}).status_code == 422
    scores = {"knowledge": 5, "problem_solving": 5, "accountability": 5, "scope": 4, "people": 5, "communication": 4}
    saved = admin.put("/api/role", params={"name": "Director - Finance"},
                      json={"function": "Finance", "jd": "Leads finance.", "overview": "CFO track.", "scores": scores}).json()
    assert saved == {"points": 725, "suggested_grade": "G6"}
    detail = admin.get("/api/role", params={"name": "Director - Finance"}).json()
    assert detail["profile"]["jd"] == "Leads finance." and detail["points"] == 725
    assert any(r["role"] == "Director - Finance" and r["status"] == "evaluated" for r in admin.get("/api/roles").json()["rows"])


def test_role_import_validates_levels(app):
    admin = client(app, "admin")
    header = "role,function,jd,overview,knowledge,problem_solving,accountability,scope,people,communication\n"
    good = header + "Associate - Operations,Operations,Runs a line shift.,Entry level.,2,1,1,1,1,1\n"
    bad = header + "Associate - Operations,Operations,x,y,7,1,1,1,1,1\n"
    assert admin.post("/api/import/roles", files={"file": ("r.csv", bad, "text/csv")}).status_code == 422
    assert admin.post("/api/import/roles", files={"file": ("r.csv", good, "text/csv")}).json() == {"imported": 1}
    rows = {r["role"]: r for r in csv.DictReader(io.StringIO(admin.get("/api/download/role_profiles.csv").text))}
    assert rows["Associate - Operations"]["knowledge"] == "2"


def test_readiness_lists_what_is_missing(app):
    admin = client(app, "admin")
    assert client(app, "india.hr").get("/api/readiness").status_code == 403
    items = {i["title"]: i for i in admin.get("/api/readiness").json()["items"]}
    assert items["Employee records"]["status"] == "done"
    assert items["Grades that match role worth"]["status"] == "attention"
    assert {r["label"]: r["value"] for r in items["A range for every country"]["rows"]}["Germany"] == "Modelled"


def test_cases_explain_their_working(app):
    admin = client(app, "admin")
    rows = admin.get("/api/cases", params={"type": "Strong performer low in range"}).json()["rows"]
    basis = rows[0]["basis"]
    assert any(i["label"] == "Compa-ratio" for i in basis["inputs"]) and basis["rule"] and "0.95 x" in basis["cost"]
    model_case = admin.get("/api/cases", params={"type": "Below modelled pay"}).json()["rows"][0]
    assert any("standard errors" in str(i["value"]) for i in model_case["basis"]["inputs"])


def test_every_list_sorts_on_the_server(app):
    admin = client(app, "admin")
    costs = [r["cost"] for r in admin.get("/api/cases", params={"sort": "cost", "desc": True, "currency": "INR"}).json()["rows"] if r["currency"] == "INR"]
    assert costs == sorted(costs, reverse=True)
    names = [r["designation"] for r in admin.get("/api/employees", params={"sort": "designation"}).json()["rows"]]
    assert names == sorted(names, key=str.lower)
    gaps = [r["annual_cost"] for r in admin.get("/api/exceptions", params={"sort": "annual_cost", "desc": True}).json()["rows"]]
    assert gaps == sorted(gaps, reverse=True)
    assert admin.get("/api/employees", params={"sort": "password"}).status_code == 422


def test_lists_report_filtered_and_unfiltered_totals(app):
    admin, india = client(app, "admin"), client(app, "india.hr")
    everyone = admin.get("/api/headcount").json()
    assert everyone["shown"] == everyone["all"] > 0
    narrowed = admin.get("/api/headcount", params={"country": "India", "grade": "G3"}).json()
    assert 0 < narrowed["shown"] < narrowed["all"] == everyone["all"]
    assert india.get("/api/headcount").json()["all"] < everyone["all"]
    emp = admin.get("/api/employees", params={"country": "India", "q": "manager"}).json()
    assert emp["all"] == everyone["all"] and 0 < emp["total"] < emp["all"]
    cases = admin.get("/api/cases").json()
    filtered = admin.get("/api/cases", params={"country": "India", "severity": "high"}).json()
    assert filtered["all"] == cases["all"] == cases["total"] and filtered["total"] < filtered["all"]
    exc = admin.get("/api/exceptions", params={"country": "India"}).json()
    assert exc["total"] <= exc["all"] == admin.get("/api/exceptions").json()["total"]
    explore = admin.get("/api/explore", params={"group_by": "country", "country": "India"}).json()
    assert explore["people"] == sum(r["headcount"] for r in explore["rows"]) and explore["all"] == everyone["all"]
    log = admin.get("/api/audit").json()
    assert log["total"] >= len(log["rows"]) > 0


def test_function_heads_only_reach_their_own_span(app):
    head, analyst, admin = client(app, "sales.head"), client(app, "india.hr"), client(app, "admin")
    for url in ("/api/overview", "/api/exceptions", "/api/exceptions.csv", "/api/equity", "/api/download/employees.csv",
                "/api/download/paylens_base_data.zip", "/api/paymodel", "/api/readiness", "/api/audit", "/api/roles"):
        assert head.get(url).status_code == 403, url
    for url in ("/api/employees", "/api/cases", "/api/insights", "/api/explore", "/api/cycles"):
        assert head.get(url).status_code == 200, url
    assert {r["function"] for r in head.get("/api/employees").json()["rows"]} == {"Sales"}
    assert head.get("/api/meta").json()["filters"]["function"] == ["Sales"]
    for c in (analyst, admin):
        assert c.get("/api/overview").status_code == 200 and c.get("/api/download/employees.csv").status_code == 200


def test_state_and_location_filters_with_linked_options(app):
    admin = client(app, "admin")
    meta = admin.get("/api/meta").json()
    keys, rows = meta["facets"]["keys"], meta["facets"]["rows"]
    assert keys == ["region", "country", "state", "location", "bu", "function", "grade"]
    india_states = {r[2] for r in rows if r[1] == "India" and r[2]}
    assert india_states and {r[2] for r in rows if r[1] == "Germany"} == {""}
    state = sorted(india_states)[0]
    people = admin.get("/api/employees", params={"country": "India", "state": state}).json()
    assert 0 < people["total"] < admin.get("/api/employees", params={"country": "India"}).json()["total"]
    city = next(r[3] for r in rows if r[2] == state)
    assert admin.get("/api/headcount", params={"location": city}).json()["shown"] > 0
    assert len(rows) == len({tuple(r) for r in rows})
