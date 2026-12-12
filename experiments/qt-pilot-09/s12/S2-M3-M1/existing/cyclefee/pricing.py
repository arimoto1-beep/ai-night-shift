"""1件の利用記録の料金。"""

from .config import settings


def compute_fee(record, config=None):
    """記録1件の料金（円、整数）。"""
    s = settings(config)
    units = record["blocks"]
    amount = s["rates"][record["bike"]] * units
    if s["cap"] is not None:
        amount = min(amount, s["cap"])
    amount = max(0, amount - s["rates"][record["bike"]] * s["free_units"])
    percent = s["tier_discounts"].get(record.get("tier", "standard"), 0)
    amount = round(amount * (100 - percent) / 100)
    return amount
