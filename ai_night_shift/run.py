"""S4：許可された仕事の直接実行。クイック思考（実行時の分解）は作らない（人間の指示）。

流れ：選択 → 着手前の確認（AI を呼ばない）→ 直接実行（1仕事＝1回の実行。段階：started→executed→verified→終了）
      → 検証（Python が機械的に）→ 合格(accepted)／完了できなかった仕事の記録・保留。発見した別の仕事は未許可のバックログに追加。
許可は、選択・着手・AI 呼び出し直前・段階の境界・受け入れ前に毎回確認する。実行の記録は runs/R###.json（段階ごとに原子的に保存）。
"""
import hashlib
import json
import time
from pathlib import Path

from .backlog import KINDS, NEEDS
from . import lease
from .fsutil import SimulatedCrash, StoreError, append_event, claim_number, crash_point, iso, read_json, utc_now, write_json_atomic
from .ledger import BudgetStop, Halt, QuotaPause, ResponseFailure
from .organize import Organizer, norm
from .permits import Permits, active_criteria, content_hash
from .prompts import extract_json, json_objects

CATEGORY_JA = {
    "budget": "利用上限に達した",
    "capability": "必要な環境能力が確認されていない",
    "granularity": "仕事が大きすぎる可能性",
    "ai_ability": "AI が完了条件を満たせなかった",
    "info_missing": "情報が足りない",
    "missing_feature": "不足している機能が見つかった",
    "verification_failed": "完了条件を満たしたと確かめられなかった",
    "unknown": "原因を判断できない",
}
AI_KIND_TO_CATEGORY = {"too_large": "granularity", "missing_info": "info_missing", "cannot_do": "ai_ability",
                       "missing_capability": "capability", "missing_feature": "missing_feature"}


def global_result(x):
    """全体条件ごとの実行担当の判断：met／not_met／not_applicable。古い形式（met の真偽）も読む。"""
    if not isinstance(x, dict):
        return None
    if x.get("result") in ("met", "not_met", "not_applicable"):
        return x["result"]
    return {True: "met", False: "not_met"}.get(x.get("met"))


def deliverable_feedback(data, item_id):
    """この仕事の成果物への、利用者の修正指示（原文のまま。適用され、戻されていないもの）。再実行の指示文に添える。"""
    d = Path(data) / "revisions"
    out = []
    for p in sorted(d.glob("V*.json")) if d.exists() else []:
        r = read_json(p)
        if r.get("item") == item_id and r.get("status") == "applied" and not r.get("reverted"):
            out += [i["text"] for i in r["instructions"] if i.get("kind") == "deliverable"]
    return out


class PermitLost(Exception):
    pass


class StopRequested(Exception):
    pass


class BadResult(Exception):
    pass


# ---------------------------------------------------------------- 指示文
RUN_RULES = """あなたは「AI夜勤」の実行担当です。下の「仕事」を、文章だけで実行してください。ツールは使えません。外の情報やファイルは見られません。
守ること：
1. 成果物の本文（deliverable）に、利用者に渡す文章そのものを書く。利用者の役に立つ、具体的で読める内容にする。
1a. 完了の条件（C1…）を1つずつ満たしたか確かめ、満たした根拠（何をどう確かめたか）を短く書く。満たせない条件は met を false にする。根拠のない true は付けない。これは自己申告で、別の担当が成果物だけを見て確かめ直す。
2. 「製品全体に適用する条件」は、この仕事にも渡される。ただし、この仕事が単独でその条件を達成する必要はない。条件ごとに、result を次のどれかにし、根拠を書く：met＝この仕事に適用され、満たした／not_met＝この仕事に適用されるのに、満たしていない／not_applicable＝この仕事では直接の確認対象にならない（理由を書く。例：条件は製品そのものの性質で、この仕事の成果物では確かめられない）。not_applicable は、製品全体としてその条件を達成したことを意味しない。対象外とした条件を、新しい仕事（discoveries）として追加しない（全体の条件は、その条件を持つ仕事自身で扱われる）。
3. 「利用者の修正」は利用者の意思なので、尊重する。矛盾する結果にしない。
4. この仕事の範囲を超えることはしない。別の仕事が必要だと分かったら、その仕事を discoveries に書く（実行はしない）。この仕事を続けるために、その仕事が先に必要なら blocks_current を true にする。
5. 完了できない時は、無理に埋めず status を incomplete にして、incomplete.kind と理由を書く。kind は：too_large（この仕事が1回で扱うには大きい）／missing_info（情報が足りない）／cannot_do（自分にはできない）／missing_capability（文章だけでは足りず、外の情報やファイルなどの能力が要る）／missing_feature（不足している機能がある）／other。原因が分からなければ other。
6. 書く文は、IT の知識がない人が読んで分かる言葉にする。
7. 「参考情報」がある場合は、確認済みの事実として使ってよい。書かれていないことを、事実として書かない（できる・できないを推測で書かない）。
出力は JSON だけ：
{"status":"done|incomplete","summary":"結果の短い要約","deliverable":"成果物の本文","criteria":[{"id":"C1","met":true,"evidence":"根拠"}],
 "global":[{"item":"T001","criterion":"C1","result":"met|not_met|not_applicable","evidence":"根拠（対象外なら理由）"}],
 "incomplete":{"kind":"too_large|missing_info|cannot_do|missing_capability|missing_feature|other","reason":"理由"},
 "discoveries":[{"title":"短い題名","purpose":"目的","kind":"develop|investigate|verify|other","needs":"text_only|external_info|file_survey|workspace_files|code_exec","criteria":["完了の条件"],"reason":"なぜ必要か（根拠）","blocks_current":false}]}
"""


