"""平面バックログ：Item・Decision・並び順・原文との対応。ファイルのみ。状態を書き換えるのはこのモジュールの関数だけ。"""
import json
import re
from pathlib import Path

from . import fsutil
from .fsutil import StoreError, append_event, claim_number, iso, read_json, utc_now, write_json_atomic

KINDS = ("develop", "investigate", "verify", "other")
NEEDS = ("text_only", "external_info", "file_survey", "workspace_files", "code_exec")   # 仕事に必要な能力（AI の判断。権限の付与ではない）
USER_CATEGORIES = ("purpose", "usage", "expectation", "constraint", "priority")  # 利用者が答えられる内容


class Backlog:
    def __init__(self, data):
        self.data = Path(data)
        self.items_dir = self.data / "items"
        self.dec_dir = self.data / "decisions"
        self.org_dir = self.data / "organized"
        self.orphan_dir = self.data / "orphans"
        self.order_file = self.data / "backlog_order.json"

    # ---- Item ----
    def _next(self, d, prefix):
        d.mkdir(parents=True, exist_ok=True)
        nums = [int(m.group(1)) for p in d.glob(f"{prefix}*.json") if (m := re.fullmatch(prefix + r"(\d+)\.json", p.name))]
        return f"{prefix}{claim_number(self.data, prefix, nums):03d}"      # 排他的作成で取る（同時の採番で、同じ番号にならない）

    def new_item_id(self):
        return self._next(self.items_dir, "T")

    def new_decision_id(self):
        return self._next(self.dec_dir, "D")

    def save_item(self, item):
        write_json_atomic(self.items_dir / f"{item['id']}.json", item)

    def get_item(self, iid):
        p = self.items_dir / f"{iid}.json"
        if not p.exists():
            raise StoreError(f"該当する仕事がありません: {iid}")
        return read_json(p)

    def items(self):
        if not self.items_dir.exists():
            return []
        return [read_json(p) for p in sorted(self.items_dir.glob("T*.json"))]

    def resolve_item(self, ref):
        ref = ref.upper()
        if re.fullmatch(r"T?\d+", ref):
            ref = "T" + ref.lstrip("T").zfill(3)
        self.get_item(ref)
        return ref

    # ---- Decision ----
    def save_decision(self, d):
        write_json_atomic(self.dec_dir / f"{d['id']}.json", d)

    def decisions(self, state=None):
        if not self.dec_dir.exists():
            return []
        out = [read_json(p) for p in sorted(self.dec_dir.glob("D*.json"))]
        return [d for d in out if state is None or d["state"] == state]

    def answer(self, did, text):
        did = did.upper()
        p = self.dec_dir / f"{did}.json"
        if not p.exists():
            raise StoreError(f"該当する質問がありません: {did}")
        d = read_json(p)
        if d["state"] != "open":
            raise StoreError("すでに回答済みです")
        d.update(state="answered", answer=text, answered_utc=iso(utc_now()))
        self.save_decision(d)
        item = self.get_item(d["item"])
        item.setdefault("clarifications", []).append({"decision": did, "question": d["text"], "answer": text})
        self.refresh_state(item)
        self.save_item(item)
        append_event(self.data, "decision_answered", id=did, item=item["id"])
        return d

    def refresh_state(self, item):
        if item["state"] in ("cancelled", "merged", "running"):
            return
        if item["state"] == "held" and (item.get("hold") or {}).get("kind") != "direct_incomplete":
            return
        if item["state"] in ("held", "accepted", "in_review", "adopted"):    # 内容を直した：もう一度実行できる状態に戻す（過去の結果は実行の記録に残る）
            item.setdefault("hold_history", []).append(item.pop("hold", {"kind": item["state"]}))
        opens = [d for d in self.decisions("open") if d["item"] == item["id"]]
        has_criteria = any(not c.get("dropped") for c in item.get("criteria", [])) and bool(item.get("purpose"))
        item["state"] = "needs_human" if opens else ("ready" if has_criteria else "organized")

    # ---- 並び順（人間が変える） ----
    def order(self):
        ids = [i["id"] for i in self.items()]
        saved = read_json(self.order_file) if self.order_file.exists() else []
        ordered = [i for i in saved if i in ids]
        return ordered + [i for i in ids if i not in ordered]

    def set_order(self, ids):
        write_json_atomic(self.order_file, ids)

    def move(self, iid, where, other=None):
        o = [i for i in self.order() if i != iid]
        if where == "top":
            o.insert(0, iid)
        elif where == "bottom":
            o.append(iid)
        else:
            if other not in o:
                raise StoreError("基準の仕事が見つかりません")
            k = o.index(other) + (1 if where == "after" else 0)
            o.insert(k, iid)
        self.set_order(o)
        append_event(self.data, "item_moved", id=iid, where=where, other=other)

    def cancel(self, iid, reason=""):
        item = self.get_item(iid)
        item["state"] = "cancelled"
        item["cancel_reason"] = reason
        self.save_item(item)
        append_event(self.data, "item_cancelled", id=iid, reason=reason)

    # ---- 原文との対応（バッチ記録が、整理の完了の印＝コミット点） ----
    def batches(self):
        if not self.org_dir.exists():
            return []
        return [read_json(p) for p in sorted(self.org_dir.glob("B-*.json"))]

    def organized_entries(self):
        """原文ID → 整理したバッチの記録。"""
        out = {}
        for b in self.batches():
            for eid in b["entries"]:
                out[eid] = b
        return out

    def write_batch(self, rec):
        write_json_atomic(self.org_dir / f"{rec['batch']}.json", rec)

    def recover_orphans(self):
        """整理の途中で落ちて、完了の印（バッチ記録）がない Item を orphans/ へ退避する。
        派生データなので退避だけで、削除しない。原文は影響を受けない。"""
        done = {b["batch"] for b in self.batches()}
        moved = []
        for it in self.items():
            b = it.get("batch")
            if b and b not in done:
                self.orphan_dir.mkdir(parents=True, exist_ok=True)
                fsutil.replace_retry(self.items_dir / f"{it['id']}.json", self.orphan_dir / f"{it['id']}.json")
                moved.append(it["id"])
        for d in self.decisions():
            if d.get("batch") and d["batch"] not in done:
                self.orphan_dir.mkdir(parents=True, exist_ok=True)
                fsutil.replace_retry(self.dec_dir / f"{d['id']}.json", self.orphan_dir / f"{d['id']}.json")
                moved.append(d["id"])
        return moved
