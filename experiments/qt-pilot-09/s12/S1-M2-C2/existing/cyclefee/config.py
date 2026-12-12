"""料金表と設定（config）の検査。"""

CATEGORIES = {"city": 189, "electric": 238, "cargo": 267, "kids": 84}  # bike → 1区間（15分）あたりの単価（円）

DEFAULTS = {
    "rates": {},
}


def _int(value, low, high=None):
    return isinstance(value, int) and not isinstance(value, bool) and value >= low and (high is None or value <= high)


def _valid(key, value):
    if key == "rates":
        return isinstance(value, dict) and all(k in CATEGORIES and _int(v, 1) for k, v in value.items())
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