def run_prompt(ctx, feedback=""):
    it = ctx["item"]
    L = [RUN_RULES, "\n## 仕事", f"{it['id']}: {it['title']}", f"目的: {it['purpose']}", "完了の条件:"]
    L += [f"  {c['id']}: {c['text']}" for c in it["criteria"]]
    for c in ctx["sources"]:
        L.append(f"  （もとの言葉: 「{c}」）")
    if ctx["corrections"]:
        L.append("\n## 利用者の修正（尊重すること）")
        L += [f"- {t}" for t in ctx["corrections"]]
    if ctx["clarifications"]:
        L.append("\n## 確認済みのこと")
        L += [f"- {q} → {a}" for q, a in ctx["clarifications"]]
    L.append("\n## 製品全体に適用する条件")
    if ctx["global"]:
        for g in ctx["global"]:
            L.append(f"{g['id']}: {g['title']} — {g['purpose']}")
            L += [f"    {c['id']}: {c['text']}" for c in g["criteria"]]
            L += [f"    （利用者の修正: {t}）" for t in g["corrections"]]
    else:
        L.append("（なし）")
    if ctx["deps"]:
        L.append("\n## 先に終わった仕事の結果")
        L += [f"{d['id']}: {d['title']} — {d['summary']}" for d in ctx["deps"]]
    if ctx.get("reference"):
        L.append("\n## 参考情報（確認済みの事実）\n" + ctx["reference"])
    if ctx.get("feedback"):
        L.append("\n## 利用者の以前の修正指示（この仕事の成果物について。同じ誤りを繰り返さない。仕事の要求を変えるものではない）")
        L += [f"- {t}" for t in ctx["feedback"]]
    if feedback:
        L.append("\n## 前回の出力の問題（直して、JSON だけをもう一度出力）\n" + feedback)
    return "\n".join(L)


CLASSIFY_RULES = """次の仕事それぞれが、実行する時に必要とする能力を判断してください（利用者には聞きません）。
text_only＝渡された文章だけで済む（考える・まとめる・文章を書く）／external_info＝ウェブなど外の情報が要る／file_survey＝手元のファイルを調べる必要がある／workspace_files＝ファイルを作る・直す／code_exec＝プログラムを動かして確かめる。迷ったら、必要な能力の多い方を選ぶ。
これは判断で、権限の付与ではありません。出力は JSON だけ：{"needs":[{"item":"T001","needs":"text_only"}]}
"""


def classify_prompt(items):
    L = [CLASSIFY_RULES, "\n## 仕事"]
    for i in items:
        L.append(f"{i['id']} ({i['kind']}): {i['title']} — {i['purpose']}")
        L += [f"    {c['id']}: {c['text']}" for c in active_criteria(i)]
    return "\n".join(L)


VERIFY_RULES = """あなたは、成果物が完了の条件を満たしているかを、独立して確かめる担当です。作り手の説明や根拠は渡されていません。下の成果物の本文だけを見て、条件ごとに判定してください。
厳しく見てください：条件を満たしていると成果物から読み取れない場合、具体性がなく役に立たない場合、確かめられない場合は pass を false にし、理由を書く。
製品全体に適用する条件は、条件ごとに verdict を次のどれかにする：met＝この成果物に適用され、満たしている／not_met＝この成果物に適用されるのに、満たしていない／not_applicable＝この成果物では直接の確認対象にならない（理由を書く。製品全体としてその条件を達成したことを意味しない）。成果物が単独で達成できない製品そのものの性質は、not_applicable でよい。適用されるのに満たしていないものを、対象外にしてはいけない。
成果物の本文に「機械が確認した事実」の節がある場合：その節は、作り手の AI の申告ではなく、AI夜勤のプログラムが実際のファイルを読み取って確認した事実です。ファイルが存在すること、その内容・行数・形式は、確かめられた事実として、判定の根拠に使ってください（ファイルが実際に作られたかを、疑う必要はありません）。条件が、機械の確認した事実だけで決まる場合（例：ファイルがあること、決まった行数であること、JSON として読めること）は、その事実で判定してください（事実が条件に合っていれば満たしており、合っていなければ満たしていません）。ただし、機械が確認したのは、その範囲だけです。内容が条件の意味を満たしているかは、機械は確かめていないので、あなたが内容を読んで判定してください。事実の節があることや、形式として読めることを、機械が確認していないこと（内容の意味の正しさ、動作、成果物全体の品質）の根拠にしないでください。「自己申告」と書かれた部分は、確かめられていないので、根拠にしないでください。実行しないと分からない動作は、実行未確認です（機械の事実は、動作の確認の代わりになりません）。
出力は JSON だけ：{"results":[{"id":"C1","pass":true,"reason":"理由"}],"global":[{"item":"T001","criterion":"C1","verdict":"met|not_met|not_applicable","reason":"理由"}]}
"""


def verify_prompt(ctx, deliverable):
    it = ctx["item"]
    L = [VERIFY_RULES, "## 仕事", f"{it['title']} — {it['purpose']}", "完了の条件:"] + [f"  {c['id']}: {c['text']}" for c in it["criteria"]]
    if ctx["global"]:
        L.append("\n## 製品全体に適用する条件（この成果物に適用されるか、満たしているかを判定する）")
        for g in ctx["global"]:
            L += [f"  {g['id']}/{c['id']}: {c['text']}" for c in g["criteria"]]
    if ctx.get("reference"):
        L.append("\n## 参考情報（確認済みの事実。成果物がこれと食い違っていないかも見る）\n" + ctx["reference"])
    L += ["\n## 成果物の本文", deliverable]
    return "\n".join(L)


# ---------------------------------------------------------------- 独立した確認の応答の読み取り
# Python が決めるのは、応答の「形」だけ：判定の欄（pass・verdict）の値と、どの条件への判定か。理由（reason）の文章は読まない。
# 値は合格なのに文章では不合格と述べている、という食い違いは、意味の判断なので、ここでは見つけられない（言葉の検索で代えない）。
class _Pairs(dict):
    """JSON のオブジェクト。同じ名前の欄が重なると、ふつうの読み方では最後の値だけが残るので、全部の組も持つ。"""
    def __init__(self, pairs):
        super().__init__(pairs)
        self.pairs = pairs


