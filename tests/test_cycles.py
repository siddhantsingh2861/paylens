import pytest

from tests.test_app import PASSWORD, client


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    import os
    os.environ["PAYLENS_DB"] = str(tmp_path_factory.mktemp("cycles") / "test.db")
    from app.main import app as application
    from app.seed import seed
    seed(PASSWORD)
    return application


def cycle_of(c, kind, status=None):
    return next(x["id"] for x in c.get("/api/cycles").json() if x["kind"] == kind and (status is None or x["status"] == status))


def test_statutory_top_ups_block_until_funded(app):
    admin, hr = client(app, "admin"), client(app, "hr.head")
    rid = cycle_of(admin, "salary_review")
    detail = admin.get(f"/api/cycles/{rid}").json()
    stat = detail["statutory"]
    assert stat["state"] == "pending" and stat["people"] > 0 and stat["total_inr"] > 0
    assert stat["window"][0] == detail["cycle"]["effective_date"]
    pool = next(p for p in detail["pools"] if p["country"] == "Germany" and p["function"] == "HR")
    assert pool["statutory"]["people"] > 0
    sheet = hr.get(f"/api/cycles/{rid}/worksheet?country=Germany&function=HR").json()
    assert any(r["floors"] for r in sheet["rows"])
    body = {"country": "Germany", "function": "HR", "rows": [{"emp_id": r["emp_id"], "merit_pct": r["guideline"]} for r in sheet["rows"]]}
    assert hr.put(f"/api/cycles/{rid}/proposals", json=body).status_code == 200
    action = {"country": "Germany", "function": "HR", "action": "submit"}
    assert hr.post(f"/api/cycles/{rid}/pools/action", json=action).json()["status"] == "submitted"
    blocked = admin.post(f"/api/cycles/{rid}/pools/action", json={**action, "action": "approve"})
    assert blocked.status_code == 409 and "compliance budget" in blocked.json()["detail"].lower()
    assert hr.post(f"/api/cycles/{rid}/compliance/approve").status_code == 403
    approved = admin.post(f"/api/cycles/{rid}/compliance/approve").json()["approved"]
    assert approved["people"] == admin.get(f"/api/cycles/{rid}").json()["statutory"]["people"]
    assert admin.get(f"/api/cycles/{rid}").json()["statutory"]["state"] == "approved"
    assert admin.post(f"/api/cycles/{rid}/pools/action", json={**action, "action": "approve"}).json()["status"] == "approved"
    letters = admin.get(f"/api/letters/{rid}?country=Germany&function=HR")
    assert letters.status_code == 200 and "statutory minimum" in letters.text and "Draft" in letters.text


def test_warnings_and_equity_do_not_block(app):
    admin = client(app, "admin")
    stat = admin.get(f"/api/cycles/{cycle_of(admin, 'salary_review')}").json()["statutory"]
    countries = {w["country"] for w in stat["warnings"]}
    assert {"India", "Saudi Arabia"} <= countries
    assert all(len(w["ids"]) <= 6 for w in stat["warnings"])
    eq = {r["country"]: r for r in stat["equity"]}
    assert eq["Germany"]["eu"] and not eq["India"]["eu"]
    assert all(abs(r["change"] - round(r["after"] - r["before"], 1)) <= 0.11 for r in stat["equity"])


