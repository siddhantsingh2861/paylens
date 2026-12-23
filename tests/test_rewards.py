import csv
import io

import pytest
from fastapi.testclient import TestClient

from tests.test_app import PASSWORD, client


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    import os
    os.environ["PAYFAIR_DB"] = str(tmp_path_factory.mktemp("rewards") / "test.db")
    from app.main import app as application
    from app.seed import seed
    seed(PASSWORD)
    return application


def test_profile_history_peers_and_scope(app):
    admin = client(app, "admin")
    p = admin.get("/api/employee/E00002?as_of=2026-12-13").json()
    assert p["events"][0]["event"] == "Hire"
    assert abs(p["events"][-1]["fixed_after"] - p["fixed"]) <= 2
    assert p["peers"]["n"] >= 5 and 0 <= p["peers"]["percentile"] <= 100
    assert p["history"]["increases"] >= 1 and p["cycle"]["name"] == "Annual review 2027"
    india = client(app, "india.hr")
    assert india.get("/api/employee/E01500").status_code == 404
    sales = client(app, "sales.head")
    rows = sales.get("/api/employees?page=1").json()
    assert rows["total"] > 0 and {r["function"] for r in rows["rows"]} == {"Sales"}


def test_cases_cover_compliance_and_parity(app):
    admin = client(app, "admin")
    data = admin.get("/api/cases?as_of=2026-12-13").json()
    cats = data["summary"]["by_category"]
    assert {"Compliance", "Parity", "Range", "Performance", "Progression"} <= set(cats)
    parity = admin.get("/api/cases?category=Parity").json()
    assert parity["rows"] and all(r["category"] == "Parity" for r in parity["rows"])
    rows = list(csv.DictReader(io.StringIO(admin.get("/api/cases.csv?type=Below peer median").text)))
    assert rows and {r["type"] for r in rows} == {"Below peer median"}


def test_insights_show_pay_for_performance(app):
    d = client(app, "admin").get("/api/insights").json()
    compa = [r["compa"] for r in d["by_rating"]]
    assert compa == sorted(compa) and len(d["grade_steps"]) == 11
    eq = client(app, "admin").get("/api/equity?dimension=age_band").json()["extra"]
    assert eq["compa_by_grade"] and eq["groups"] and eq["promotion"]["Female"]["n"] > 0


def review(c):
    return next(x["id"] for x in c.get("/api/cycles").json() if x["kind"] == "salary_review")


def test_merit_permissions(app):
    sales, analyst = client(app, "sales.head"), client(app, "india.hr")
    rid = review(client(app, "admin"))
    assert analyst.get("/api/cycles").status_code == 403
    assert sales.get(f"/api/cycles/{rid}").status_code == 403
    assert sales.get(f"/api/cycles/{rid}/worksheet?country=India&function=Technology").status_code == 403
    pools = sales.get(f"/api/cycles/{rid}/pools").json()["pools"]
    assert pools and {p["owner"] for p in pools} == {"sales.head"}


def test_merit_flow_end_to_end(app):
    admin, ops = client(app, "admin"), client(app, "ops.head")
    rid = review(admin)
    sheet = ops.get(f"/api/cycles/{rid}/worksheet?country=Spain&function=Operations").json()
    assert sheet["editable"] and sheet["pool"]["status"] == "not_started"
    rows = sheet["rows"]
    too_much = {"country": "Spain", "function": "Operations", "rows": [{"emp_id": rows[0]["emp_id"], "merit_pct": 31}]}
    assert ops.put(f"/api/cycles/{rid}/proposals", json=too_much).status_code == 422
    big = {"country": "Spain", "function": "Operations", "rows": [{"emp_id": r["emp_id"], "merit_pct": 20} for r in rows]}
    assert ops.put(f"/api/cycles/{rid}/proposals", json=big).status_code == 200
    submit = {"country": "Spain", "function": "Operations", "action": "submit"}
    assert ops.post(f"/api/cycles/{rid}/pools/action", json=submit).status_code == 409
    target = rows[0]
    fair = {"country": "Spain", "function": "Operations",
            "rows": [{"emp_id": r["emp_id"], "merit_pct": r["guideline"]} for r in rows[1:]] +
                    [{"emp_id": target["emp_id"], "merit_pct": 2, "correction_pct": 3, "comment": "Parity fix"}]}
    assert ops.put(f"/api/cycles/{rid}/proposals", json=fair).status_code == 200
    assert ops.post(f"/api/cycles/{rid}/pools/action", json=submit).json()["status"] == "submitted"
    assert ops.put(f"/api/cycles/{rid}/proposals", json=fair).status_code == 409
    assert ops.post(f"/api/cycles/{rid}/pools/action", json={**submit, "action": "approve"}).status_code == 403
    assert admin.post(f"/api/cycles/{rid}/pools/action", json={**submit, "action": "approve"}).json()["status"] == "approved"
    assert admin.post(f"/api/cycles/{rid}/apply", json={"confirm": "APPLY"}).status_code == 409
    assert admin.put(f"/api/cycles/{rid}", json={"status": "closed"}).status_code == 200
    assert admin.post(f"/api/cycles/{rid}/apply", json={"confirm": "nope"}).status_code == 422
    applied = admin.post(f"/api/cycles/{rid}/apply", json={"confirm": "APPLY"}).json()["applied"]
    assert applied == len(rows)
    after = admin.get(f"/api/employee/{target['emp_id']}").json()
    assert abs(after["fixed"] - target["fixed"] * 1.02 * 1.03) < 3
    assert [e["event"] for e in after["events"][-2:]] == ["Annual revision", "Correction"]
    assert admin.put(f"/api/cycles/{rid}", json={"status": "open"}).status_code == 409


