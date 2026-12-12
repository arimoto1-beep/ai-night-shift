"""設定の検査と既定値。"""

DEFAULTS = {"tolerance_sec": 120, "fingerprint_threshold": 0.6, "min_segments": 3, "prefer_channels": []}


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate_config(config):
    if not isinstance(config, dict):
        return ["config:not_dict"]
    errors = []
    for key, value in config.items():
        if key == "tolerance_sec":
            ok = _is_int(value) and value >= 0
        elif key == "fingerprint_threshold":
            ok = (_is_int(value) or isinstance(value, float)) and 0 < value <= 1
        elif key == "min_segments":
            ok = _is_int(value) and value >= 1
        elif key == "prefer_channels":
            ok = (isinstance(value, list) and all(isinstance(c, str) and c.strip() for c in value)
                  and len(set(value)) == len(value))
        else:
            errors.append(f"unknown_key:{key}")
            continue
        if not ok:
            errors.append(f"{key}:invalid")
    return errors


def resolve(config):
    config = {} if config is None else config
    errors = validate_config(config)
    if errors:
        raise ValueError(", ".join(errors))
    return {**DEFAULTS, **config}
