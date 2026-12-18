"""S5：成果物の版・確認・自然言語による修正・正式採用。

成果物（deliverable）を「版」として追記のみで管理する。実行（S4）の結果が第1版。利用者の修正指示ごとに新しい版ができ、前の版は残る。
- 修正は、AI が「段落への操作」に変換し、Python が検証して、影響する段落だけに適用する（修正されない段落は1バイトも変わらない）。
  成果物の修正と、仕事の要求変更は区別する（要求変更は適用せず、ans fix に案内するだけ）。
- 採用は人間の判断。AI の確認は採用の直前に（まだ確認していない版にだけ）1回。上書きできるのは「成果物の内容への AI の評価」だけで、
  安全条件・機械的な必須検査・権限制御は迂回できない。
"""
import json
import math
import re
from pathlib import Path

from .fsutil import StoreError, append_event, iso, read_json, utc_now, write_json_atomic
from .ledger import BudgetStop, ResponseFailure
from .permits import Permits, content_hash
from .prompts import extract_json
from .run import Runner, RunStore
from .secrets import scan

SEP = re.compile(r"(\n[ \t]*\n)")
KINDS = ("deliverable", "requirement", "new_request", "too_broad", "unclear")
GUIDE = {
    "requirement": "これは、この仕事で何を達成するか（目的・完了条件・守る条件）を変える依頼なので、成果物の修正としては直していません。仕事そのものを直すなら、ans fix でお伝えください（直すと実行の許可は外れ、もう一度実行が要ります）。",
    "new_request": "これは別の新しい頼みごとなので、ここでは直していません。ans add \"…\" で登録してください。",
    "too_broad": "全体の書き直しが必要なため、ここでは直していません。直したい箇所をしぼってお伝えいただくか、仕事の内容を ans fix で直してもう一度実行してください。",
}
MAX_INSERTS = 5
MAX_OPS = 15


class Invalid(Exception):
    pass


# ---------------------------------------------------------------- 段落
def split_doc(text):
    """[(段落, 後ろの区切り)]。区切りも含めて、元の文章を完全に再現できる。"""
    parts = SEP.split(text)
    return [(parts[i], parts[i + 1] if i + 1 < len(parts) else "") for i in range(0, len(parts), 2)]


def join_doc(doc):
    return "".join(t + s for t, s in doc)


def apply_ops(doc, ops):
    """doc に、置き換え・削除・追加の操作を、元の段落番号（P1…）で適用する。"""
    cur = [[t, s, f"P{i + 1}"] for i, (t, s) in enumerate(doc)]
    for op in ops:
        idx = next(i for i, x in enumerate(cur) if x[2] == op["para"])
        if op["op"] == "replace":
            cur[idx][0] = op["text"].strip("\n")
        elif op["op"] == "delete":
            if idx == len(cur) - 1 and idx > 0:
                cur[idx - 1][1] = ""
            cur.pop(idx)
        else:       # insert_after
            last = cur[idx][1]
            cur[idx][1] = "\n\n"
            cur.insert(idx + 1, [op["text"].strip("\n"), last, None])
    return [(t, s) for t, s, _ in cur]