def _verdict_value(field, v):
    if field == "pass":
        return "合格" if v is True else "不合格" if v is False else "不明な値"
    return {"met": "合格", "not_met": "不合格", "not_applicable": "対象外"}.get(v if isinstance(v, str) else None, "不明な値")


def _verdicts(text):
    """応答の JSON にある判定を、場所や重なりによらず全部集める。[((item, 条件), 値)]。results の形の判定は、item が None。"""
    out = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            key = (str(x.get("item")), str(x["criterion"])) if "criterion" in x else (None, str(x["id"]) if "id" in x else "条件の指定なし")
            out.extend((key, _verdict_value(k, v)) for k, v in x.pairs if k in ("pass", "verdict"))
            for _, v in x.pairs:
                walk(v)
    for obj in json_objects(text, _Pairs):
        walk(obj)
    return out


def contradictions(text, ctx):
    """応答の中の、構造上の矛盾。同じ条件に違う値の判定がある（asked＝True）か、尋ねていない条件に不合格の判定がある（asked＝False）。"""
    own = {c["id"] for c in ctx["item"]["criteria"]}
    glob = {(g["id"], c["id"]) for g in ctx["global"] for c in g["criteria"]}
    got = {}
    for key, v in _verdicts(text):
        if key not in glob and key[0] is not None and key[1] in own:      # 尋ねていない全体条件の欄に書いた、この仕事の条件への判定
            if v == "対象外":                                             # 全体条件としては対象外、の意味。仕事の条件への判定ではない
                continue
            key = (None, key[1])
        if v not in got.setdefault(key, []):
            got[key].append(v)
    out = []
    for (item, crit), values in got.items():
        asked = (item, crit) in glob or (item is None and crit in own)
        if (len(values) > 1) if asked else ("不合格" in values):
            out.append({"item": item, "criterion": crit, "values": values, "asked": asked})
    return out


def contradiction_text(ind):
    """独立した確認の結果に、判定の食い違いがあれば、その説明。なければ空文字。"""
    return "、".join((c["criterion"] if c["item"] is None else f"{c['item']}/{c['criterion']}")
                     + ("（" + "・".join(c["values"]) + "の、食い違う判定がある）" if c["asked"] else "（尋ねていない条件に、不合格の判定がある）")
                     for c in (ind or {}).get("contradictions") or [])


def read_verification(text, ctx, claims):
    """独立した確認の応答を読む。合格にするのは、理由つきの合格の判定があり、応答の中に食い違う判定がない条件だけ。"""
    try:
        obj = extract_json(text)
        rs = {str(x.get("id")): x for x in obj.get("results", []) if isinstance(x, dict)}
        gs = {(str(x.get("item")), str(x.get("criterion"))): x for x in obj.get("global", []) if isinstance(x, dict)}
    except (ValueError, TypeError):          # JSON がない、results・global が並びでない（null など）：判定なし
        rs, gs = {}, {}
    bad = contradictions(text, ctx)
    clash = {(c["item"], c["criterion"]) for c in bad}
    good = lambda x: bool(x) and x.get("pass") is True and str(x.get("reason", "")).strip()
    vd = lambda x: x.get("verdict") if isinstance(x, dict) and str(x.get("reason", "")).strip() else None
    review, g_unmet = [], []
    for g in ctx["global"]:
        for c in g["criteria"]:
            v = vd(gs.get((g["id"], c["id"])))
            review.append({"item": g["id"], "criterion": c["id"], "executor": claims.get((g["id"], c["id"])), "verifier": v,
                           "reason": str(gs.get((g["id"], c["id"]), {}).get("reason", ""))[:200]})
            if v not in ("met", "not_applicable") or (g["id"], c["id"]) in clash:     # 適用されるのに満たしていない／判定がない／食い違っている
                g_unmet.append([g["id"], c["id"]])
    unmet = [c["id"] for c in ctx["item"]["criteria"] if not good(rs.get(c["id"])) or (None, c["id"]) in clash]
    for c in bad:
        if not c["asked"]:         # 尋ねていない条件への不合格も、満たしていない側に入れる（使う側は、この 2 つの一覧が空のときだけ合格にする）
            unmet.append(c["criterion"]) if c["item"] is None else g_unmet.append([c["item"], c["criterion"]])
    return {"unmet": unmet, "global_unmet": g_unmet, "global_review": review, "reasons": {k: str(v.get("reason", ""))[:200] for k, v in rs.items()},
            **({"contradictions": bad} if bad else {})}