def test_admin_budget_controls(app):
    admin = client(app, "admin")
    new = admin.post("/api/cycles", json={"name": "Mid-year 2027", "effective_date": "2027-10-01", "eligibility_cutoff": "2027-03-31"}).json()
    cid = new["id"]
    detail = admin.get(f"/api/cycles/{cid}").json()
    assert detail["cycle"]["status"] == "draft" and len(detail["pools"]) == 55
    india_sales = next(p for p in detail["pools"] if p["country"] == "India" and p["function"] == "Sales")
    assert admin.put(f"/api/cycles/{cid}/pools", json=[{"country": "India", "function": "Sales", "budget_pct": 12}]).status_code == 200
    after = next(p for p in admin.get(f"/api/cycles/{cid}").json()["pools"] if p["country"] == "India" and p["function"] == "Sales")
    assert after["budget_pct"] == 12 and after["amount"] > india_sales["amount"]
    assert admin.put(f"/api/cycles/{cid}/pools", json=[{"country": "India", "function": "Sales", "owner": "india.hr"}]).status_code == 422
    assert admin.put(f"/api/cycles/{cid}", json={"matrix": {"rows": {"5": [9, 9, 9, 9, 9]}}}).status_code == 422


def test_budget_set_at_creation_rescale_and_delete(app):
    admin = client(app, "admin")
    preview = admin.get("/api/cycles/preview?cutoff=2026-09-30").json()["countries"]
    assert len(preview) == 11 and all(r["payroll"] > 0 for r in preview)
    flat = {r["country"]: 4.0 for r in preview}
    cid = admin.post("/api/cycles", json={"name": "Flat 4", "effective_date": "2027-07-01", "eligibility_cutoff": "2026-09-30",
                                          "country_budgets": flat}).json()["id"]
    pools = admin.get(f"/api/cycles/{cid}").json()["pools"]
    assert {p["budget_pct"] for p in pools} == {4.0}
    assert admin.post("/api/cycles", json={"name": "Bad", "effective_date": "2027-07-01", "eligibility_cutoff": "2026-09-30",
                                           "country_budgets": {"India": 45}}).status_code == 422
    assert admin.put(f"/api/cycles/{cid}", json={"total_budget": 50_000_000, "currency": "INR"}).status_code == 200
    assert abs(admin.get(f"/api/cycles/{cid}").json()["totals"]["amount"] - 50_000_000) < 5_000
    names = [c["name"] for c in admin.get("/api/cycles/summary").json()["cycles"]]
    assert "Flat 4" in names
    assert admin.post(f"/api/cycles/{cid}/delete", json={"confirm": "yes"}).status_code == 422
    assert client(app, "sales.head").post(f"/api/cycles/{cid}/delete", json={"confirm": "DELETE"}).status_code == 403
    assert admin.post(f"/api/cycles/{cid}/delete", json={"confirm": "DELETE"}).status_code == 200
    assert admin.get(f"/api/cycles/{cid}").status_code == 404
    assert "Flat 4" not in [c["name"] for c in admin.get("/api/cycles/summary").json()["cycles"]]
