"""平面バックログ分解（整理）：原文→バックログの Item。AI の応答は、すべて Python が検証してから保存する。"""
import contextlib
import re
import unicodedata
import uuid

from .ai import Request
from . import fsutil
from .backlog import KINDS, NEEDS, USER_CATEGORIES
from .fsutil import append_event, crash_point, iso, utc_now
import time

from .ledger import BudgetStop, Halt, QuotaPause
from .prompts import audit_prompt, extract_json, organize_prompt
from .secrets import scan

CUES = re.compile(r"(べき|たい|てほしい|ほしい|欲しい|必要|必ず|絶対|禁止|てはいけ|ないように|こと$|できる|できない|困(って|る)|嫌|したら|\d)")
DISPOSITIONS = ("requirement", "context", "reference", "excluded")


def norm(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))


def fragments(entry_id, text):
    """原文を行・文の単位の断片に分ける（Python が機械的に行う）。"""
    out, n = [], 0
    for line in text.splitlines():
        for s in re.split(r"(?<=[。！？!?])", line):
            s = s.strip()
            if s:
                n += 1
                out.append({"id": f"{entry_id}#{n}", "n": n, "text": s, "cue": bool(CUES.search(s))})
    return out


class Invalid(Exception):
    pass


def validate(obj, frs_by_id, existing, policy, entry_ids, protect=()):
    """応答を検証して正規化する。問題があれば Invalid（理由の一覧）。"""
    errs = []
    items = obj.get("items")
    if not isinstance(items, list):
        raise Invalid(["items がありません"])
    refs = {}
    per_entry = {e: 0 for e in entry_ids}
    cited = {}
    for k, it in enumerate(items):
        where = f"items[{k}]"
        if not isinstance(it, dict):
            errs.append(f"{where}: オブジェクトではありません")
            continue
        ref = str(it.get("ref") or f"n{k + 1}")
        if ref in refs:
            errs.append(f"{where}: ref が重複しています: {ref}")
        refs[ref] = it
        act = it.get("action", "create")
        if act not in ("create", "merge_into"):
            errs.append(f"{where}: action が不正です")
        if act == "merge_into" and it.get("target") not in existing:
            errs.append(f"{where}: merge_into の対象が既存にありません: {it.get('target')}")
        elif act == "merge_into" and it.get("target") in protect:
            errs.append(f"{where}: {it.get('target')} は変更しないと決められているので、merge_into にしません（関連は relates_to に書く）")
        if act == "create":
            for key in ("title", "purpose"):
                if not str(it.get(key, "")).strip():
                    errs.append(f"{where}: {key} がありません")
            if it.get("kind") not in KINDS:
                errs.append(f"{where}: kind は {KINDS} のどれかです")
            if it.get("needs") not in (None, "") and it.get("needs") not in NEEDS:
                errs.append(f"{where}: needs は {NEEDS} のどれかです")
        crit = it.get("criteria")
        if not isinstance(crit, list) or not crit:
            errs.append(f"{where}: criteria（完了の条件）がありません")
            crit = []
        its_entries = set()
        for j, c in enumerate(crit):
            fr = c.get("fragments") if isinstance(c, dict) else None
            if not str(c.get("text", "") if isinstance(c, dict) else "").strip() or not fr:
                errs.append(f"{where}.criteria[{j}]: text と fragments（断片ID）が必要です")
                continue
            for f in fr:
                if f not in frs_by_id:
                    errs.append(f"{where}.criteria[{j}]: 存在しない断片IDです: {f}")
                else:
                    cited.setdefault(f, []).append(ref)
                    its_entries.add(frs_by_id[f]["entry"])
        if act == "create":
            for e in its_entries:
                per_entry[e] += 1
    for e, n in per_entry.items():
        if n > policy["max_new_items_per_entry"]:
            errs.append(f"原文 {e} から作る仕事が多すぎます（{n} > {policy['max_new_items_per_entry']}）。まとめてください")
    for it in items if isinstance(items, list) else []:
        for d in (it.get("depends_on") or []) + (it.get("relates_to") or []):
            if d not in refs and d not in existing:
                errs.append(f"{it.get('ref')}: 依存・関連の先が存在しません: {d}")
    # 依存の循環（新規 ref のあいだ）
    graph = {r: [d for d in (it.get("depends_on") or []) if d in refs] for r, it in refs.items()}
    state = {}

    def dfs(n):
        state[n] = 1
        for m in graph[n]:
            if state.get(m) == 1 or (m not in state and dfs(m)):
                return True
        state[n] = 2
        return False
    if any(n not in state and dfs(n) for n in graph):
        errs.append("依存関係が循環しています")
    # 断片の処分
    disp = {}
    for d in obj.get("dispositions") or []:
        f, a = d.get("fragment"), d.get("as")
        if f not in frs_by_id:
            errs.append(f"dispositions: 存在しない断片ID: {f}")
        elif a not in DISPOSITIONS:
            errs.append(f"dispositions: as が不正です: {f}")
        elif a == "excluded" and not str(d.get("reason", "")).strip():
            errs.append(f"dispositions: 除外には理由が必要です: {f}")
        else:
            disp[f] = {"as": a, "reason": d.get("reason", "")}
    for f in frs_by_id:
        if f in cited:
            if disp.get(f, {"as": "requirement"})["as"] != "requirement":
                errs.append(f"断片 {f} は受入基準から参照されているのに、要求以外の処分です")
            disp[f] = {"as": "requirement", "reason": ""}
        elif f not in disp:
            errs.append(f"断片 {f} に処分がありません（要求なら criteria から参照してください）")
        elif disp[f]["as"] == "requirement":
            errs.append(f"断片 {f} は要求とされましたが、どの criteria からも参照されていません")
    if errs:
        raise Invalid(errs)
    return refs, disp, cited


