"""1件の利用記録の料金。"""

from .config import settings


def compute_fee(record, config=None):
    """記録1件の料金（円、整数）。"""
    s = settings(config)
    units = record["pallet_days"]
    amount = s["rates"][record["shelf"]] * units
    return amount
