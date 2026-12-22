import json
import secrets
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import analytics, rules

PASSWORD = secrets.token_urlsafe(12)
AS_OF = "2026-12-13"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    import os
    os.environ["PAYLENS_DB"] = str(tmp_path_factory.mktemp("db") / "test.db")
    from app.main import app as application
    from app.seed import seed
    seed(PASSWORD)
    return application


def client(app, user):
    c = TestClient(app)
    assert c.post("/api/login", json={"username": user, "password": PASSWORD}).status_code == 200
    return c


def person(**over):
    base = dict(country="Germany", state="", location="Berlin", skill_level="", nationality="German",
                birth_date="1990-01-01", weekly_hours=40, base=14.20 * 40 * 52, da=0, allowances=0, variable=0)
    return {**base, **over}


PACK = rules.load_rules()["rules"]


def test_rules_are_effective_dated():
    assert rules.statutory_findings(person(), PACK, date(2026, 12, 31)) == []
    found = rules.statutory_findings(person(), PACK, date(2027, 1, 1))
    assert found[0]["rule_id"] == "DE-MW-2027"


def test_highest_local_minimum_binds():
    nyc = person(country="United States", state="New York", location="New York City", base=16.5 * 40 * 52)
    found = rules.statutory_findings(nyc, PACK, date(2026, 12, 1))
    assert [f["rule_id"] for f in found] == ["US-NYC"]
    assert found[0]["annual_gap"] == pytest.approx(0.5 * 40 * 52)


def test_india_wage_share():
    e = person(country="India", base=400, da=0, allowances=600)
    found = rules.statutory_findings(e, PACK, date(2026, 1, 1))
    assert found[0]["wage_add_back"] == 100 and found[0]["severity"] == "warning"
    assert rules.statutory_findings({**e, "base": 500, "allowances": 500}, PACK, date(2026, 1, 1)) == []


def test_nationality_specific_rule():
    low = person(country="UAE", base=60_000, nationality="Emirati")
    assert rules.statutory_findings(low, PACK, date(2026, 6, 1))
    assert not rules.statutory_findings({**low, "nationality": "Indian"}, PACK, date(2026, 6, 1))


def test_data_routes_need_login(app):
    c = TestClient(app)
    for path in ("/api/meta", "/api/overview", "/api/explore", "/api/exceptions", "/api/exceptions.csv", "/api/equity", "/api/rules",
                 "/api/download/employees.csv", "/api/download/paylens_base_data.zip"):
        assert c.get(path).status_code == 401, path


def test_scope_cannot_be_widened_by_filters(app):
    c = client(app, "india.hr")
    assert [r["country"] for r in c.get("/api/overview").json()["countries"]] == ["India"]
    assert c.get("/api/overview?country=UAE").json()["countries"] == []
    assert {r["keys"][0] for r in c.get("/api/explore?group_by=country").json()["rows"]} == {"India"}
    assert "UAE" not in c.get("/api/exceptions.csv").text
    assert c.get("/api/audit").status_code == 403
    assert c.post("/api/import/ranges", files={"file": ("r.csv", b"a\n1\n")}).status_code == 403


def test_small_groups_hidden_for_analysts(app):
    rows = client(app, "india.hr").get("/api/explore?group_by=position,location").json()["rows"]
    small = [r for r in rows if r["headcount"] < analytics.MIN_GROUP]
    assert small and all(r.get("suppressed") and "median" not in r for r in small)


def test_overview_and_equity(app):
    c = client(app, "admin")
    countries = c.get(f"/api/overview?as_of={AS_OF}").json()["countries"]
    assert len(countries) == 11 and sum(x["breaches"] for x in countries) >= 25
    india = next(x for x in c.get(f"/api/equity?as_of={AS_OF}").json()["countries"] if x["country"] == "India")
    assert 2 < india["adjusted"]["gap"] < 10


def test_bad_input_is_rejected(app):
    c = client(app, "admin")
    assert c.get("/api/explore?group_by=password_hash").status_code == 422
    assert c.get("/api/overview?currency=XXX").status_code == 422
    assert c.get("/api/overview?as_of=tomorrow").status_code == 422


def test_import_with_hris_headers(app):
    c = client(app, "admin")
    csv_text = ("Employee ID,Employee Name,Work Country,City,Business Unit,Job Family,Job Title,Role,Band,Sex,DOB,DOJ,"
                "Standard Hours,Pay Currency,Basic Salary,Fixed Allowances\n"
                "X1,=cmd,India,Mumbai,Pharma,HR,Manager,HRBP,G4,F,01-02-1995,2022-06-01,48,inr,100000,900000\n"
                "X2,Bad Row,India,Mumbai,Pharma,HR,Manager,HRBP,G4,M,not-a-date,2022-06-01,48,INR,1,1\n")
    files = {"file": ("hris.csv", csv_text.encode())}
    preview = c.post("/api/import/preview", files=files).json()
    assert preview["mapping"]["emp_id"] == "Employee ID"
    data = {"mapping": json.dumps(preview["mapping"]), "mode": "replace"}
    refused = c.post("/api/import/commit", files=files, data=data).json()
    assert refused["imported"] == 0 and refused["errors"][0]["line"] == 3
    accepted = c.post("/api/import/commit", files=files, data={**data, "mode": "upsert"}).json()
    assert accepted["imported"] == 1 and accepted["rejected"] == 1
    assert "'=cmd" in c.get("/api/exceptions.csv").text


