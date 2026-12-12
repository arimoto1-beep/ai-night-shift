"""料金表と設定（config）の検査。"""

CATEGORIES = {"city": 123, "electric": 286, "cargo": 151, "kids": 157}  # bike → 1区間（15分）あたりの単価（円）
TIERS = ("standard", "bronze", "platinum")

DEFAULTS = {
    "rates": {},
    "free_units": 0,
    "cap": None,
    "tier_discounts": {},
    "volume_from": 3,
    "volume_percent": 0,
    "round_to": 1,
    "minimum_charge": 0,
}


def _int(value, low, high=None):
    return isinstance(value, int) and not isinstance(value, bool) and value >= low and (high is None or value <= high)


def _valid(key, value):
    if key == "rates":
        return isinstance(value, dict) and all(k in CATEGORIES and _int(v, 1) for k, v in value.items())
    if key == "free_units":
        return _int(value, 0)
    if key == "cap":
        return value is None or _int(value, 1)
    if key == "tier_discounts":
        return isinstance(value, dict) and all(k in TIERS[1:] and _int(v, 0, 100) for k, v in value.items())
    if key == "volume_from":
        return _int(value, 2)
    if key == "volume_percent":
        return _int(value, 0, 100)
    if key == "round_to":
        return _int(value, 1)
    if key == "minimum_charge":
        return _int(value, 0)
    return False


def validate_config(config):
    """設定の誤りのコードのリスト（誤りがなければ空）。"""
    if not isinstance(config, dict):
        return ["config:not_dict"]
    errors = []
    for key, value in config.items():
        if key not in DEFAULTS:
            errors.append(f"unknown_key:{key}")
        elif not _valid(key, value):
            errors.append(f"{key}:invalid")
    return errors


def settings(config=None):
    """検査した設定に既定値を補ったもの。誤りがあれば ValueError。"""
    if config is None:
        config = {}
    errors = validate_config(config)
    if errors:
        raise ValueError(", ".join(errors))
    merged = dict(DEFAULTS)
    merged.update(config)
    merged["rates"] = {**CATEGORIES, **merged["rates"]}
    return merged