def revise_prompt(ctx, doc, instructions):
    it = ctx["item"]
    L = ["""あなたは「AI夜勤」の編集担当です。利用者（IT の知識がない人）が、できあがった成果物の文章について、直したい点をふだんの言葉で伝えました。
成果物は段落（P1…）に分かれています。**直す必要のある段落だけ**を直す操作を、JSON だけで出力してください。全文を書き直さないでください。指示されていない段落は変えません。
指示ごとに、種別 kind を選びます：
- deliverable：この仕事の目的・完了条件を変えずに、成果物の表現・内容・順序を直す
- requirement：この仕事で何を達成するか（目的・完了条件・守る条件）を変える依頼（ここでは直しません）
- new_request：別の新しい頼みごと（ここでは直しません）
- too_broad：全体を書き直さないと直せない（ここでは直しません）
- unclear：どの箇所を、どう直したいのか決められない（question に、利用者がふだんの言葉で答えられる質問を1つ書く）
操作（kind が deliverable の時だけ）：
- {"op":"replace","para":"P3","text":"新しい段落の文"}
- {"op":"delete","para":"P5"}
- {"op":"insert_after","para":"P2","text":"足す段落の文"}
守ること：この仕事の目的・完了条件・製品全体の条件・参考情報（確認済みの事実）に反しない。参考情報にない事実を書かない。同じ段落を、複数の指示で変えない。書く文は、IT の知識がない人が読んで分かる言葉にする。
出力：{"instructions":[{"n":1,"kind":"deliverable","ops":[…],"question":""}]}（指示の数だけ。ops がない時は空の配列）
""", "## 仕事", f"{it['title']} — {it['purpose']}", "完了の条件:"] + [f"  {c['id']}: {c['text']}" for c in it["criteria"]]
    if ctx["global"]:
        L.append("\n## 製品全体に適用する条件")
        for g in ctx["global"]:
            L.append(f"{g['id']}: {g['title']}")
            L += [f"    {c['id']}: {c['text']}" for c in g["criteria"]]
    if ctx["corrections"]:
        L.append("\n## 利用者の修正（仕事そのものについて。尊重すること）")
        L += [f"- {t}" for t in ctx["corrections"]]
    if ctx.get("reference"):
        L.append("\n## 参考情報（確認済みの事実）\n" + ctx["reference"])
    L.append("\n## 成果物（段落ごと）")
    L += [f"P{i + 1}: {t}" for i, (t, _) in enumerate(doc)]
    L.append("\n## 利用者の指示")
    L += [f"{i}. {t}" for i, t in enumerate(instructions, 1)]
    return "\n".join(L)


def validate_revision(obj, doc, n_instr):
    """応答を検証して正規化する。問題があれば Invalid。範囲の検査（too_broad）は呼び出し側。"""
    errs = []
    ins = obj.get("instructions")
    if not isinstance(ins, list):
        raise Invalid(["instructions がありません"])
    ids = {f"P{i + 1}" for i in range(len(doc))}
    seen, touched, out, nops = set(), set(), [], 0
    for k, x in enumerate(ins):
        w = f"instructions[{k}]"
        if not isinstance(x, dict) or x.get("n") not in range(1, n_instr + 1) or x.get("n") in seen:
            errs.append(f"{w}: n が不正か重複しています")
            continue
        seen.add(x["n"])
        kind = x.get("kind")
        if kind not in KINDS:
            errs.append(f"{w}: kind は {KINDS} のどれかです")
            continue
        ops = x.get("ops") or []
        if not isinstance(ops, list):
            errs.append(f"{w}: ops は配列です")
            continue
        if kind != "deliverable":
            if ops:
                errs.append(f"{w}: kind が {kind} の時は ops を付けません")
            if kind == "unclear" and not str(x.get("question", "")).strip():
                errs.append(f"{w}: unclear の時は question が要ります")
            out.append({"n": x["n"], "kind": kind, "ops": [], "question": str(x.get("question", "")).strip()})
            continue
        if not ops:
            errs.append(f"{w}: deliverable なのに操作がありません")
        for j, op in enumerate(ops):
            ww = f"{w}.ops[{j}]"
            nops += 1
            if not isinstance(op, dict) or op.get("op") not in ("replace", "delete", "insert_after") or op.get("para") not in ids:
                errs.append(f"{ww}: op か para が不正です")
                continue
            if op["op"] != "delete" and not str(op.get("text", "")).strip():
                errs.append(f"{ww}: text が空です")
            if op["op"] in ("replace", "delete"):
                if op["para"] in touched:
                    errs.append(f"{ww}: {op['para']} を複数の操作で変えています")
                touched.add(op["para"])
        out.append({"n": x["n"], "kind": kind, "ops": [o for o in ops if isinstance(o, dict)], "question": ""})
    if seen != set(range(1, n_instr + 1)):
        errs.append("すべての指示に、1つずつ答えてください")
    if nops > MAX_OPS:
        errs.append("操作が多すぎます")
    if errs:
        raise Invalid(errs)
    return sorted(out, key=lambda x: x["n"])


