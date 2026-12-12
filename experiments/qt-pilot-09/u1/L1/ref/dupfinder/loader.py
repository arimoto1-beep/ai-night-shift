"""録画の一覧の読み込みと無効な行の判定。"""

import re
from datetime import datetime

COLUMNS = ["file_id", "file_name", "size_mb", "duration_sec", "recorded_at", "channel", "title"]
DIGITS = re.compile(r"[0-9]+")
DATETIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}")


def _size(text):
    try:
        value = float(text)
    except ValueError:
        return None
    return value if 0 < value < float("inf") else None


def _duration(text):
    return int(text) if DIGITS.fullmatch(text) and int(text) > 0 else None


def _datetime_ok(text):
    if not DATETIME.fullmatch(text):
        return False
    try:
        datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return False
    return True


def load_recordings(text):
    records, invalid, seen = [], [], set()
    header_seen = False
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = [f.strip() for f in line.split("\t")]
        if not header_seen:
            if fields != COLUMNS:
                raise ValueError("header")
            header_seen = True
            continue
        reason = None
        if len(fields) != len(COLUMNS):
            reason = "column_count"
        else:
            row = dict(zip(COLUMNS, fields))
            size, duration = _size(row["size_mb"]), _duration(row["duration_sec"])
            if row["file_id"] == "" or row["file_id"] in seen:
                reason = "duplicate_id"
            elif size is None:
                reason = "bad_size"
            elif duration is None:
                reason = "bad_duration"
            elif not _datetime_ok(row["recorded_at"]):
                reason = "bad_datetime"
            elif row["title"] == "":
                reason = "empty_title"
        if reason:
            invalid.append({"line": number, "reason": reason})
            continue
        seen.add(row["file_id"])
        records.append({"file_id": row["file_id"], "file_name": row["file_name"], "size_mb": size,
                        "duration_sec": duration, "recorded_at": row["recorded_at"], "channel": row["channel"],
                        "title": row["title"]})
    if not header_seen:
        raise ValueError("header")
    return {"records": records, "invalid": invalid}
