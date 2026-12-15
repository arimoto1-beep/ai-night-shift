"""実行許可（整理・補正とは別の操作）。許可は、許可した時点の「内容の指紋」とともに記録し、内容が変わると無効になる。"""
import hashlib
import json
from pathlib import Path

from .fsutil import StoreError, append_event, iso, read_json, utc_now, write_json_atomic


def active_criteria(item):
    return [c for c in item.get("criteria", []) if not c.get("dropped")]


def content_hash(item):
    """仕事の内容・制約の指紋。題名・目的・種類・製品全体への適用・生きている完了条件・依存。並び順・関連づけ・状態は含めない。"""
    core = {"title": item.get("title"), "purpose": item.get("purpose"), "kind": item.get("kind"), "scope": item.get("scope", "item"),
            "criteria": [c["text"] for c in active_criteria(item)], "depends_on": sorted(item.get("depends_on", []))}
    if item.get("assurance") == "R2":     # 人間のレビュー（R2）の指定は、許可と対応づける。変わると許可が外れる（R0・R1 の既存の指紋は変えない）
        core["assurance"] = "R2"
    if item.get("needs"):     # AI が判断した「必要な能力」。変わると許可が外れる（未設定の既存の仕事の指紋は変えない）
        core["needs"] = item["needs"]
    return hashlib.sha256(json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def global_hash(items):
    """製品全体に適用する条件の指紋（取り消し・統合されていない全体適用の仕事の目的と、生きている完了条件の文）。
    文字の違いは、意味が変わらないと保証できないので、1文字の違いでも「変わった」とする（正規化・意味の判定はしない）。"""
    rows = []
    for i in items:
        if i.get("scope") == "product_wide" and i.get("state") not in ("cancelled", "merged"):
            rows.append([i["id"], i.get("purpose", ""), sorted(c["text"] for c in active_criteria(i))])
    rows.sort()
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


class Permits:
    def __init__(self, data):
        self.data = Path(data)
        self.dir = self.data / "permits"

    def _all(self):
        if not self.dir.exists():
            return []
        return [read_json(p) for p in sorted(self.dir.glob("P*.json"))]

    def global_now(self):
        d = self.data / "items"
        return global_hash([read_json(p) for p in sorted(d.glob("T*.json"))] if d.exists() else [])

    def current(self, item_id):
        """その仕事への最新の許可（取り消されたものを除く）。"""
        for p in reversed(self._all()):
            for g in p["items"]:
                if g["item"] == item_id:
                    return None if g.get("revoked") else (p, g)
        return None

    def status(self, item):
        """none（未許可）／valid（許可済み）／stale（許可後に内容が変わった）"""
        cur = self.current(item["id"])
        if not cur:
            return "none"
        if item.get("state") in ("cancelled", "merged") or item.get("stale_source"):
            return "stale"
        if cur[1]["hash"] != content_hash(item):
            return "stale"
        if cur[0].get("global") and cur[0]["global"] != self.global_now():
            return "stale"
        return "valid"

    def stale_reason(self, item):
        """許可が外れた理由（ふだんの言葉）。"""
        cur = self.current(item["id"])
        if not cur or self.status(item) != "stale":
            return ""
        if item.get("state") in ("cancelled", "merged") or item.get("stale_source"):
            return "仕事が取り消し・統合された、またはもとの文章が訂正されたため"
        if cur[1]["hash"] != content_hash(item):
            return "内容、または人間のレビュー（R2）の指定が変わったため"
        return "製品全体に適用する条件が変わったため"

    def check_before_run(self, item):
        """S4 で実行する直前に必ず呼ぶ。許可が有効でなければ理由を返す（None なら実行してよい）。実行開始時の確認だけに頼らない。"""
        from .delegate import Delegations
        dl = Delegations(self.data).active(item["id"])
        if dl:
            return f"外部AIへの委託中（{dl['id']}）のため、実行できません"
        s = self.status(item)
        if s == "valid":
            return None
        return "実行の許可がありません" if s == "none" else "許可後に内容が変わったため、実行できません。もう一度許可してください"

    def check_allowable(self, item, open_decisions):
        if item["state"] in ("cancelled", "merged"):
            return "取り消し済み・統合済みの仕事には許可できません"
        from .delegate import Delegations
        dl = Delegations(self.data).active(item["id"])
        if dl:
            return f"外部AIへの委託中（{dl['id']}）です。AI夜勤では実行しません（委託を却下すると、許可できます）"
        if any(d["item"] == item["id"] for d in open_decisions):
            return "ご回答待ちの質問があります。先に回答してください"
        if item.get("stale_source"):
            return "もとの文章が訂正されています。内容を確認し直してください"
        if item["state"] == "held" and (item.get("hold") or {}).get("kind") == "direct_incomplete":
            return None        # 完了できなかった仕事は、利用者が許可し直せば、もう一度実行できる
        if item["state"] != "ready":
            return "まだ準備ができていません"
        return None

    def night_ok(self, item):
        """夜勤（無人）で実行してよいか。許可が有効で、**最新の許可が `--night` つき**のときだけ。通常の許可から自動では広がらない
        （通常の許可を出し直すと、夜勤の許可は外れる）。内容が変われば、既存の仕組みで許可ごと失効する。"""
        if self.status(item) != "valid":
            return False
        cur = self.current(item["id"])
        return bool(cur and cur[1].get("night"))

    def grant(self, items, open_decisions, note="", night=False):
        ok, refused = [], []
        for it in items:
            why = self.check_allowable(it, open_decisions)
            (refused.append((it["id"], why)) if why else ok.append(it))
        if not ok:
            return None, refused
        self.dir.mkdir(parents=True, exist_ok=True)
        nums = [int(p.stem[1:]) for p in self.dir.glob("P*.json")]
        pid = f"P{(max(nums) + 1 if nums else 1):03d}"
        rec = {"id": pid, "by": "human", "ts": iso(utc_now()), "note": note, "covers_subtasks": True,
               "global": self.global_now(),
               "items": [{"item": it["id"], "hash": content_hash(it), "title": it["title"], **({"night": True} if night else {})} for it in ok]}
        write_json_atomic(self.dir / f"{pid}.json", rec)
        append_event(self.data, "permitted", id=pid, items=[it["id"] for it in ok])
        return rec, refused

    def revoke(self, item_id):
        for p in reversed(self._all()):
            for g in p["items"]:
                if g["item"] == item_id and not g.get("revoked"):
                    g["revoked"] = iso(utc_now())
                    write_json_atomic(self.dir / f"{p['id']}.json", p)
                    append_event(self.data, "permit_revoked", id=p["id"], item=item_id)
                    return True
        return False