def test_bonus_cycle_from_creation_to_payout(app):
    admin, fin = client(app, "admin"), client(app, "finance.head")
    bad = admin.post("/api/cycles", json={"name": "Bad", "kind": "bonus", "effective_date": "2027-06-30", "eligibility_cutoff": "2027-03-31",
                                          "settings": {"company_factor": 3}})
    assert bad.status_code == 422
    preview = admin.get("/api/cycles/preview?cutoff=2027-03-31&kind=bonus&company_factor=0.9").json()
    assert all(r["default_pct"] == 90 for r in preview["countries"])
    cid = admin.post("/api/cycles", json={"name": "Test bonus", "kind": "bonus", "effective_date": "2027-06-30", "eligibility_cutoff": "2027-03-31",
                                          "settings": {"company_factor": 0.9}, "stages": {"propose_by": "2027-05-15"}}).json()["id"]
    assert all(c["id"] != cid for c in fin.get("/api/cycles").json())
    assert admin.put(f"/api/cycles/{cid}", json={"status": "open"}).status_code == 200
    sheet = fin.get(f"/api/cycles/{cid}/worksheet?country=India&function=Finance").json()
    rows = sheet["rows"]
    assert rows and all("target" in r and "award_pct" in r for r in rows)
    top = max(rows, key=lambda r: r["rating"] or 0)
    assert top["guideline"] > min(r["guideline"] for r in rows)
    assert fin.put(f"/api/cycles/{cid}/proposals", json={"country": "India", "function": "Finance", "rows": [{"emp_id": top["emp_id"], "award_pct": 250}]}).status_code == 422
    body = {"country": "India", "function": "Finance", "rows": [{"emp_id": r["emp_id"], "award_pct": r["guideline"]} for r in rows]}
    assert fin.put(f"/api/cycles/{cid}/proposals", json=body).status_code == 200
    pool = next(p for p in admin.get(f"/api/cycles/{cid}").json()["pools"] if p["country"] == "India" and p["function"] == "Finance")
    assert abs(pool["spent"] - sum(r["target"] * r["guideline"] / 100 for r in rows)) < len(rows)
    action = {"country": "India", "function": "Finance", "action": "submit"}
    assert fin.post(f"/api/cycles/{cid}/pools/action", json=action).status_code == 200
    assert admin.post(f"/api/cycles/{cid}/pools/action", json={**action, "action": "approve"}).status_code == 200
    calib = admin.get(f"/api/cycles/{cid}/calibration").json()
    assert calib["labels"] == ["All"] and len(calib["grid"]) == 5
    assert admin.put(f"/api/cycles/{cid}", json={"status": "closed"}).status_code == 200
    before = admin.get(f"/api/employee/{top['emp_id']}").json()
    assert admin.post(f"/api/cycles/{cid}/apply", json={"confirm": "APPLY"}).json()["applied"] == len(rows)
    after = admin.get(f"/api/employee/{top['emp_id']}").json()
    assert after["fixed"] == before["fixed"]
    award = next(a for a in after["awards"] if a["cycle"] == "Test bonus")
    assert abs(award["amount"] - top["target"] * top["guideline"] / 100) < 2
    letter = fin.get(f"/api/letters/{cid}?emp_id={top['emp_id']}")
    assert letter.status_code == 200 and "Your bonus" in letter.text


def test_lti_grants_vest(app):
    admin = client(app, "admin")
    lid = cycle_of(admin, "lti", "applied")
    p = next(r for r in admin.get(f"/api/cycles/{lid}/worksheet?country=India&function=Technology").json()["rows"] if r["award_pct"])
    grant = next(a for a in admin.get(f"/api/employee/{p['emp_id']}").json()["awards"] if a["kind"] == "lti")
    assert len(grant["vesting"]) == 3 and abs(sum(v["amount"] for v in grant["vesting"]) - grant["amount"]) <= 3


def test_off_cycle_requests(app):
    admin, tech, sales = client(app, "admin"), client(app, "tech.head"), client(app, "sales.head")
    data = admin.get("/api/requests?status=pending").json()
    blocked = next(r for r in data["rows"] if r["blocked"])
    assert blocked["country"] == "Germany"
    assert admin.post(f"/api/requests/{blocked['id']}/decide", json={"decision": "approve"}).status_code == 409
    assert admin.post(f"/api/requests/{blocked['id']}/decide", json={"decision": "reject"}).status_code == 422
    assert admin.post(f"/api/requests/{blocked['id']}/decide", json={"decision": "reject", "note": "Raise it to meet the 2027 minimum"}).status_code == 200
    assert client(app, "india.hr").post(f"/api/requests/{blocked['id']}/decide", json={"decision": "approve"}).status_code == 403
    assert {r["function"] for r in tech.get("/api/requests").json()["rows"]} == {"Technology"}
    sales_person = sales.get("/api/employees?page=1").json()["rows"][0]["emp_id"]
    new = {"emp_id": sales_person, "type": "Retention", "pct": 6, "effective_date": "2027-01-01", "reason": "Counter-offer from a competitor"}
    assert tech.post("/api/requests", json=new).status_code == 404
    assert sales.post("/api/requests", json={**new, "reason": "short"}).status_code == 422
    rid = sales.post("/api/requests", json=new).json()["id"]
    assert sales.post("/api/requests", json=new).status_code == 409
    before = admin.get(f"/api/employee/{sales_person}").json()
    view = next(r for r in admin.get("/api/requests").json()["rows"] if r["id"] == rid)
    if not view["blocked"]:
        assert admin.post(f"/api/requests/{rid}/decide", json={"decision": "approve"}).json()["status"] == "approved"
        after = admin.get(f"/api/employee/{sales_person}").json()
        assert abs(after["fixed"] - before["fixed"] * 1.06) < 3 and after["events"][-1]["event"] == "Correction"


def test_home_by_role(app):
    admin = client(app, "admin").get("/api/home").json()
    assert admin["cycles"] and all(c["status"] != "applied" for c in admin["cycles"])
    assert admin["compliance"]["next_effective"] and admin["health"]["people"] > 1000
    analyst = client(app, "india.hr").get("/api/home").json()
    assert analyst["cycles"] == [] and analyst["health"]["people"] < admin["health"]["people"]
    assert client(app, "sales.head").get("/api/home").status_code == 403
    assert client(app, "sales.head").get(f"/api/cycles/1/calibration").status_code == 403