# ---------------------------------------------------------------- 版の管理（追記のみ）
class Versions:
    def __init__(self, data):
        self.data = Path(data)
        self.dir = self.data / "artifacts"

    def _p(self, iid, name):
        return self.dir / iid / name

    def state(self, iid):
        p = self._p(iid, "state.json")
        if not p.exists():
            return None
        st = read_json(p)
        st.setdefault("human_checks", [])
        st.setdefault("exports", [])
        return st

    def save_state(self, iid, st):
        write_json_atomic(self._p(iid, "state.json"), st)

    def get(self, iid, n):
        p = self._p(iid, f"v{int(n):03d}.json")
        if not p.exists():
            raise StoreError(f"その版はありません: v{n}")
        return read_json(p)

    def put(self, iid, v):
        write_json_atomic(self._p(iid, f"v{v['v']:03d}.json"), v)

    def ensure(self, it):
        """実行（S4）の結果を第1版として取り込む（既存の実行の記録は書き換えない）。取り込めなければ None。"""
        st = self.state(it["id"])
        if st:
            return st
        rid = it.get("last_run")
        rec = next((r for r in RunStore(self.data).all() if r["id"] == rid), None) if rid else None
        if not rec or rec.get("outcome") not in ("accepted", "in_review") or not (rec.get("result") or {}).get("deliverable"):
            return None
        ih, gh = rec.get("item_hash"), rec.get("global_hash")
        if ih is None:       # 古い実行の記録：許可の記録から、実行時の内容の指紋を引く
            for p in Permits(self.data)._all():
                if p["id"] == rec.get("permit"):
                    g = next((x for x in p["items"] if x["item"] == it["id"]), None)
                    ih, gh = (g["hash"] if g else None), p.get("global")
        v1 = {"v": 1, "item": it["id"], "text": rec["result"]["deliverable"], "parent": None, "origin": f"run {rec['id']}",
              "item_hash": ih, "global_hash": gh, "reference": rec.get("reference"), "created": iso(utc_now())}
        code = rec["result"].get("code")
        if code:      # コードの成果物：版ごとに、ファイル一式と確認コマンドの結果を持つ
            v1.update(files=code["files"], tests=code["tests"], tests_ok=code["tests_ok"], check_state=code.get("check_state"),
                      proposed_checks=code.get("proposed_checks", []))
        self.put(it["id"], v1)
        checks = {}
        if rec.get("independent") is not None:
            checks["1"] = {"independent": rec["independent"], "basis": "independent_ai", "from_run": rec["id"]}
        st = {"current": 1, "adopted": None, "checks": checks, "adoptions": [], "human_checks": [], "exports": []}
        self.save_state(it["id"], st)
        return st

    def fresh(self, it, v, pm):
        """この版が、今の仕事の内容と全体の条件に対応しているか（古い条件のまま採用・修正しないため）。"""
        return v.get("item_hash") is not None and v["item_hash"] == content_hash(it) and v.get("global_hash") == pm.global_now()


STALE_MSG = "仕事の内容や、全体に適用する条件が変わったため、この成果物は古くなっています。もう一度実行してください（実行の許可が必要です）"


