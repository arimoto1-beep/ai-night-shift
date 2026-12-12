"""請求の集計。"""

from .config import settings
from .loader import load_records
from .pricing import compute_fee


def bill(text, config=None):
    """入力の文字列から請求の結果を作る。"""
    s = settings(config)
    loaded = load_records(text)
    records = loaded["records"]
    volume = _volume_targets(records, s)
    lines = []
    for record in records:
        fee = compute_fee(record, config)
        discounted = record["rental_id"] in volume
        if discounted:
            fee = fee * (100 - s["volume_percent"]) // 100
        fee = fee // s["round_to"] * s["round_to"]
        line = {"rental_id": record["rental_id"], "studio": record["studio"], "date": record["date"], "fee": fee}
        line["volume"] = discounted
        lines.append(line)
    customers = []
    for customer in sorted({line["studio"] for line in lines}):
        mine = [line for line in lines if line["studio"] == customer]
        subtotal = sum(line["fee"] for line in mine)
        entry = {"studio": customer, "count": len(mine), "total": subtotal}
        entry["adjustment"] = max(0, s["minimum_charge"] - subtotal)
        entry["total"] = subtotal + entry["adjustment"]
        customers.append(entry)
    stats = {"records": len(records), "invalid": len(loaded["invalid"]), "customers": len(customers),
             "total": sum(entry["total"] for entry in customers)}
    stats["volume_lines"] = sum(line["volume"] for line in lines)
    return {"lines": lines, "customers": customers, "invalid": loaded["invalid"], "stats": stats}


def _volume_targets(records, s):
    """同じ studio・同じ月の記録を date・rental_id の順に数え、volume_from 件目以降の rental_id の集合。"""
    if s["volume_percent"] == 0:
        return set()
    counts, targets = {}, set()
    for record in sorted(records, key=lambda r: (r["date"], r["rental_id"])):
        key = (record["studio"], record["date"][:4])
        counts[key] = counts.get(key, 0) + 1
        if counts[key] >= s["volume_from"]:
            targets.add(record["rental_id"])
    return targets
