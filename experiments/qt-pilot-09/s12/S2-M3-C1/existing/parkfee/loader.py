"""利用記録（タブ区切り）の読み込み。"""

import datetime
import re

from .config import CATEGORIES
from .config import TIERS

COLUMNS = ["ticket_id", "account", "zone", "date", "hours"]
TIER_COLUMN = "tier"


def _header(raw):
    names = [name.strip() for name in raw.split("\t")]
    if names != COLUMNS and names != COLUMNS + [TIER_COLUMN]:
        raise ValueError("header does not match")
    return names


def _is_date(text):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return False
    try:
        datetime.date(int(text[:4]), int(text[5:7]), int(text[8:]))
    except ValueError:
        return False
    return True


def _check(row, seen):
    if not row["ticket_id"] or row["ticket_id"] in seen:
        return "duplicate_id"
    if not row["account"]:
        return "empty_customer"
    if row["zone"] not in CATEGORIES:
        return "bad_category"
    if not _is_date(row["date"]):
        return "bad_date"
    if not re.fullmatch(r"[0-9]+", row["hours"]) or int(row["hours"]) == 0:
        return "bad_units"
    if TIER_COLUMN in row and row[TIER_COLUMN] and row[TIER_COLUMN] not in TIERS:
        return "bad_tier"
    return None


def load_records(text):
    """{"records": [...], "invalid": [...]} を返す。"""
    records, invalid, seen = [], [], set()
    header = None
    for number, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if header is None:
            header = _header(raw)
            continue
        values = [value.strip() for value in raw.split("\t")]
        if len(values) != len(header):
            invalid.append({"line": number, "reason": "column_count"})
            continue
        row = dict(zip(header, values))
        reason = _check(row, seen)
        seen.add(row["ticket_id"])
        if reason:
            invalid.append({"line": number, "reason": reason})
            continue
        seen.add(row["ticket_id"])
        record = {"ticket_id": row["ticket_id"], "account": row["account"], "zone": row["zone"], "date": row["date"],
                  "hours": int(row["hours"])}
        if TIER_COLUMN in row:
            record["tier"] = row[TIER_COLUMN] or "standard"
        records.append(record)
    if header is None:
        raise ValueError("header is missing")
    return {"records": records, "invalid": invalid}
