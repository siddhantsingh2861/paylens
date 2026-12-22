import csv
import io
import math
from datetime import datetime

from .db import EMPLOYEE_FIELDS

MAX_BYTES = 10 * 1024 * 1024

SYNONYMS = {
    "emp_id": ["employee id", "employee code", "person id", "worker id", "personnel number", "user id"],
    "name": ["employee name", "full name", "worker"],
    "country": ["work country", "legal entity country"],
    "state": ["work state", "province"],
    "location": ["work location", "city", "office"],
    "bu": ["business unit", "division"],
    "function": ["job family", "department"],
    "designation": ["job title", "title"],
    "position": ["position title", "role", "job profile"],
    "grade": ["band", "job level", "pay grade", "compensation grade"],
    "gender": ["sex"],
    "nationality": ["citizenship"],
    "birth_date": ["date of birth", "dob"],
    "hire_date": ["date of joining", "doj", "joining date", "original hire date"],
    "skill_level": ["skill category"],
    "weekly_hours": ["scheduled weekly hours", "standard hours"],
    "currency": ["pay currency", "currency code"],
    "base": ["basic", "basic salary", "annual basic", "base salary"],
    "da": ["dearness allowance"],
    "allowances": ["fixed allowances", "total allowances"],
    "variable": ["target bonus", "variable pay", "annual variable"],
    "rating": ["performance rating"],
}
GENDERS = {"f": "Female", "female": "Female", "m": "Male", "male": "Male"}
DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y")


def _norm(text):
    return " ".join(str(text).lower().replace("_", " ").split())


def suggest_mapping(headers):
    lookup = {_norm(h): h for h in headers}
    mapping = {}
    for field in EMPLOYEE_FIELDS:
        for candidate in [field, *SYNONYMS.get(field, [])]:
            if _norm(candidate) in lookup:
                mapping[field] = lookup[_norm(candidate)]
                break
    return mapping


def read_csv(content: bytes):
    if len(content) > MAX_BYTES:
        raise ValueError("File is larger than 10 MB")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError("Upload a UTF-8 CSV file") from exc
    if not reader.fieldnames or not rows:
        raise ValueError("The file has no data rows")
    return reader.fieldnames, rows


def _parse(kind, value):
    if kind == "number":
        number = float(value.replace(",", ""))
        if not math.isfinite(number) or number < 0:
            raise ValueError("must be zero or more")
        return number
    if kind == "date":
        for fmt in DATE_FORMATS:
            try:
                return datetime.strptime(value, fmt).date().isoformat()
            except ValueError:
                pass
        raise ValueError("use YYYY-MM-DD or DD-MM-YYYY")
    return value


def validate(rows, mapping, currencies):
    missing = [f for f, (_, required) in EMPLOYEE_FIELDS.items() if required and f not in mapping]
    if missing:
        raise ValueError("Missing columns for: " + ", ".join(missing))
    good, errors, seen = [], [], set()
    for line, row in enumerate(rows, start=2):
        record, problems = {}, []
        for field, (kind, required) in EMPLOYEE_FIELDS.items():
            raw = (row.get(mapping.get(field, ""), "") or "").strip()
            if not raw:
                record[field] = 0.0 if kind == "number" else ""
                if required:
                    problems.append(f"{field} is blank")
                continue
            try:
                record[field] = _parse(kind, raw)
            except ValueError as exc:
                problems.append(f"{field}: {exc}")
        record["gender"] = GENDERS.get(str(record.get("gender", "")).lower(), "Other / undisclosed")
        record["currency"] = str(record.get("currency", "")).upper()
        if record["currency"] and record["currency"] not in currencies:
            problems.append(f"no exchange rate for currency {record['currency']}")
        if record.get("weekly_hours") == 0:
            problems.append("weekly_hours must be above zero")
        if record.get("emp_id") in seen:
            problems.append("duplicate emp_id")
        seen.add(record.get("emp_id"))
        if problems:
            errors.append({"line": line, "problems": problems})
        else:
            good.append(record)
    return good, errors


def csv_safe(value):
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value