# ---------------------------------------------------------------- 修正・戻す・採用
class Reviser(Runner):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.vs = Versions(self.box.data)
        self.rev_dir = Path(self.box.data) / "revisions"

    def _load(self, iid):
        it = self.bl.get_item(iid)
        if it.get("delegation"):
            raise StoreError(f"この仕事は、外部AIへの委託（{it['delegation']}）で採用されています。ans delegation {it['delegation']} で確認してください")
        if it["state"] not in ("accepted", "in_review", "adopted"):
            raise StoreError("実行して確認できた成果物がありません（先に実行してください）")
        st = self.vs.ensure(it)
        if not st:
            raise StoreError("取り込める成果物がありません")
        return it, st, self.vs.get(iid, st["current"])

    @staticmethod
    def _need_review(it):
        """人間のレビュー（R2）が必要な仕事は、レビュー待ち（in_review）か採用済みを経ていなければ、採用できない（レビューの省略を防ぐ）。"""
        if it.get("assurance") == "R2" and it["state"] == "accepted":
            raise StoreError("この仕事は人間のレビュー（R2）が必要ですが、レビュー待ちの状態を経ていません。採用できません")

    def _next_id(self):
        self.rev_dir.mkdir(parents=True, exist_ok=True)
        nums = [int(p.stem[1:]) for p in self.rev_dir.glob("V*.json")]
        return f"V{(max(nums) + 1 if nums else 1):03d}"

    def prompt_for(self, iid, instructions):
        it, st, v = self._load(iid)
        self.reference = ((v.get("reference") or {}).get("text") or "").strip()
        return revise_prompt(self.context(it), split_doc(v["text"]), instructions)

    def revise(self, iid, instructions):
        instructions = [t.strip() for t in instructions if t.strip()]
        if not instructions:
            raise StoreError("直したい点を書いてください")
        it, st, v = self._load(iid)
        if not self.vs.fresh(it, v, self.pm):
            raise StoreError(STALE_MSG)
        self.reference = ((v.get("reference") or {}).get("text") or "").strip()    # 実行・確認と同じ参考情報
        if v.get("files") is not None:
            return self._revise_code(it, st, v, instructions)
        doc = split_doc(v["text"])
        rid = self._next_id()
        rec = {"id": rid, "item": iid, "instructions": [{"n": i, "text": t} for i, t in enumerate(instructions, 1)], "ts": iso(utc_now()),
               "version_from": v["v"], "profile": self.profile, "reverted": None}
        feedback, plan = "", None
        for _ in (1, 2):
            p = revise_prompt(self.context(it), doc, instructions) + (("\n\n## 前回の出力の問題（直して、JSON だけをもう一度出力）\n" + feedback) if feedback else "")
            res = self.call("revise", p, {"blocks": [t for t, _ in doc], "instructions": instructions})
            if res.status != "ok":
                raise ResponseFailure(res.status)
            try:
                plan = validate_revision(extract_json(res.text), doc, len(instructions))
                break
            except (ValueError, Invalid) as e:
                feedback = "\n".join(f"- {x}" for x in (e.args[0] if isinstance(e, Invalid) else [str(e)])[:8])
                plan = None
        if plan is None:
            rec.update(status="failed", why="AI の提案を検証で通せませんでした（何も変更していません）: " + feedback.replace("\n", " "))
            return self._finish(rec)
        for x in plan:
            rec["instructions"][x["n"] - 1].update(kind=x["kind"], ops=x["ops"], question=x["question"])
        msgs = [f"指示{x['n']}: " + (GUIDE[x["kind"]] if x["kind"] in GUIDE else x["question"]) for x in plan if x["kind"] not in ("deliverable",)]
        ops = [op for x in plan if x["kind"] == "deliverable" for op in x["ops"]]
        rec["messages"] = msgs
        if not ops:
            rec.update(status="needs_info" if any(x["kind"] == "unclear" for x in plan) else "not_applied")
            return self._finish(rec)
        changed = {o["para"] for o in ops if o["op"] in ("replace", "delete")}
        limit = max(3, math.ceil(0.4 * len(doc)))        # 短い成果物でも、最低3段落までは直せる
        if len(changed) > limit or sum(o["op"] == "insert_after" for o in ops) > MAX_INSERTS:
            rec.update(status="not_applied", too_broad=True, messages=msgs + [GUIDE["too_broad"]])
            for x in rec["instructions"]:
                if x.get("kind") == "deliverable":
                    x["kind"] = "too_broad"
            return self._finish(rec)
        new_doc = apply_ops(doc, ops)
        if not self._same_order(new_doc, doc, changed):
            rec.update(status="failed", why="修正されない段落が変わるため、適用しませんでした")
            return self._finish(rec)
        new_text = join_doc(new_doc)
        if scan(new_text) and not scan(v["text"]):
            rec.update(status="failed", why="機密の疑いがある内容が含まれるため、適用しませんでした")
            return self._finish(rec)
        before = {f"P{i + 1}": t for i, (t, _) in enumerate(doc)}
        rec["changes"] = [{"op": o["op"], "para": o["para"], "before": before[o["para"]] if o["op"] != "insert_after" else "", "after": o.get("text", "")} for o in ops]
        n = max(int(p.stem[1:]) for p in (self.vs.dir / iid).glob("v*.json")) + 1
        self.vs.put(iid, {"v": n, "item": iid, "text": new_text, "parent": v["v"], "origin": f"revision {rid}", "item_hash": v["item_hash"],
                          "global_hash": v["global_hash"], "reference": v.get("reference"), "created": iso(utc_now())})
        st["current"] = n
        self.vs.save_state(iid, st)
        rec.update(status="applied", version_to=n)
        if it["state"] == "adopted":      # 採用した版から変わった：もう一度の採用が要る（仕事の許可には触れない）
            it["state"] = "accepted"
            self.bl.save_item(it)
        return self._finish(rec)

    def _revise_code(self, it, st, v, instructions):
        """コードの成果物の修正（E-2）。AI は変更するファイルの全文だけを返し、Guard が検証して、新しい作業領域に適用する。確認コマンドはコアが実行。"""
        from . import code as C
        from . import workspace as W
        iid = it["id"]
        if self.env is None or not hasattr(self.env, "prepare_workspace"):
            raise StoreError("コードの成果物の修正には、実行環境が要ります（まだ使えません）")
        miss = [c for c in self.env.required_caps("code_exec") if self.env.capabilities().get(c) != "verified"]
        if miss:
            raise StoreError("必要な環境能力が確認されていないため、修正できません: " + ", ".join(miss))
        rid = self._next_id()
        rec = {"id": rid, "item": iid, "instructions": [{"n": i, "text": t} for i, t in enumerate(instructions, 1)], "ts": iso(utc_now()),
               "version_from": v["v"], "profile": self.profile, "reverted": None, "code": True}
        ws = self.env.prepare_workspace(it, files=v["files"])
        files, ctx, fb, plan = W.snapshot(ws.path), self.context(it), "", None
        for _ in (1, 2):
            res = self.call("code_revise", C.revise_code_prompt(ctx, files, instructions, v.get("tests") or [], fb),
                            {"files": files, "instructions": instructions, "tests": v.get("tests") or []})
            if res.status != "ok":
                raise ResponseFailure(res.status)
            try:
                obj = extract_json(res.text)
                ins = obj.get("instructions")
                if not isinstance(ins, list) or sorted(x.get("n") for x in ins if isinstance(x, dict)) != list(range(1, len(instructions) + 1)) \
                        or any(x.get("kind") not in KINDS for x in ins):
                    raise Invalid(["instructions が、すべての指示に1つずつ、正しい kind で答えていません"])
                dele = any(x["kind"] == "deliverable" for x in ins)
                ch = W.validate_changes(obj.get("changes") or [], files) if dele else []
                if dele and not ch:
                    raise Invalid(["deliverable の指示があるのに、changes がありません"])
                if not dele and (obj.get("changes") or []):
                    raise Invalid(["deliverable の指示がないのに、changes があります"])
                plan = (sorted(ins, key=lambda x: x["n"]), ch, obj)
                break
            except (ValueError, Invalid, W.ChangeRejected) as e:
                fb = "\n".join(f"- {x}" for x in (e.args[0] if e.args and isinstance(e.args[0], list) else [str(e)])[:8])
        if plan is None:
            rec.update(status="failed", why="AI の提案を検証で通せませんでした（何も変更していません）: " + fb.replace("\n", " "))
            self.env.teardown(ws)
            return self._finish(rec)
        ins, ch, obj = plan
        for x in ins:
            rec["instructions"][x["n"] - 1].update(kind=x["kind"], question=str(x.get("question", "")).strip())
        rec["messages"] = [f"指示{x['n']}: " + (GUIDE[x["kind"]] if x["kind"] in GUIDE else str(x.get("question", ""))) for x in ins if x["kind"] != "deliverable"]
        if not ch:
            rec.update(status="needs_info" if any(x["kind"] == "unclear" for x in ins) else "not_applied")
            self.env.teardown(ws)
            return self._finish(rec)
        W.apply_changes(ws.path, ch)
        cmds = C.commands_of(obj)
        can_run = getattr(self.env, "executes", True)
        proposed = [] if can_run else cmds
        tests = C.run_checks(self.env, ws, cmds, {"seconds": self.policy.get("code_run_seconds", 60), "network": "blocked"}) if (cmds and can_run) else []
        now = W.snapshot(ws.path)
        d = W.diff(W.manifest_of(files), W.manifest(ws.path))
        rec["changes"] = [{"op": "remove" if c.get("delete") else ("modify" if c["path"] in files else "add"), "path": c["path"],
                           "before": files.get(c["path"], ""), "after": c.get("content", "")} for c in ch]
        n = max(int(p.stem[1:]) for p in (self.vs.dir / iid).glob("v*.json")) + 1
        ok = all(t["ok"] for t in tests) if tests else None
        self.vs.put(iid, {"v": n, "item": iid, "text": C.report(obj.get("summary", "") or "修正しました", now, d, tests, proposed, can_run), "parent": v["v"],
                          "origin": f"revision {rid}", "item_hash": v["item_hash"], "global_hash": v["global_hash"], "reference": v.get("reference"),
                          "created": iso(utc_now()), "files": now, "tests": tests, "tests_ok": ok,
                          "check_state": C.check_state(tests, can_run), "proposed_checks": proposed})
        st["current"] = n
        self.vs.save_state(iid, st)
        rec.update(status="applied", version_to=n, tests_ok=ok)
        self.env.teardown(ws)
        if it["state"] == "adopted":
            it["state"] = "accepted"
            self.bl.save_item(it)
        return self._finish(rec)

    @staticmethod
    def _same_order(new_doc, doc, changed):
        """修正されなかった段落が、同じ順序・同じ内容で残っているか。"""
        keep = [t for i, (t, _) in enumerate(doc) if f"P{i + 1}" not in changed]
        it = iter(t for t, _ in new_doc)
        return all(any(t == u for u in it) for t in keep)

    def _finish(self, rec):
        write_json_atomic(self.rev_dir / f"{rec['id']}.json", rec)
        append_event(self.box.data, "revised", id=rec["id"], item=rec["item"], status=rec["status"])
        return rec

    def revert(self, iid):
        it, st, v = self._load(iid)
        cands = [read_json(p) for p in sorted(self.rev_dir.glob("V*.json"))] if self.rev_dir.exists() else []
        mine = [r for r in cands if r["item"] == iid and r.get("status") == "applied" and not r.get("reverted") and r.get("version_to") == st["current"]]
        if not mine:
            raise StoreError("元に戻せる修正がありません（直前の版が、修正でできた版のときだけ戻せます）")
        rec = mine[-1]
        st["current"] = rec["version_from"]
        self.vs.save_state(iid, st)
        rec["reverted"] = iso(utc_now())
        write_json_atomic(self.rev_dir / f"{rec['id']}.json", rec)
        if st["adopted"] == st["current"]:
            it["state"] = "adopted"
            self.bl.save_item(it)
        append_event(self.box.data, "revision_reverted", id=rec["id"], item=iid)
        return rec

    @staticmethod
    def human_check(st, version):
        """その版への、人間による確認の最新の記録（なければ None）。AI夜勤が機械的に検証した結果ではない。"""
        mine = [h for h in st.get("human_checks", []) if h["version"] == version]
        return mine[-1] if mine else None

    def _forbidden(self):
        from .inbox import package_dir, work_dir
        return [str(self.box.data), str(package_dir()), str(package_dir().parent / "ai_night_shift_work"), str(work_dir())]

    def export(self, iid, dest, version=None):
        """コードの成果物の版を、人間が指定した場所へ取り出す（AI夜勤は実行しない。既存のファイルは上書きしない）。"""
        from . import deliver
        it, st, v = self._load(iid)
        n = int(version or st["current"])
        target = self.vs.get(iid, n)
        if target.get("files") is None:
            raise StoreError("取り出せるのは、コードの成果物の版だけです")
        if scan("\n".join(target["files"].values())):
            raise StoreError("成果物に、機密の疑いがある内容が含まれるため、取り出せません")
        p = deliver.export(target["files"], dest, self._forbidden())
        rec = {"version": n, "dest": str(Path(dest).resolve()), "files": {k: deliver.sha(c) for k, c in sorted(target["files"].items())}, "ts": iso(utc_now())}
        st["exports"].append(rec)
        self.vs.save_state(iid, st)
        append_event(self.box.data, "exported", item=iid, version=n)
        return dict(p, version=n, dest=rec["dest"])

    def verify_export(self, iid, dest=None, version=None):
        """取り出したファイルが、成果物の版と同一かを確かめる。dest を省くと、その版の直近の取り出し先。"""
        from . import deliver
        it, st, v = self._load(iid)
        n = int(version or st["current"])
        target = self.vs.get(iid, n)
        if target.get("files") is None:
            raise StoreError("確かめられるのは、コードの成果物の版だけです")
        if dest is None:
            mine = [e for e in st["exports"] if e["version"] == n]
            if not mine:
                raise StoreError("この版は、まだ取り出していません（ans export）")
            dest = mine[-1]["dest"]
        return dict(deliver.check(target["files"], dest), version=n, dest=str(Path(dest).resolve()))

    def export_dests(self, iid, version=None):
        """その版を取り出した場所（重複なし、新しい順）。"""
        it, st, v = self._load(iid)
        n = int(version or st["current"])
        out = []
        for e in reversed(st["exports"]):
            if e["version"] == n and e["dest"] not in out:
                out.append(e["dest"])
        return out

    def confirm(self, iid, result, note="", version=None, dest=None, evidence=None):
        """人間が、対象プロジェクトの既存の環境で確かめた結果を記録する（コードの版だけ）。
        取り出した場所があれば、取り出したファイルが版と同一であることも確かめて記録する（異なれば、合格は記録できない）。evidence：実行結果のファイル。"""
        from . import deliver
        if result not in ("pass", "fail"):
            raise StoreError("結果は pass か fail です")
        it, st, v = self._load(iid)
        n = int(version or st["current"])
        target = self.vs.get(iid, n)
        if target.get("files") is None:
            raise StoreError("人間による確認の記録は、コードの成果物の版に対して行います")
        exp = {"state": "none"}
        if dest is None and len(self.export_dests(iid, n)) > 1:
            raise StoreError("この版は、複数の場所に取り出しています。確かめた場所を --dest で指定してください: " + ", ".join(self.export_dests(iid, n)))
        if dest is not None or any(e["version"] == n for e in st["exports"]):
            ck = self.verify_export(iid, dest, n)
            exp = {"state": "identical" if ck["ok"] else "different", "dest": ck["dest"], "missing": ck["missing"], "modified": ck["modified"]}
            if not ck["ok"] and result == "pass":
                raise StoreError("取り出したファイルが、この版と異なります（" + ", ".join(ck["missing"] + ck["modified"])
                                 + "）。確かめたのが別のものになるため、合格は記録できません。もう一度取り出す（ans export）か、元に戻してください")
        ev = deliver.read_evidence(evidence) if evidence else None
        rec = {"version": n, "result": result, "note": str(note).strip()[:500], "by": "human", "basis": "human_report",
               "machine_verified": False, "ts": iso(utc_now()), "export": exp}
        if ev:
            rec["evidence"] = ev
        st["human_checks"].append(rec)
        self.vs.save_state(iid, st)
        append_event(self.box.data, "human_checked", item=iid, version=n, result=result)
        return rec

    def adopt(self, iid, anyway=False):
        """戻り値：{"adopted": bool, ...}。安全条件・機械的な必須検査・権限制御は、anyway でも迂回できない。"""
        it, st, v = self._load(iid)
        self._need_review(it)
        cur = st["current"]
        if st["adopted"] == cur:
            raise StoreError("この版は、すでに採用済みです")
        if not self.vs.fresh(it, v, self.pm):
            raise StoreError(STALE_MSG)                                  # 上書き不可
        if scan(v["text"]):
            raise StoreError("成果物に、機密の疑いがある内容が含まれるため、採用できません")   # 上書き不可
        if v.get("tests_ok") is False:
            raise StoreError("確認コマンドが通っていない版は、採用できません（機械的な必須検査。--anyway でも採用できません）")   # 上書き不可
        hc = self.human_check(st, cur)
        if v.get("files") is not None:       # コードの版：テスト未実施なら、人間による確認の記録が要る（人間の確認は、AI夜勤の機械的な検証ではない）
            if hc and hc["result"] == "fail":
                raise StoreError("この版は、人間による確認で不合格と記録されています（直すか、戻してください）")
            if v.get("check_state") == "not_run" and not (hc and hc["result"] == "pass"):
                raise StoreError("この版は、AI夜勤がテストを実行していません。対象プロジェクトの環境で確かめた結果を、ans confirm で記録してください（記録がないと採用できません）")
        chk = st["checks"].get(str(cur))
        need_ai = (it.get("assurance", "R1") != "R0" or v.get("files") is not None) and not (chk and chk.get("independent") is not None)
        if need_ai:
            if self.adapter is None:
                raise StoreError("採用の前に、AI の確認が必要です。--profile haiku（人間が承認した範囲のみ）か --fake をつけてください")
            self.reference = ((v.get("reference") or {}).get("text") or "").strip()
            ind = self.ai_verify(self.context(it), v["text"], {})       # 上限・安全停止なら BudgetStop（採用の操作では迂回しない）
            chk = {"independent": ind, "basis": "independent_ai", "ts": iso(utc_now())}
            st["checks"][str(cur)] = chk
            self.vs.save_state(iid, st)
        ind = (chk or {}).get("independent")
        ai_ok = None if ind is None else (not ind["unmet"] and not ind["global_unmet"])
        out = {"adopted": False, "version": cur, "ai": {None: "none", True: "pass", False: "fail"}[ai_ok], "ind": ind}
        if ai_ok is False and not anyway:
            return out
        st["adopted"] = cur
        st["adoptions"].append({"version": cur, "by": "human", "ts": iso(utc_now()), "ai_check": out["ai"], "overridden": ai_ok is False,
                                "basis": (chk or {}).get("basis", "none"), "check_state": v.get("check_state"),
                                "human_check": (hc or {}).get("result")})
        self.vs.save_state(iid, st)
        it["state"] = "adopted"
        self.bl.save_item(it)
        append_event(self.box.data, "adopted", item=iid, version=cur, ai_check=out["ai"], overridden=ai_ok is False)
        out.update(adopted=True, overridden=ai_ok is False)
        return out
