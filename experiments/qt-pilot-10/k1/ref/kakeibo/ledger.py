"""台帳（JSON）と分類。"""

import json
import os
import re
import unicodedata


class LedgerError(Exception):
    pass


def norm(text):
    return unicodedata.normalize("NFKC", text).casefold()


def classify(desc, amount, config):
    key = norm(desc)
    if any(norm(k) in key for k in config["transfer_keywords"]):
        return "振替"
    nfkc = unicodedata.normalize("NFKC", desc)
    for rule in config["rules"]:
        if any(norm(c) in key for c in rule.get("contains", [])):
            return rule["category"]
        if "regex" in rule and re.search(rule["regex"], nfkc):
            return rule["category"]
    return "収入" if amount > 0 else "未分類"


class Ledger:
    def __init__(self, path):
        self.path = path
        self.entries, self.next_id = [], 1
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                self.entries, self.next_id = data["entries"], data["next_id"]
            except (OSError, ValueError, KeyError, TypeError):
                raise LedgerError(f"台帳を読めません: {path}") from None

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"next_id": self.next_id, "entries": self.entries}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def add(self, account, date, desc, amount, category):
        entry = {"id": self.next_id, "date": date.isoformat(), "account": account, "description": desc,
                 "amount": amount, "category": category, "manual": False}
        self.next_id += 1
        self.entries.append(entry)
        return entry

    def count(self, account, date, amount, desc):
        d = date.isoformat()
        return sum(1 for e in self.entries if e["account"] == account and e["date"] == d
                   and e["amount"] == amount and e["description"] == desc)

    def get(self, entry_id):
        return next((e for e in self.entries if e["id"] == entry_id), None)

    def month(self, ym):
        return sorted((e for e in self.entries if e["date"][:7] == ym), key=lambda e: (e["date"], e["id"]))