def make_alias(entries):
    """AI に見せる短い断片ID（E1-1 など）。実際のIDは長く、写し間違いやすいため。"""
    to_alias = {}
    for i, (e, fl) in enumerate(entries.items(), 1):
        for f in fl:
            to_alias[f["id"]] = f"E{i}-{f['n']}"
    return to_alias


def to_prompt(text, to_alias):
    for long in sorted(to_alias, key=len, reverse=True):
        text = text.replace(long, to_alias[long])
    return text


def from_alias(obj, to_alias):
    """AI の応答の断片IDを、実際のIDへ戻す（実際のIDや未知の値はそのまま）。"""
    back = {a: l for l, a in to_alias.items()}
    if isinstance(obj, dict):
        return {k: ([back.get(x, x) for x in v] if k == "fragments" and isinstance(v, list)
                    else back.get(v, v) if k == "fragment" and isinstance(v, str) else from_alias(v, to_alias))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [from_alias(x, to_alias) for x in obj]
    return obj


LIMIT_REASON = {
    "signal_rejected": "AI サービスが利用を拒否しました（利用枠の信号が「拒否」）。利用上限に達した可能性が高いですが、原因は確認できていません",
    "text_match": "AI サービスがエラーを返しました（応答の文言に利用上限を示す語を含みます）。利用上限の可能性がありますが、原因は確認できていません",
    "": "AI サービスが利用上限を示す結果を返しました（根拠の種類は記録されていません）。原因は確認できていません",
}


class Organizer:
    def __init__(self, box, backlog, ledger, policy, adapter, profile="fake", run_id=None):
        self.box, self.bl, self.ledger, self.policy = box, backlog, ledger, policy
        self.adapter, self.profile = adapter, profile
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.t0 = time.time()
        self.report = []
        self.released_texts = set()
        self.protect = set()       # 利用者が「変えない」と決めた既存の仕事（統合先にしない）

    # ---- ガード（送信前） ----
    def candidates(self):
        done = self.bl.organized_entries()
        rel = self.box.data / "holds" / "released"
        picked, held = [], []
        for m in self.box.all_meta(include_deleted=False):
            eid = m["id"]
            if eid in done:
                continue
            if m.get("secret_suspect") and not (rel / eid).exists():
                held.append((eid, m["secret_suspect"]))
                continue
            picked.append(eid)
        return picked, held

    def call(self, purpose, prompt, context):
        if self.profile not in self.policy["profiles"]:
            raise BudgetStop(f"プロファイル {self.profile} は許可リストにありません")
        check = prompt
        for rt in self.released_texts:  # 人間が「送ってよい」と記録した原文は、検査から除く
            check = check.replace(rt, "")
        if scan(check):  # 送る直前の最終確認（Entry の印づけの見落とし対策）
            raise BudgetStop("送信内容に機密の疑いがあるため、送信しませんでした")
        if time.time() - self.t0 > self.policy.get("max_run_seconds", 900):
            raise BudgetStop("今回の実行の全体の時間の上限に達しました")
        # 枠の確保：数える＋意図を書くを、1 つの短いロックの中で（ledger.reserve）。停止の依頼があれば、確保の前に止まる（新しい呼び出しをしない）
        cid = self.ledger.reserve(self.policy, self.run_id, len(prompt), self.profile, purpose, unattended=getattr(self, "unattended", False),
                                  first_call=getattr(self, "first_call", None), before=getattr(self, "before_reserve", None))
        fsutil.crash_point("call:after_intent")
        try:
            # 仕事の実行（実行権を持っている間）は、AI の応答を待つ間だけ全体のロックを手放す。ほかの仕事への人間の操作を止めない
            with (fsutil.yield_held(self.box.data) if getattr(self, "leased", None) else contextlib.nullcontext()):
                res = self.adapter.invoke(Request(self.profile, purpose, prompt, context))
        except Exception as e:  # noqa
            self.ledger.result(cid, "error", {}, None, note=type(e).__name__)
            raise
        fsutil.crash_point("call:before_result")
        try:   # 応答の全文を、人間が確認できるよう保存する（派生データ。Ledger には本文を入れない）
            fsutil.write_bytes_atomic(self.box.data / "ailog" / f"{cid}.txt", (res.text or "").encode("utf-8"))
        except OSError:
            pass
        self.ledger.result(cid, res.status, res.usage, res.model, res.stop_reason, note=(res.text[:300] if res.status == "safety" else res.note),
                           evidence=getattr(res, "evidence", None), quota=getattr(res, "quota", None))
        # 停止の区別（S6-1）：人間が解除すべき停止（Halt）と、利用枠の回復で続けられる停止（QuotaPause）。どちらも BudgetStop なので、既存の扱いは変わらない
        if res.status == "safety":
            raise Halt("安全停止: " + res.text, code="safety")
        if (getattr(res, "quota", None) or {}).get("overage_in_use"):
            raise Halt("追加利用（従量課金）の兆候を検出しました。アカウントの設定を確認してください", code="overage")
        if res.status == "auth":
            raise Halt("認証が切れている、または認証方式が想定と異なります。ログインの状態を確認してください", code="auth")
        if res.status == "limit":       # 止める判断は変えない。理由の表示は、根拠の強さに応じて断定しない
            raise QuotaPause(LIMIT_REASON.get(getattr(res, "basis", ""), LIMIT_REASON[""]), scope="limit")
        return res

    # ---- 整理の実行 ----
    def run(self):
        for ev in self.bl.recover_orphans():
            self.report.append(f"途中で止まっていた派生データを退避しました: {ev}")
        self._finish_merges()
        for it in self.bl.items():
            if it.get("_research"):
                self._spawn_research(it, it.get("batch", ""))
        picked, held = self.candidates()
        for eid, kinds in held:
            self.report.append(f"送信保留（機密の疑い: {', '.join(kinds)}）: {eid}。外へ送ってよい内容なら ans release {eid}")
        chunks, texts = self._chunks(picked)
        made = []
        for ch in chunks:
            try:
                made += self._organize_chunk(ch, texts)
            except BudgetStop as b:
                self.report.append(f"停止（品質の問題ではありません。{b.reason}）。残りは次回の実行で整理します")
                break
        self._mark_stale()
        return made

    @staticmethod
    def _sum(i):
        return {"id": i["id"], "kind": i["kind"], "title": i["title"], "purpose": i["purpose"], "scope": i.get("scope", "item"),
                "corrections": [c["text"] for c in i.get("corrections", [])][-2:]}

    def _chunks(self, picked):
        chunks, cur, size, texts = [], [], 0, {}
        for eid in picked:
            meta, text = self.box.get(eid)
            t = text.decode("utf-8", errors="replace")
            texts[eid] = t
            if meta.get("secret_suspect"):
                self.released_texts.update(f["text"] for f in fragments(eid, t))
            if cur and size + len(t) > self.policy["max_input_chars"] // 2:
                chunks.append(cur)
                cur, size = [], 0
            cur.append(eid)
            size += len(t)
        if cur:
            chunks.append(cur)
        return chunks, texts

    def preview(self):
        """AI を呼ばずに、送る内容（指示文＋原文の断片＋既存の一覧）をそのまま作る。送信前の人間の確認用。"""
        picked, held = self.candidates()
        chunks, texts = self._chunks(picked)
        existing = [i for i in self.bl.items() if i["state"] not in ("cancelled", "merged")]
        summary = [self._sum(i) for i in existing]
        out = []
        for ch in chunks:
            entries = {e: fragments(e, texts[e]) for e in ch}
            out.append((ch, to_prompt(organize_prompt(entries, summary, self.policy["max_new_items_per_entry"], protect=sorted(self.protect)), make_alias(entries))))
        return out, held

    def _organize_chunk(self, eids, texts):
        entries = {e: fragments(e, texts[e]) for e in eids}
        frs = {f["id"]: {**f, "entry": e} for e, fl in entries.items() for f in fl}
        existing = {i["id"]: i for i in self.bl.items() if i["state"] not in ("cancelled", "merged")}
        summary = [self._sum(i) for i in existing.values()]
        feedback, obj = "", None
        for attempt in (1, 2):
            alias = make_alias(entries)
            prompt = to_prompt(organize_prompt(entries, summary, self.policy["max_new_items_per_entry"], to_prompt(feedback, alias), protect=sorted(self.protect)), alias)
            res = self.call("organize", prompt, {"entries": entries, "backlog": summary})
            if res.status != "ok":
                self.report.append(f"AI の応答が得られませんでした（{res.status}）。{', '.join(eids)} は次回に回します")
                return []
            try:
                obj = from_alias(extract_json(res.text), alias)
                refs, disp, cited = validate(obj, frs, existing, self.policy, eids, self.protect)
                break
            except (ValueError, Invalid) as e:
                errs = e.args[0] if isinstance(e, Invalid) else [str(e)]
                feedback = "\n".join(f"- {x}" for x in errs[:10])
                obj = None
        if obj is None:
            self.report.append(f"整理の結果を検証で通せませんでした（保存していません）: {', '.join(eids)}\n  " + feedback.replace("\n", "\n  "))
            append_event(self.box.data, "organize_failed", entries=eids)
            return []
        return self._commit(eids, entries, frs, existing, refs, disp, cited, obj)

    def _commit(self, eids, entries, frs, existing, refs, disp, cited, obj):
        batch = "B-" + utc_now().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:4]
        # 要求でない断片の確認（誤分類による要求漏れ）：1回、断片だけを集めて
        nonreq = [{"id": f, **frs[f], "as": d["as"]} for f, d in disp.items() if d["as"] != "requirement"]
        audit_failed = False
        if nonreq:
            try:
                audit_failed = not self._audit(nonreq, refs, frs, disp, cited, obj)
            except BudgetStop as b:
                if b.reason.startswith("安全停止"):
                    raise
                audit_failed = True       # 上限で確認ができない場合は、整理の結果を捨てず、印を付けて保存する
                self.report.append(f"要求でない断片の確認は、上限のため行いませんでした（{b.reason}）")
        id_of, created, merges = {}, [], []
        user_q_budget = self.policy["max_user_questions_per_run"]
        for ref, it in refs.items():
            if it.get("action", "create") == "create":
                id_of[ref] = self.bl.new_item_id()
                # 同じ連番の再発行を避けるため、すぐ書く
                self._write_new(id_of[ref], it, batch, frs, audit_failed)
        for ref, it in refs.items():
            if it.get("action", "create") == "merge_into":
                merges.append({"target": it["target"], "criteria": [self._crit(c, frs) for c in it["criteria"]],
                               "sources": sorted({frs[f]["entry"] for c in it["criteria"] for f in c["fragments"]})})
                id_of[ref] = it["target"]
        crash_point("organize:after_items")
        for ref, it in refs.items():
            if it.get("action", "create") != "create":
                continue
            item = self.bl.get_item(id_of[ref])
            item["depends_on"] = [id_of.get(d, d) for d in it.get("depends_on") or []]
            item["relates_to"] = [id_of.get(d, d) for d in it.get("relates_to") or []]
            item["_research"] = []
            for q in it.get("questions") or []:
                text = str(q.get("text", "")).strip()
                if not text:
                    continue
                ask = q.get("resolution") == "ask_user" and q.get("category") in USER_CATEGORIES and user_q_budget > 0
                if ask:
                    user_q_budget -= 1
                    did = self.bl.new_decision_id()
                    self.bl.save_decision({"id": did, "item": item["id"], "type": "user", "category": q["category"], "text": text,
                                           "state": "open", "batch": batch, "created_utc": iso(utc_now())})
                else:
                    item["_research"].append(text)  # 利用者に聞かず、調査で解く疑問
            self.bl.save_item(item)
        rec = {"batch": batch, "ts": iso(utc_now()), "entries": {e: self.box.get(e)[0]["sha256"] for e in eids},
               "items": [id_of[r] for r, i in refs.items() if i.get("action", "create") == "create"],
               "dispositions": [{"fragment": f, **d} for f, d in sorted(disp.items())], "merges": merges, "merges_done": not merges,
               "audit_failed": audit_failed, "profile": self.profile}
        crash_point("organize:before_commit")
        self.bl.write_batch(rec)                       # ← コミット点（以後、これらの原文は整理済み）
        crash_point("organize:after_commit")
        self._finish_merges()
        created = []
        for iid in rec["items"]:
            item = self.bl.get_item(iid)
            self._spawn_research(item, batch)
            item = self.bl.get_item(iid)
            self.bl.refresh_state(item)
            self.bl.save_item(item)
            created.append(iid)
        append_event(self.box.data, "organized", batch=batch, entries=eids, items=rec["items"])
        self.report.append(f"整理しました: 原文 {len(eids)} 件 → 新しい仕事 {len(created)} 件"
                           + (f"、既存へ統合 {len(merges)} 件" if merges else "")
                           + ("（要求でない断片の確認は完了できませんでした）" if audit_failed else ""))
        return created

    def _crit(self, c, frs):
        extra = {"from_audit": True} if c.get("from_audit") else {}
        return {**extra, "text": str(c["text"]).strip(),
                "fragments": [{"id": f, "entry": frs[f]["entry"], "text": frs[f]["text"]} for f in c["fragments"]]}

    def _write_new(self, iid, it, batch, frs, audit_failed):
        crit = []
        for j, c in enumerate(it["criteria"], 1):
            cc = self._crit(c, frs)
            cc["id"] = f"C{j}"
            crit.append(cc)
        item = {"id": iid, "title": str(it["title"]).strip(), "purpose": str(it["purpose"]).strip(), "kind": it["kind"],
                "state": "organized", "criteria": crit,
                "sources": sorted({f["entry"] for c in crit for f in c["fragments"]}),
                "depends_on": [], "relates_to": [], "batch": batch, "created_utc": iso(utc_now()), "rev": 1,
                "profile": self.profile}
        if audit_failed:
            item["audit_failed"] = True
        if it.get("needs") in NEEDS:
            item["needs"], item["needs_by"] = it["needs"], "ai"
        dup = [i["id"] for i in self.bl.items() if i["state"] not in ("cancelled", "merged") and norm(i["title"]) == norm(item["title"])]
        if dup:
            item["possible_dup_of"] = dup
        self.bl.save_item(item)

    def _audit(self, nonreq, refs, frs, disp, cited, obj):
        alias = {f["id"]: f"X{i}" for i, f in enumerate(nonreq, 1)}
        res = self.call("audit", to_prompt(audit_prompt(nonreq), alias), {"fragments": nonreq})
        if res.status != "ok":
            return False
        try:
            missed = from_alias(extract_json(res.text), alias).get("missed", [])
        except ValueError:
            return False
        for m in missed:
            f = m.get("fragment")
            if f not in frs or disp.get(f, {}).get("as") == "requirement":
                continue
            # 取りこぼし：その原文から作る最初の仕事の完了条件に加える（印つき）
            tgt = next((r for r, it in refs.items() if any(frs[x]["entry"] == frs[f]["entry"] for c in it["criteria"] for x in c["fragments"])), None)
            if tgt is None:
                continue
            refs[tgt]["criteria"].append({"text": str(m.get("criterion") or frs[f]["text"]), "fragments": [f], "from_audit": True})
            disp[f] = {"as": "requirement", "reason": "確認で要求と判断"}
        return True

    def _finish_merges(self):
        for b in self.bl.batches():
            if b.get("merges_done"):
                continue
            for m in b["merges"]:
                item = self.bl.get_item(m["target"])
                have = {c.get("batch") for c in item["criteria"]}
                if b["batch"] not in have:
                    n = len(item["criteria"])
                    for j, c in enumerate(m["criteria"], 1):
                        item["criteria"].append({**c, "id": f"C{n + j}", "batch": b["batch"]})
                    item["sources"] = sorted(set(item["sources"]) | set(m["sources"]))
                    item["rev"] = item.get("rev", 1) + 1
                    self.bl.save_item(item)
            b["merges_done"] = True
            self.bl.write_batch(b)

    def _spawn_research(self, item, batch):
        """調べれば解ける疑問は、利用者に聞かず、調査の仕事にする（同じ題名は重複させない）。"""
        for q in item.pop("_research", []) or []:
            title = f"調べる：{q[:40]}"
            if any(norm(i["title"]) == norm(title) for i in self.bl.items()):
                continue
            nid = self.bl.new_item_id()
            self.bl.save_item({"id": nid, "title": title, "purpose": q, "kind": "investigate", "state": "ready",
                               "criteria": [{"id": "C1", "text": f"次の疑問に答えが出ている：{q}", "fragments": []}],
                               "sources": item["sources"], "depends_on": [], "relates_to": [item["id"]], "derived_from": item["id"],
                               "batch": batch, "created_utc": iso(utc_now()), "rev": 1, "profile": self.profile})
            item["depends_on"] = item.get("depends_on", []) + [nid]
        item.pop("_research", None)
        self.bl.save_item(item)

    def _mark_stale(self):
        """整理済みの原文が人間の訂正で変わった Item に印を付ける（再確認が要る）。"""
        org = self.bl.organized_entries()
        for it in self.bl.items():
            if it["state"] in ("cancelled", "merged"):
                continue
            for e in it.get("sources", []):
                b = org.get(e)
                if not b:
                    continue
                m = self.box.get(e)[0] if (self.box.dir / f"{e}.meta.json").exists() else None
                if m and not m.get("deleted") and m["sha256"] != b["entries"][e] and not it.get("stale_source"):
                    it["stale_source"] = True
                    self.bl.save_item(it)
                    self.report.append(f"原文が訂正されています。再確認が要ります: {it['id']}")