def test_login_throttle(app):
    c = TestClient(app)
    codes = [c.post("/api/login", json={"username": "nobody", "password": "wrong"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429


def test_only_planted_breaches_exist_in_demo_data(app):
    c = client(app, "admin")
    now = {x["country"]: x["breaches"] for x in c.get(f"/api/overview?as_of={AS_OF}").json()["countries"]}
    later = {x["country"]: x["breaches"] for x in c.get("/api/overview?as_of=2027-05-01").json()["countries"]}
    assert 6 <= now["India"] <= 8 and now["UAE"] == 3 and 3 <= now["United Kingdom"] <= 10 and 3 <= now["United States"] <= 10
    assert later["Germany"] >= now["Germany"] + 3


def test_missing_minimum_rule_is_reported_not_passed(app):
    rows = {x["country"]: x for x in client(app, "admin").get(f"/api/overview?as_of={AS_OF}").json()["countries"]}
    assert rows["India"]["not_checked"] > 0 and rows["Germany"]["not_checked"] == 0


def test_eu_rules_follow_dates():
    fr = person(country="France", location="Paris", weekly_hours=35, base=12.40 * 35 * 52)
    assert not rules.statutory_findings(fr, PACK, date(2026, 11, 30))
    assert rules.statutory_findings(fr, PACK, date(2026, 12, 1))[0]["rule_id"] == "FR-SMIC-2026-12"
    ie = person(country="Ireland", location="Dublin", weekly_hours=39, base=14.50 * 39 * 52)
    assert not rules.statutory_findings(ie, PACK, date(2026, 12, 13))
    assert rules.statutory_findings(ie, PACK, date(2027, 1, 1))
    es = person(country="Spain", location="Madrid", base=16_800)
    found = rules.statutory_findings(es, PACK, date(2026, 6, 1))
    assert found[0]["unit"] == "per year" and found[0]["annual_gap"] == 294
    young = person(country="Netherlands", location="Amsterdam", birth_date="2007-01-01", base=10 * 40 * 52)
    assert not rules.statutory_findings(young, PACK, date(2026, 12, 1))


def test_eu_region_and_directive_flags(app):
    c = client(app, "admin")
    eu = {x["country"] for x in c.get(f"/api/overview?region=European Union&as_of={AS_OF}").json()["countries"]}
    assert eu == {"Germany", "France", "Netherlands", "Spain", "Ireland", "Poland"}
    equity = {x["country"]: x for x in c.get(f"/api/equity?as_of={AS_OF}").json()["countries"]}
    assert equity["France"]["eu"] and equity["France"]["reporting_required"]
    assert equity["Ireland"]["eu"] and not equity["Ireland"]["reporting_required"]
    assert not equity["United Kingdom"]["eu"]


def test_downloads_are_raw_scoped_and_reimportable(app):
    import csv, io, zipfile
    admin, india = client(app, "admin"), client(app, "india.hr")
    rows = list(csv.DictReader(io.StringIO(admin.get("/api/download/employees.csv").text)))
    assert len(rows) >= 1400 and list(rows[0])[:3] == ["emp_id", "name", "country"]
    india_rows = list(csv.DictReader(io.StringIO(india.get("/api/download/employees.csv").text)))
    assert india_rows and {r["country"] for r in india_rows} == {"India"}
    assert {r["country"] for r in csv.DictReader(io.StringIO(india.get("/api/download/pay_ranges.csv").text))} == {"India"}
    archive = zipfile.ZipFile(io.BytesIO(india.get("/api/download/paylens_base_data.zip").content))
    assert set(archive.namelist()) == {"employees.csv", "pay_history.csv", "pay_ranges.csv", "modelled_ranges.csv", "role_profiles.csv", "exchange_rates.csv", "statutory_rules.json", "README.txt"}
    assert india.get("/api/download/../../paylens.db").status_code == 404
    preview = admin.post("/api/import/preview", files={"file": ("e.csv", admin.get("/api/download/employees.csv").content)}).json()
    assert set(preview["mapping"]) == {f["name"] for f in preview["fields"]}
    assert any(r["action"] == "download" for r in admin.get("/api/audit").json()["rows"])


def test_compa_ratio_follows_metric(app):
    c = client(app, "admin")
    get = lambda m: c.get(f"/api/explore?group_by=country&country=India&metric={m}").json()["rows"][0]["compa"]
    assert abs(get("fixed") - 1.03) <= 0.015 and abs(get("total") - 1.14) <= 0.015 and get("base") is None
