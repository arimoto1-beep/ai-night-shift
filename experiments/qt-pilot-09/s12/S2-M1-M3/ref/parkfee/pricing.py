"""1件の利用記録の料金。"""

from .config import settings


def compute_fee(record, config=None):
    """記録1件の料金（円、整数）。"""
    s = settings(config)
    units = record["hours"]
    units = max(0, units - s["free_units"])
    amount = s["rates"][record["zone"]] * units
    if s["cap"] is not None:
        amount = min(amount, s["cap"])
    percent = s["tier_discounts"].get(record.get("tier", "standard"), 0)
    amount = amount * (100 - percent) // 100
    return amount
