"""自然言語による補正：利用者の言葉→（AI が提案）→Python が検証→影響する仕事だけに適用。意思は原文のまま記録する。"""
import json
from pathlib import Path

from .backlog import Backlog
from .fsutil import StoreError, append_event, iso, read_json, utc_now, write_json_atomic
from .organize import Organizer
from .permits import active_criteria
from .prompts import extract_json

OPS = ("cancel", "rewrite", "drop_criteria", "scope", "merge", "move", "needs")
from .backlog import NEEDS


def fix_prompt(text, summary, hint):
    lines = ["""あなたは「AI夜勤」の整理担当です。利用者（IT の知識がない人）が、バックログ（仕事の一覧）について、ふだんの言葉で修正を伝えました。
利用者の意図に合う最小の操作だけを選び、JSON だけを出力してください。影響のない仕事には触れない。利用者に仕様やデータの構造を説明させない。

使える操作（op）：
- cancel：{"op":"cancel","item":"<仕事の番号>","reason":"…"}（これは必要ない）
- rewrite：{"op":"rewrite","item":"<仕事の番号>","title":"（変える時だけ）","purpose":"（変える時だけ）","criteria":[{"id":"C1","text":"新しい文"}],"add":["足す完了の条件"]}（そういう意味ではない／こう直してほしい）
- drop_criteria：{"op":"drop_criteria","item":"<仕事の番号>","criteria":["C2"]}（ここまでやらなくてよい）
- scope：{"op":"scope","item":"<仕事の番号>","scope":"product_wide"}（これは製品全体に適用してほしい。個別に戻す時は "item"）
- merge：{"op":"merge","from":"<仕事の番号>","into":"<仕事の番号>"}（これとこれは一緒でよい）
- needs：{"op":"needs","item":"<仕事の番号>","needs":"text_only|external_info|file_survey|workspace_files|code_exec"}（仕事に必要な能力の判断を直す。利用者の言葉に、調べるだけ・文章だけで済む／ファイルを作る・直す／外の情報が要る、などの手がかりがある時だけ）
- move：{"op":"move","item":"<仕事の番号>","where":"top|bottom|before|after","other":"<基準にする仕事の番号>"}（これを先にやってほしい）
出力：{"ops":[…],"clarify":""}
意図がはっきりしない・どの仕事か決められない時は、推測で変えず、ops を空にして、clarify に、利用者がふだんの言葉で答えられる短い質問を1つ書く。
rewrite・drop_criteria で指定する完了条件の id は、下の「今のバックログ」に今表示されているものだけです。merge で増える完了条件の id は、同じ出力の中では使えません。統合と、統合後の条件の書き換えを同時に求められたら、今回は統合だけを ops に入れ、書き換えは入れない。その場合は clarify に、やらなかったことを利用者の言葉で短く書く（例：「統合だけ行いました。統合後の内容の書き換えは、もう一度伝えてください」）。
書き換える文は、IT の知識がない人が読んで分かる言葉で書く。内部の用語を使わない。利用者が言った制約は消さない。
"""]
    lines.append("## 今のバックログ")
    for s in summary:
        lines.append(f"{s['id']} [{s['kind']}/{s['state']}]{' 【製品全体に適用】' if s['scope'] == 'product_wide' else ''} {s['title']} — {s['purpose'][:80]}")
        for c in s["criteria"]:
            lines.append(f"    {c['id']}: {c['text'][:100]}")
        for u in s["corrections"]:
            lines.append(f"    （利用者の修正: {u[:60]}）")
    if hint:
        lines.append(f"\n## 利用者は {', '.join(hint)} について話しています")
    lines.append("\n## 利用者の言葉\n" + text)
    return "\n".join(lines)


class Invalid(Exception):
    pass