# ---------------------------------------------------------------- 実行の記録
class RunStore:
    def __init__(self, data):
        self.dir = Path(data) / "runs"

    def all(self):
        return [read_json(p) for p in sorted(self.dir.glob("R*.json"))] if self.dir.exists() else []

    def new_id(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        nums = [int(p.stem[1:]) for p in self.dir.glob("R*.json")]
        return f"R{claim_number(self.dir.parent, 'R', nums):03d}"

    def save(self, rec):
        write_json_atomic(self.dir / f"{rec['id']}.json", rec)

    def open_for(self, item_id):
        for r in reversed(self.all()):
            if r["item"] == item_id and not r.get("outcome"):
                return r
        return None

    def last_for(self, item_id):
        rs = [r for r in self.all() if r["item"] == item_id]
        return rs[-1] if rs else None


def validate_result(obj):
    errs = []
    if not isinstance(obj, dict):
        raise BadResult(["JSON のオブジェクトではありません"])
    if obj.get("status") not in ("done", "incomplete"):
        errs.append("status は done か incomplete です")
    if obj.get("status") == "done" and not (str(obj.get("summary", "")).strip() and str(obj.get("deliverable", "")).strip()):
        errs.append("summary（要約）と deliverable（成果物の本文）がありません")
    for key in ("criteria", "global", "discoveries"):
        if obj.get(key) is None:
            obj[key] = []
        elif not isinstance(obj[key], list):
            errs.append(f"{key} は配列です")
    if not errs:
        if not all(isinstance(x, dict) for k in ("criteria", "global", "discoveries") for x in obj[k]):
            errs.append("criteria／global／discoveries の要素はオブジェクトです")
    if errs:
        raise BadResult(errs)
    return obj


class Runner(Organizer):
    """Organizer の呼び出しの保護（機密検査・上限・Ledger・保存・安全停止）をそのまま使う。"""

    def __init__(self, box, backlog, ledger, policy, adapter, profile="fake", env=None, run_id=None, reference="", reference_name=""):
        super().__init__(box, backlog, ledger, policy, adapter, profile, run_id)
        self.env = env
        self.reference_name = reference_name
        self.reference = reference.strip()      # 人間が渡す、確認済みの事実（参考情報）。利用者の原文ではない
        self.pm = Permits(box.data)
        self.store = RunStore(box.data)
        self.stop_file = Path(box.data) / "STOP"
        self.leased = None           # いま実行権を持って実行している仕事
        self.batch = False           # まとめた実行（複数の仕事の同時実行）の中の、1 つ分の実行か
        self.discovered = 0
        self.unattended = False    # 夜勤（無人）の実行か。True なら、夜勤の許可（ans allow --night）がある仕事だけを実行する
        self.last_stop = None      # 全体を止めた BudgetStop（QuotaPause・Halt を含む）。夜勤セッションが停止の種類を見分けるのに使う
        self.log = []          # 利用者に見せる報告（1行ずつ）

    # ---- 許可・停止の確認（選択・着手・呼び出し直前・段階の境界・受け入れ前） ----
    def _check(self, iid):
        it = self.bl.get_item(iid)
        why = self.pm.check_before_run(it)
        if why:
            raise PermitLost(why)
        if self.unattended and not self.pm.night_ok(it):
            raise PermitLost("夜勤の許可がありません")
        if self.stop_file.exists():
            raise StopRequested("停止の依頼がありました")
        return it

    # ---- 選択 ----
    def capability(self, it):
        """AI が判断した必要な能力（needs）と、実際に使える環境能力は別。戻り値：(使える, 理由)"""
        need = it.get("needs")
        if not need:
            return False, "必要な能力がまだ判断されていません（ans classify）"
        if need == "text_only":
            return True, ""
        if self.env is not None:
            caps = self.env.capabilities()
            req = self.env.required_caps(need) if hasattr(self.env, "required_caps") else [need]
            missing = [c for c in req if caps.get(c) != "verified"]
            if not missing:
                return True, ""
            return False, f"必要な環境能力（{need}：" + ", ".join(missing) + "）が確認されていないため、実行しません"
        return False, f"必要な環境能力（{need}）が確認されていないため、実行しません"

    def eligible(self, it):
        """(実行してよい, 理由, 保留にするか)。AI を使わない。"""
        iid = it["id"]
        if it["state"] in ("cancelled", "merged"):
            return False, "取り消し・統合済みです", False
        if it["state"] in ("accepted", "in_review", "adopted"):
            return False, "実行済みです", False
        if it["state"] == "held":
            h = it.get("hold") or {}
            if h.get("kind") == "direct_incomplete":
                return False, "完了できなかった仕事です。内容を直すか、許可し直すと、もう一度実行できます", False
            if h.get("kind") == "blocked":
                states = {b: self.bl.get_item(b)["state"] for b in it.get("blocked_by", [])}
                if any(s not in ("accepted", "adopted", "cancelled", "merged") for s in states.values()):
                    return False, "先に必要な仕事（" + ", ".join(sorted(states)) + "）が終わっていません", False
        elif it["state"] not in ("ready", "running"):
            return False, "まだ準備ができていません", False
        from .delegate import Delegations
        dl = Delegations(self.box.data).active(iid)
        if dl:
            return False, f"外部AIへ委託中です（{dl['id']}）。重複して実行しません", False
        s = self.pm.status(it)
        if s == "none":
            return False, "実行が許可されていません", False
        if s == "stale":
            return False, "許可が外れています（" + (self.pm.stale_reason(it) or "内容が変わったため") + "）。もう一度許可してください", False
        if self.unattended and not self.pm.night_ok(it):
            return False, "夜勤の許可がありません（人間が見ている間の許可だけです。夜勤で実行するなら ans allow --night）", False
        if any(d["item"] == iid for d in self.bl.decisions("open")):
            return False, "ご回答待ちの質問があります", False
        if it.get("stale_source"):
            return False, "もとの文章が訂正されています", False
        deps = [d for d in it.get("depends_on", []) if self.bl.get_item(d)["state"] not in ("accepted", "adopted", "cancelled", "merged")]
        if deps:
            return False, "先にやること（" + ", ".join(deps) + "）が終わっていません", False
        ok, why = self.capability(it)
        if not ok:
            return False, why, why.startswith("必要な環境能力")
        return True, "", False

    def select(self, ids=None):
        order = self.bl.order()
        want = order if not ids else [i for i in ids]
        out, skipped = [], []
        for iid in want:
            it = self.bl.get_item(iid)
            if not ids and it["state"] in ("cancelled", "merged", "accepted", "in_review", "adopted"):
                continue
            ok, why, hold = self.eligible(it)
            if ok:
                out.append(iid)
            else:
                skipped.append((iid, why, hold))
        return out, skipped

    # ---- 文脈（補正と全体の条件の引き継ぎ。Python が組み立てる） ----
    def context(self, it):
        items = self.bl.items()
        glob = [i for i in items if i.get("scope") == "product_wide" and i["state"] not in ("cancelled", "merged") and i["id"] != it["id"]]
        deps = []
        for d in it.get("depends_on", []):
            r = self.store.last_for(d)
            if r and r.get("outcome") in ("accepted", "in_review") and r.get("result"):
                deps.append({"id": d, "title": self.bl.get_item(d)["title"], "summary": str(r["result"].get("summary", ""))[:600]})
        return {"item": {"id": it["id"], "title": it["title"], "purpose": it["purpose"],
                         "criteria": [{"id": c["id"], "text": c["text"]} for c in active_criteria(it)]},
                "sources": sorted({f["text"] for c in active_criteria(it) for f in c.get("fragments", [])}),
                "corrections": [c["text"] for c in it.get("corrections", [])],
                "clarifications": [[c["question"], c["answer"]] for c in it.get("clarifications", [])],
                "global": [{"id": g["id"], "title": g["title"], "purpose": g["purpose"],
                            "criteria": [{"id": c["id"], "text": c["text"]} for c in active_criteria(g)],
                            "corrections": [c["text"] for c in g.get("corrections", [])]} for g in glob],
                "deps": deps, "reference": self.reference, "feedback": deliverable_feedback(self.box.data, it["id"])}

    # ---- 検証（Python が機械的に。意味の正しさは保証しない：R2 は人間のレビュー） ----
    def verify(self, it, ctx, res):
        cmap = {str(c.get("id")): c for c in res["criteria"]}
        unmet = [c["id"] for c in ctx["item"]["criteria"]
                 if not (cmap.get(c["id"]) and cmap[c["id"]].get("met") is True and str(cmap[c["id"]].get("evidence", "")).strip())]
        gmap = {(str(g.get("item")), str(g.get("criterion"))): g for g in res["global"]}
        unmet_g, applied, na = [], [], []
        for g in ctx["global"]:
            for c in g["criteria"]:
                x = gmap.get((g["id"], c["id"]))
                r = global_result(x)
                if r == "met" and str(x.get("evidence", "")).strip():
                    applied.append([g["id"], c["id"]])
                elif r == "not_applicable" and str(x.get("evidence", "")).strip():
                    na.append([g["id"], c["id"]])         # 対象外（理由つき）。製品全体として達成したことを意味しない
                else:
                    unmet_g.append([g["id"], c["id"]])
        out = {"ok": not unmet and not unmet_g, "unmet": unmet, "global_unmet": unmet_g, "global_applied": applied, "global_na": na}
        if (res.get("code") or {}).get("tests_ok") is False:       # 確認コマンドが通っていない：機械的な不合格（AI の申告で覆せない）
            out.update(ok=False, why="確認コマンドが通りませんでした（コアが隔離環境で実行した結果）")
        return out

    # ---- 1仕事の直接実行 ----
    def before_reserve(self):
        """呼び出しの枠を確保する直前（確保と同じロックの中）。仕事の実行中に停止の依頼があれば、新しい呼び出しをしない。"""
        if not self.leased:
            return
        if self.stop_file.exists():
            raise StopRequested("停止の依頼がありました")
        why = lease.stopping(self.box.data, self.run_id)       # 同時に実行しているほかの仕事が、全体を止める条件に当たった
        if why:
            raise BudgetStop("同時に実行していたほかの仕事が止まったため、新しい呼び出しをしません（" + why + "）")

    def run_item(self, iid):
        """仕事を 1 つ実行する。実行権を取り、終わったら（完了・中断のどちらでも）放す。"""
        lease.acquire(self.box.data, iid, self.run_id)
        self.leased = iid
        try:
            return self._run_item(iid)
        except SimulatedCrash:
            lease.abandon(self.box.data, iid)       # 試験：強制終了では、実行権のファイルが残る
            raise
        finally:
            self.leased = None
            lease.release(self.box.data, iid)

    def _run_item(self, iid):
        it = self._check(iid)
        ctx = self.context(it)
        ch = hashlib.sha256(json.dumps(ctx, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        rec = self.store.open_for(iid)
        if rec and rec.get("ctx") != ch:                 # 内容・条件が変わった：前の結果は使わず、最初から
            rec.update(state="started", ctx=ch, result=None, calls=0, verification=None, interrupted=None)
        if not rec:
            rec = {"id": self.store.new_id(), "item": iid, "state": "started", "ts": iso(utc_now()), "ctx": ch, "calls": 0,
                   "item_hash": content_hash(it), "global_hash": self.pm.global_now(),
                   "outcome": None, "permit": (self.pm.current(iid) or [{}])[0].get("id"), "profile": self.profile}
            append_event(self.box.data, "run_started", id=rec["id"], item=iid)
        rec["interrupted"] = None
        if self.reference:       # 実際に使った参考情報とその版（内容の指紋と全文）。実行担当と独立した確認は、同じ参考情報を使う
            rec["reference"] = {"name": self.reference_name, "sha256": hashlib.sha256(self.reference.encode("utf-8")).hexdigest()[:16],
                                "chars": len(self.reference), "text": self.reference}
        else:
            rec.pop("reference", None)
        self.store.save(rec)
        crash_point("run:after_start")
        it["state"] = "running"
        self.bl.save_item(it)
        try:
            return self._run(it, ctx, rec)
        except (PermitLost, StopRequested, BudgetStop) as e:
            cat = "permit" if isinstance(e, PermitLost) else ("stop" if isinstance(e, StopRequested) else "budget")
            reason = str(e.reason if isinstance(e, BudgetStop) else e)
            if isinstance(e, BudgetStop) and reason.startswith("安全停止"):
                cat = "safety"
            elif isinstance(e, Halt):
                cat = "halt"          # 人間が原因を確認するまで続ける停止（認証・追加利用など）
            elif isinstance(e, QuotaPause):
                cat = "quota"         # 利用枠の回復で続けられる停止
            elif isinstance(e, ResponseFailure):
                cat = "unknown"       # AI の応答が得られなかった：原因は特定できない（内部の上限 budget とは区別する）
            rec["interrupted"] = {"category": cat, "reason": reason, "ts": iso(utc_now())}
            if self.batch and isinstance(e, BudgetStop):       # 同時に実行しているほかの仕事に、止まる条件に当たったことを、すぐ知らせる
                lease.set_stopping(self.box.data, self.run_id, reason)
            self.store.save(rec)
            cur = self.bl.get_item(iid)
            if cur["state"] == "running":      # 状態は元に戻す（実行の記録が途中であることを示す。再開できる）
                cur["state"] = "ready"
                self.bl.save_item(cur)
            append_event(self.box.data, "run_interrupted", id=rec["id"], item=iid, category=cat)
            raise

    def _run(self, it, ctx, rec):
        iid, cap = it["id"], self.policy.get("max_calls_per_item", 2)
        res = rec.get("result") if rec["state"] in ("executed", "verified") else None
        if res is None:
            feedback, tries = "", 0
            while res is None:
                self._check(iid)
                if rec["calls"] >= cap or tries >= 2:          # 実行の試行は2回まで（形式の不備のやり直し1回）
                    if feedback:
                        return self._incomplete(it, rec, "ai_ability", "推定", "AI の出力が続けて正しい形式になりませんでした（" + feedback.replace("\n", " ")[:120] + "）", None)
                    return self._incomplete(it, rec, "budget", "確定", f"この仕事に使える呼び出しの上限（{cap} 回）に達しました", None)
                try:
                    text, stop = self._execute(it, ctx, rec, feedback)
                except BadResult as e:                     # 作業領域への変更を Guard が退けた（何も書いていない）
                    rec["calls"] += getattr(e, "calls", 1)
                    tries += 1
                    self.store.save(rec)
                    feedback = "\n".join(f"- {x}" for x in e.args[0][:6])
                    continue
                rec["calls"] += 1
                tries += 1
                self.store.save(rec)
                try:
                    res = validate_result(extract_json(text))
                except (ValueError, BadResult) as e:
                    feedback = "\n".join(f"- {x}" for x in (e.args[0] if isinstance(e, BadResult) else [str(e)])[:6])
                    if stop in ("max_tokens", "length"):
                        return self._incomplete(it, rec, "granularity", "推定", "出力が上限で途中で切れました。仕事が大きい可能性があります", None)
                    res = None
            rec.update(state="executed", result=res)
            self.store.save(rec)
        crash_point("run:after_exec")
        self._check(iid)
        ver = self.verify(it, ctx, res)
        rec.update(state="verified", verification=ver)
        self.store.save(rec)
        crash_point("run:after_verify")
        if res["status"] == "done" and ver["ok"] and (it.get("assurance", "R1") != "R0" or res.get("code")):     # コードの成果物は、R0 でも独立した確認が要る
            ver = self._independent(it, ctx, rec, ver)             # R1・R2：独立した確認（新しいセッション。成果物だけを渡す）
            crash_point("run:after_review")
        new_ids, blocks = self._discoveries(it, rec, res)
        it = self._check(iid)                                   # 受け入れる前に、もう一度
        if blocks:
            return self._block(it, rec, new_ids, res)
        if res["status"] == "done" and ver["ok"]:
            return self._accept(it, rec, new_ids)
        if res["status"] == "done":
            conf = "AI の判定" if ver.get("independent") == "fail" else "確定"
            return self._incomplete(it, rec, "verification_failed", conf, ver.get("why") or self._unmet_text(ver, res, rec.get("independent")), new_ids)
        inc = res.get("incomplete") if isinstance(res.get("incomplete"), dict) else {}
        cat = AI_KIND_TO_CATEGORY.get(inc.get("kind"), "unknown")
        return self._incomplete(it, rec, cat, "AI の申告" if cat != "unknown" else "不明",
                                str(inc.get("reason") or res.get("summary") or "").strip() or "理由は示されませんでした", new_ids)

    def ai_verify(self, ctx, deliverable, claims):
        """独立した AI の確認を1回行い、結果を返す（作り手の根拠は渡さない）。claims は実行担当の全体条件の判断（記録の比較用だけ。AI には渡さない）。"""
        r = self.call("verify", verify_prompt(ctx, deliverable), {"item": ctx["item"]["id"], "ctx": ctx})
        if r.status != "ok":
            raise ResponseFailure(r.status)
        return read_verification(r.text, ctx, claims)

    def _independent(self, it, ctx, rec, ver):
        """独立した AI の確認（作り手の根拠は渡さない）。AI の判定であり、人が内容を確かめたことではない。"""
        ind = rec.get("independent")
        if ind is None:
            self._check(it["id"])
            if rec["calls"] >= self.policy.get("max_calls_per_item", 3):
                return {**ver, "ok": False, "independent": "skipped", "unmet": [], "global_unmet": [], "why": "この仕事に使える呼び出しの上限に達したため、独立した確認ができませんでした"}
            claims = {(g["item"], g["criterion"]): global_result(g) for g in rec["result"].get("global", []) if isinstance(g, dict)}
            ind = self.ai_verify(ctx, str(rec["result"].get("deliverable", "")), claims)
            rec["calls"] += 1
            rec["independent"] = ind
            self.store.save(rec)
        ok = not ind["unmet"] and not ind["global_unmet"]
        return {**ver, "ok": ver["ok"] and ok, "independent": "pass" if ok else "fail", "unmet": ind["unmet"], "global_unmet": ind["global_unmet"]}

    def _execute(self, it, ctx, rec, feedback):
        if it.get("needs") == "text_only":
            r = self.call("run", run_prompt(ctx, feedback), {"item": it["id"], "ctx": ctx})
            if r.status != "ok":
                raise ResponseFailure(r.status)
            return r.text, r.stop_reason
        if hasattr(self.env, "prepare_workspace"):      # 作業領域・コード実行（案P。AI はツールなし）
            from . import code
            return code.execute(self, it, ctx, rec, feedback)
        out = self.env.execute(it, ctx)          # 環境アダプタ（能力が verified の時だけ。S4 では Fake のみ）
        return (out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)), "end_turn"

    @staticmethod
    def _unmet_text(ver, res=None, ind=None):
        """保留の理由の文面。だれの判断かを分けて書く：作り手の AI の自己申告で止まったのか、独立した AI の確認が不合格にしたのか。"""
        parts = []
        if ver.get("independent") == "fail":       # 独立した確認を行い、確認 AI が不合格にした（作り手の AI は、満たしたと申告していた）
            ind = ind or {}
            why = {str(k): str(v).strip() for k, v in (ind.get("reasons") or {}).items()}
            clash = {(c["item"], c["criterion"]) for c in ind.get("contradictions") or []}
            unmet, g_unmet = [u for u in ver["unmet"] if (None, u) not in clash], [(a, b) for a, b in ver["global_unmet"] if (a, b) not in clash]
            if clash:
                parts.append("独立した AI の確認を行いましたが、確認 AI の応答の中で判定が食い違っているため、合格として扱っていません: " + contradiction_text(ind))
            if unmet:
                parts.append("独立した AI の確認を行い、確認 AI が、満たしていると確かめられないと判定した完了条件: "
                             + ", ".join(f"{u}（確認 AI の理由：{why[u]}）" if why.get(u) else f"{u}（確認 AI は、合格の判定と理由を示しませんでした）" for u in unmet))
            if g_unmet:
                g = {(str(x.get("item")), str(x.get("criterion"))): x for x in ind.get("global_review") or [] if isinstance(x, dict)}

                def one(a, b):
                    x = g.get((str(a), str(b))) or {}
                    r = str(x.get("reason", "")).strip()
                    return f"{a}/{b}（確認 AI の理由：{r}）" if x.get("verifier") and r else f"{a}/{b}（確認 AI は、判定と理由を示しませんでした）"
                parts.append("確認 AI が、満たしていると判定しなかった製品全体の条件: " + ", ".join(one(a, b) for a, b in g_unmet))
            parts.append("作り手の AI は、満たした（実装した）と自己申告していました（その説明は、確認 AI には渡していません）")
            return " ／ ".join(parts)
        if ver["unmet"]:
            ev = {str(c.get("id")): str(c.get("evidence", "")).strip() for c in (res or {}).get("criteria", []) if isinstance(c, dict)}
            parts.append("作り手の AI の自己申告で、満たしている（実装した）と言えない完了条件: "
                         + ", ".join(f"{u}" + (f"（作り手の AI の説明：{ev[u][:60]}）" if ev.get(u) else "（説明なし）") for u in ver["unmet"])
                         + "。独立した AI の確認には進んでいません")
        if ver["global_unmet"]:
            parts.append("製品全体の条件（作り手の AI の自己申告で、満たしていると言えない）: " + ", ".join(f"{a}/{b}" for a, b in ver["global_unmet"]))
        return " ／ ".join(parts)

    # ---- 結果の確定 ----
    def _finish(self, rec, outcome, **extra):
        rec.update(outcome=outcome, finished=iso(utc_now()), **extra)
        self.store.save(rec)
        append_event(self.box.data, "run_finished", id=rec["id"], item=rec["item"], outcome=outcome)

    def _accept(self, it, rec, new_ids):
        r2 = it.get("assurance") == "R2"
        it["state"] = "in_review" if r2 else "accepted"
        it["last_run"] = rec["id"]
        it.pop("hold", None)
        self.bl.save_item(it)
        basis = "independent_ai" if rec.get("independent") is not None else "ai_self_report"
        self._finish(rec, "in_review" if r2 else "accepted", discovered=new_ids, basis=basis)
        na = (rec.get("verification") or {}).get("global_na") or []
        note = ("。全体の条件のうち、この仕事では直接確認できないもの（" + ", ".join(f"{a}/{b}" for a, b in na) + "）は、製品全体として達成したことにはなりません") if na else ""
        how = "別の AI の確認でも条件を満たしていました" if basis == "independent_ai" else "AI の自己申告で条件がそろっています（別の確認はしていません）"
        self.log.append(f"{it['id']}: " + ("実行しました。" + how + "。人間のレビュー待ちです" if r2 else "実行しました。" + how + "。人が内容を確かめたわけではなく、採用もまだです" + note))
        return rec

    def _incomplete(self, it, rec, cat, conf, reason, new_ids):
        it = self.bl.get_item(it["id"])
        it["state"] = "held"
        it["last_run"] = rec["id"]
        it["hold"] = {"kind": "direct_incomplete", "category": cat, "confidence": conf, "reason": reason, "run": rec["id"]}
        self.bl.save_item(it)
        self._finish(rec, "incomplete", category=cat, confidence=conf, reason=reason, discovered=new_ids or [])
        self.log.append(f"{it['id']}: 直接実行では完了できませんでした（{CATEGORY_JA[cat]}／{conf}）。保留にしました")
        return rec

    def _block(self, it, rec, new_ids, res):
        it = self.bl.get_item(it["id"])
        it["state"] = "held"
        it["hold"] = {"kind": "blocked", "by": new_ids, "run": rec["id"]}
        it["blocked_by"] = sorted(set(it.get("blocked_by", [])) | set(new_ids))     # 実行時の待ち。許可の内容の指紋に含めない
        it["last_run"] = rec["id"]
        self.bl.save_item(it)
        self._finish(rec, "blocked", category="missing_feature", confidence="AI の申告", reason=str(res.get("summary", ""))[:300], discovered=new_ids)
        self.log.append(f"{it['id']}: 先に必要な仕事（{', '.join(new_ids)}）が見つかったため、待ちにしました。その仕事を許可して実行すると、続けられます")
        return rec

    # ---- 発見した別の仕事の追加（常に実行未許可。上限つき。元の仕事の内容は変えない） ----
    def _discoveries(self, it, rec, res):
        new_ids, blocks = [], False
        cap = self.policy.get("max_discoveries_per_run", 3)
        for d in res.get("discoveries", []):
            title, purpose, reason = (str(d.get(k, "")).strip() for k in ("title", "purpose", "reason"))
            if not (title and purpose and reason):
                continue
            kind = d.get("kind") if d.get("kind") in KINDS else "develop"
            crit = [str(c).strip() for c in (d.get("criteria") or []) if str(c).strip()][:3] or [purpose]
            active = [i for i in self.bl.items() if i["state"] not in ("cancelled", "merged")]
            dup = next((i for i in active if norm(i["title"]) == norm(title)), None)
            if dup:
                if dup["id"] != it["id"]:
                    new_ids.append(dup["id"]) if d.get("blocks_current") else None
                    cur = self.bl.get_item(it["id"])
                    if dup["id"] not in cur.get("relates_to", []):
                        cur["relates_to"] = sorted(set(cur.get("relates_to", [])) | {dup["id"]})
                        self.bl.save_item(cur)
            elif self.discovered < cap:
                nid = self.bl.new_item_id()
                item = {"id": nid, "title": title, "purpose": purpose, "kind": kind, "state": "organized",
                        "criteria": [{"id": f"C{j}", "text": c, "fragments": [], "from_discovery": rec["id"]} for j, c in enumerate(crit, 1)],
                        "sources": [], "depends_on": [], "relates_to": [it["id"]], "created_utc": iso(utc_now()), "rev": 1,
                        "profile": self.profile, "origin": "ai_discovered",
                        "discovered_from": {"item": it["id"], "run": rec["id"], "reason": reason}}
                if d.get("needs") in NEEDS:
                    item["needs"], item["needs_by"] = d["needs"], "ai"
                self.bl.refresh_state(item)
                self.bl.save_item(item)
                self.discovered += 1
                new_ids.append(nid)
                append_event(self.box.data, "discovered", id=nid, by=it["id"], run=rec["id"])
                self.log.append(f"{it['id']}: 新しい仕事 {nid}「{title}」を見つけて、バックログに追加しました（実行は未許可）")
            else:
                self.log.append(f"{it['id']}: 見つけた仕事「{title}」は、1回の実行で追加できる件数の上限のため、追加しませんでした")
                continue
            blocks = blocks or bool(d.get("blocks_current"))
        rec["discovered"] = new_ids
        self.store.save(rec)
        return new_ids, blocks and bool(new_ids)

    # ---- 全体の実行 ----
    def run_all(self, ids=None, keep_stop=False):
        if self.stop_file.exists() and not keep_stop and not lease.others(self.box.data):
            self.stop_file.unlink()          # 前の停止の依頼は引き継がない（定時起動の夜勤は keep_stop=True：人間の停止の依頼を消さない）
        tried = set()
        for _ in range(5):                      # 先に必要な仕事が終わって、続きが実行できるようになった分も、同じ実行で続ける
            todo, skipped = self.select(ids)
            todo = [i for i in todo if i not in tried]
            if not todo:
                break
            if self._run_list(todo):
                return self.log
            tried.update(todo)
        todo, skipped = self.select(ids)
        for iid, why, hold in skipped:
            if iid in tried:
                continue
            if hold:
                it = self.bl.get_item(iid)
                it["state"], it["hold"] = "held", {"kind": "capability", "need": it.get("needs"), "reason": why}
                self.bl.save_item(it)
            self.log.append(f"{iid}: {why}")
        return self.log

    def _run_list(self, todo):
        """戻り値：True なら、全体を止める（上限・停止・安全）。"""
        for iid in todo:
            try:
                cur = self.bl.get_item(iid)               # 前の仕事の結果（追加・補正）を踏まえて、毎回確かめ直す
                ok, why, _ = self.eligible(cur)
                if not ok:
                    self.log.append(f"{iid}: {why}")
                    continue
                if cur["state"] == "held":                # 待ちが解けた
                    cur["state"] = "ready"
                    cur.pop("hold", None)
                    self.bl.save_item(cur)
                self.run_item(iid)
            except PermitLost as e:
                self.log.append(f"{iid}: 許可が外れました（{e}）。状態を保存して、この仕事は止めました")
            except StopRequested:
                self.log.append("停止の依頼があったため、状態を保存して止まりました。続きは ans resume")
                return True
            except BudgetStop as b:
                self.last_stop = b
                self.log.append(f"{iid}: 停止しました（{b.reason}）。状態を保存しました。続きは ans resume")
                return True
        return False

    def resumable(self):
        return [r["item"] for r in self.store.all() if not r.get("outcome")]

    # ---- 必要な能力の判断（AI が判断する。利用者には聞かない。権限の付与ではない） ----
    def classify(self):
        todo = [i for i in self.bl.items() if i["state"] not in ("cancelled", "merged") and not i.get("needs")]
        if not todo:
            return []
        ids = {i["id"] for i in todo}
        feedback = ""
        for _ in (1, 2):
            r = self.call("classify", classify_prompt(todo) + (("\n\n## 前回の出力の問題\n" + feedback) if feedback else ""),
                          {"items": [{"id": i["id"], "kind": i["kind"]} for i in todo]})
            if r.status != "ok":
                raise StoreError(f"AI の応答が得られませんでした（{r.status}）。何も変更していません")
            try:
                rows = extract_json(r.text).get("needs")
                if not isinstance(rows, list):
                    raise ValueError("needs がありません")
                bad = [x for x in rows if not isinstance(x, dict) or x.get("item") not in ids or x.get("needs") not in NEEDS]
                if bad:
                    raise ValueError(f"item または needs が不正です: {bad[:3]}")
                break
            except ValueError as e:
                feedback, rows = str(e), None
        if rows is None:
            raise StoreError("AI の判断を検証で通せませんでした。何も変更していません: " + feedback)
        out = []
        for x in rows:
            it = self.bl.get_item(x["item"])
            it["needs"], it["needs_by"] = x["needs"], "ai"
            it["rev"] = it.get("rev", 1) + 1
            self.bl.save_item(it)
            out.append((it["id"], x["needs"]))
        append_event(self.box.data, "needs_classified", items=[i for i, _ in out])
        return out
