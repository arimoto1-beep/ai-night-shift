"""設定ファイル（TOML）の読み込みと検査。"""

import re
import tomllib

TOP_KEYS = ("income_categories", "transfer_keywords", "rules", "budget")
RULE_KEYS = ("category", "contains", "regex")


class ConfigError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def _str_list(value):
    return isinstance(value, list) and all(isinstance(v, str) and v for v in value)


def validate(data):
    errors = []
    for key in data:
        if key not in TOP_KEYS:
            errors.append(f"{key}: 知らないキーです")
    for key in ("income_categories", "transfer_keywords"):
        if key in data and not _str_list(data[key]):
            errors.append(f"{key}: 空でない文字列の配列にしてください")
    rules = data.get("rules", [])
    if not isinstance(rules, list) or not all(isinstance(r, dict) for r in rules):
        errors.append("rules: 規則の配列にしてください")
        rules = []
    for n, rule in enumerate(rules, 1):
        where = f"rules[{n}]"
        for key in rule:
            if key not in RULE_KEYS:
                errors.append(f"{where}.{key}: 知らないキーです")
        cat = rule.get("category")
        if not isinstance(cat, str) or not cat:
            errors.append(f"{where}: category（空でない文字列）がありません")
        if "contains" not in rule and "regex" not in rule:
            errors.append(f"{where}: contains か regex が必要です")
        if "contains" in rule and not _str_list(rule["contains"]):
            errors.append(f"{where}.contains: 空でない文字列の配列にしてください")
        if "regex" in rule:
            if not isinstance(rule["regex"], str):
                errors.append(f"{where}.regex: 文字列にしてください")
            else:
                try:
                    re.compile(rule["regex"])
                except re.error as exc:
                    errors.append(f"{where}.regex: 正規表現として正しくありません（{exc}）")
    budget = data.get("budget", {})
    if not isinstance(budget, dict):
        errors.append("budget: 表にしてください")
        budget = {}
    for cat, value in budget.items():
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            errors.append(f"budget.{cat}: 正の整数にしてください")
    return errors


def load(path):
    """設定を読み、検査して辞書を返す。誤りがあれば ConfigError。path が None なら既定の設定。"""
    if path is None:
        data = {}
    else:
        try:
            with open(path, "rb") as f:
                data = tomllib.load(f)
        except OSError as exc:
            raise ConfigError([f"TOML: 読めません（{exc.strerror}）"]) from None
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError([f"TOML: TOML として読めません（{exc}）"]) from None
        errors = validate(data)
        if errors:
            raise ConfigError(errors)
    return {"income_categories": data.get("income_categories", ["収入"]),
            "transfer_keywords": data.get("transfer_keywords", []),
            "rules": data.get("rules", []), "budget": data.get("budget"),
            "has_budget": "budget" in data}