class Corrector(Organizer):
    def __init__(self, *a, max_items_per_fix=None, **k):
        super().__init__(*a, **k)
        self.corr_dir = self.box.data / "corrections"
        self.max_items = max_items_per_fix or self.policy.get("max_items_per_fix", 3)

    def _active(self):
        return {i["id"]: i for i in self.bl.items() if i["state"] not in ("cancelled", "merged")}

    def _summary(self):
        out = []
        for i in self._active().values():
            out.append({"id": i["id"], "kind": i["kind"], "state": i["state"], "scope": i.get("scope", "item"), "needs": i.get("needs", "未判断"), "title": i["title"],
                        "purpose": i["purpose"], "criteria": [{"id": c["id"], "text": c["text"]} for c in active_criteria(i)],
                        "corrections": [c["text"] for c in i.get("corrections", [])][-2:]})
        return out

    def _next_id(self):
        self.corr_dir.mkdir(parents=True, exist_ok=True)
        nums = [int(p.stem[1:]) for p in self.corr_dir.glob("C*.json")]
        return f"C{(max(nums) + 1 if nums else 1):03d}"

    # ---- 検証 ----
    def validate(self, obj, active):
        ops = obj.get("ops")
        if not isinstance(ops, list):
            raise Invalid(["ops がありません"])
        errs, touched = [], set()
        if len(ops) > 6:
            errs.append("操作が多すぎます")
        for k, op in enumerate(ops):
            w = f"ops[{k}]"
            if not isinstance(op, dict) or op.get("op") not in OPS:
                errs.append(f"{w}: op が不正です")
                continue
            kind = op["op"]
            ids = [op.get("from"), op.get("into")] if kind == "merge" else [op.get("item")]
            for i in ids:
                if i not in active:
                    errs.append(f"{w}: 対象の仕事がありません（取り消し済みを含む）: {i}")
                else:
                    touched.add(i)
            if any(i not in active for i in ids):
                continue
            if kind == "merge" and op["from"] == op["into"]:
                errs.append(f"{w}: 同じ仕事どうしは統合できません")
            it = active[ids[0]]
            cids = {c["id"] for c in active_criteria(it)}
            if kind == "rewrite":
                if not any(op.get(x) for x in ("title", "purpose", "criteria", "add")):
                    errs.append(f"{w}: 何も変えていません")
                bad_ids, bad_text = [], False
                for c in op.get("criteria") or []:
                    if not isinstance(c, dict) or not str(c.get("text", "")).strip():
                        bad_text = True
                    elif c.get("id") not in cids:
                        if str(c.get("id")) not in bad_ids:
                            bad_ids.append(str(c.get("id")))
                if bad_ids:
                    errs.append(f"{w}: {ids[0]} には完了条件 {', '.join(bad_ids)} がありません（今使える id: {', '.join(sorted(cids)) or 'なし'}）。"
                                "同じ修正の中で統合してできる条件の id は使えません。統合と、統合後の条件の書き換えは別々の修正にしてください")
                if bad_text:
                    errs.append(f"{w}: 書き換える完了条件の id か文が不正です")
                for a in op.get("add") or []:
                    if not str(a).strip():
                        errs.append(f"{w}: 足す完了条件が空です")
            if kind == "drop_criteria":
                dc = op.get("criteria") or []
                if not dc or any(c not in cids for c in dc):
                    errs.append(f"{w}: 取り下げる完了条件の id が不正です（{ids[0]} で今使える id: {', '.join(sorted(cids)) or 'なし'}）")
                elif len(cids - set(dc)) == 0:
                    errs.append(f"{w}: すべての完了条件は取り下げられません（仕事を取り消してください）")
            if kind == "needs" and op.get("needs") not in NEEDS:
                errs.append(f"{w}: needs が不正です")
            if kind == "scope" and op.get("scope") not in ("product_wide", "item"):
                errs.append(f"{w}: scope が不正です")
            if kind == "move":
                if op.get("where") not in ("top", "bottom", "before", "after"):
                    errs.append(f"{w}: where が不正です")
                elif op["where"] in ("before", "after"):
                    if op.get("other") not in self.bl.order() or op.get("other") == op["item"]:
                        errs.append(f"{w}: 基準の仕事が不正です")
        if errs:
            raise Invalid(errs)
        return ops, touched

    # ---- 実行 ----
    def fix(self, text, hint=()):
        text = text.strip()
        if not text:
            raise StoreError("修正の内容を書いてください")
        cid = self._next_id()
        rec = {"id": cid, "text": text, "created_utc": iso(utc_now()), "hint": list(hint), "status": "pending", "profile": self.profile}
        active = self._active()
        if not active:
            raise StoreError("修正できる仕事がありません")
        feedback, obj = "", None
        for attempt in (1, 2):
            prompt = fix_prompt(text, self._summary(), hint) + (("\n\n## 前回の出力の問題（直して JSON だけを出力）\n" + feedback) if feedback else "")
            res = self.call("fix", prompt, {"text": text, "hint": list(hint), "summary": self._summary()})
            if res.status != "ok":
                rec.update(status="failed", why=f"AI の応答が得られませんでした（{res.status}）")
                self._save(rec)
                return rec
            try:
                obj = extract_json(res.text)
                if str(obj.get("clarify", "")).strip() and not obj.get("ops"):
                    rec.update(status="needs_info", clarify=str(obj["clarify"]).strip())
                    self._save(rec)
                    append_event(self.box.data, "correction_needs_info", id=cid)
                    return rec
                ops, touched = self.validate(obj, active)
                if not ops:
                    raise Invalid(["ops が空で、質問もありません"])
                break
            except (ValueError, Invalid) as e:
                feedback = "\n".join(f"- {x}" for x in (e.args[0] if isinstance(e, Invalid) else [str(e)])[:8])
                obj = None
        if obj is None:
            rec.update(status="failed", why="AI の提案を検証で通せませんでした（何も変更していません）: " + feedback.replace("\n", " "))
            self._save(rec)
            return rec
        if len(touched) > self.max_items:
            rec.update(status="failed", why=f"影響する仕事が {len(touched)} 件と多いため、適用していません。対象の仕事（例：ans fix T002 \"…\"）をしぼってください")
            self._save(rec)
            return rec
        if str(obj.get("clarify", "")).strip():
            rec["note"] = str(obj["clarify"]).strip()           # 適用した操作と一緒に示す（やらなかったことの案内）
        self._apply(rec, ops, touched, active)
        return rec

    def _save(self, rec):
        write_json_atomic(self.corr_dir / f"{rec['id']}.json", rec)

    def _apply(self, rec, ops, touched, active):
        cid = rec["id"]
        before = {"items": {i: self.bl.get_item(i) for i in touched}, "order": self.bl.order()}
        lines = []
        for op in ops:
            k = op["op"]
            if k == "move":
                self.bl.move(op["item"], op["where"], op.get("other"))
                lines.append(f"{op['item']} の順番を変えました")
                continue
            if k == "merge":
                src, dst = self.bl.get_item(op["from"]), self.bl.get_item(op["into"])
                n = len(dst["criteria"])
                for j, c in enumerate(active_criteria(src), 1):
                    dst["criteria"].append({**c, "id": f"C{n + j}", "merged_from": src["id"]})
                dst["sources"] = sorted(set(dst.get("sources", [])) | set(src.get("sources", [])))
                dst["depends_on"] = sorted((set(dst.get("depends_on", [])) | set(src.get("depends_on", []))) - {dst["id"], src["id"]})
                dst["relates_to"] = sorted((set(dst.get("relates_to", [])) | set(src.get("relates_to", []))) - {dst["id"], src["id"]})
                src.update(state="merged", merged_into=dst["id"])
                for other in self.bl.items():          # 参照の付け替え
                    if other["id"] in (src["id"], dst["id"]):
                        continue
                    ch = False
                    for key in ("depends_on", "relates_to"):
                        if src["id"] in other.get(key, []):
                            other[key] = sorted({dst["id"] if x == src["id"] else x for x in other[key]})
                            ch = True
                    if ch:
                        if other["id"] not in before["items"]:
                            before["items"][other["id"]] = self.bl.get_item(other["id"])
                        self._touch(other, rec)
                        self.bl.save_item(other)
                self._touch(dst, rec); self._touch(src, rec)
                self.bl.save_item(dst); self.bl.save_item(src)
                lines.append(f"{src['id']} を {dst['id']} にまとめました")
                continue
            it = self.bl.get_item(op["item"])
            if k == "cancel":
                it.update(state="cancelled", cancel_reason=op.get("reason", ""))
                lines.append(f"{it['id']} を取り消しました")
            elif k == "scope":
                it["scope"] = op["scope"]
                lines.append(f"{it['id']} を" + ("製品全体に適用する仕事にしました" if op["scope"] == "product_wide" else "個別の仕事に戻しました"))
            elif k == "needs":
                it["needs"], it["needs_by"] = op["needs"], "ai"
                lines.append(f"{it['id']} に必要な能力の判断を直しました（{op['needs']}）")
            elif k == "drop_criteria":
                for c in it["criteria"]:
                    if c["id"] in op["criteria"]:
                        c["dropped"] = {"by": cid}
                lines.append(f"{it['id']} の完了条件 {', '.join(op['criteria'])} を取り下げました")
            elif k == "rewrite":
                if op.get("title"):
                    it["title"] = str(op["title"]).strip()
                if op.get("purpose"):
                    it["purpose"] = str(op["purpose"]).strip()
                for c in op.get("criteria") or []:
                    for x in it["criteria"]:
                        if x["id"] == c["id"]:
                            x["text"] = str(c["text"]).strip()
                            x["revised_by"] = cid
                n = len(it["criteria"])
                for j, a in enumerate(op.get("add") or [], 1):
                    it["criteria"].append({"id": f"C{n + j}", "text": str(a).strip(), "fragments": [], "from_correction": cid})
                lines.append(f"{it['id']} の内容を直しました")
            self._touch(it, rec)
            if it["state"] not in ("cancelled", "merged"):
                self.bl.refresh_state(it)
            self.bl.save_item(it)
        rec.update(status="applied", ops=ops, changes=lines, before=before, rev_after={i: self.bl.get_item(i)["rev"] for i in before["items"]})
        self._save(rec)
        append_event(self.box.data, "corrected", id=cid, items=sorted(before["items"]))

    def _touch(self, item, rec):
        item["rev"] = item.get("rev", 1) + 1
        item.setdefault("corrections", []).append({"id": rec["id"], "text": rec["text"]})

    # ---- 元に戻す ----
    def undo(self, cid=None):
        recs = [read_json(p) for p in sorted(self.corr_dir.glob("C*.json"))] if self.corr_dir.exists() else []
        applied = [r for r in recs if r["status"] == "applied"]
        if cid:
            cands = [r for r in recs if r["id"] == cid.upper()]
            if not cands:
                raise StoreError("その修正は見つかりません")
            rec = cands[0]
            if rec["status"] != "applied":
                raise StoreError("この修正は適用されていないか、すでに元に戻しています")
        else:
            if not applied:
                raise StoreError("元に戻せる修正がありません")
            rec = applied[-1]
        for i, rv in rec["rev_after"].items():
            if self.bl.get_item(i)["rev"] != rv:
                raise StoreError(f"{i} はこの修正の後でさらに変わっているため、元に戻せません")
        for i, snap in rec["before"]["items"].items():
            self.bl.save_item(snap)
        self.bl.set_order(rec["before"]["order"])
        rec["status"] = "undone"
        rec["undone_utc"] = iso(utc_now())
        self._save(rec)
        append_event(self.box.data, "correction_undone", id=rec["id"])
        return rec
