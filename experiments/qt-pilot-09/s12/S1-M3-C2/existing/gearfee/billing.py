"""請求の集計。"""

from .config import settings
from .loader import load_records
from .pricing import compute_fee


def bill(text, config=None):
    """入力の文字列から請求の結果を作る。"""
    s = settings(config)
    loaded = load_records(text)
    records = loaded["records"]
    lines = []
    for record in records:
        fee = compute_fee(record, config)
        line = {"rental_id": record["rental_id"], "studio": record["studio"], "date": record["date"], "fee": fee}
        lines.append(line)
    customers = []
    for customer in sorted({line["studio"] for line in lines}):
        mine = [line for line in lines if line["studio"] == customer]
        subtotal = sum(line["fee"] for line in mine)
        entry = {"studio": customer, "count": len(mine), "total": subtotal}
        customers.append(entry)
    stats = {"records": len(records), "invalid": len(loaded["invalid"]), "customers": len(customers),
             "total": sum(entry["total"] for entry in customers)}
    return {"lines": lines, "customers": customers, "invalid": loaded["invalid"], "stats": stats}
