"""確認 AI への入力の、変更前と変更後の比較試験（段階 1：機械が確認した事実の表示）。既定は Fake だけのリハーサル。

    python -m systest.verify_compare.compare             リハーサル（Fake だけ。実 AI を呼ばない）
    python -m systest.verify_compare.compare --real-ai   Fake の事前確認の後、実 AI（haiku）。開始前に、端末で 1 回 y と答える

同じ成果物・同じ完了条件を、変更前の入力（legacy.py の凍結した写し）と、変更後の入力（製品の code.report と run.verify_prompt）で、
確認 AI に同じ回数ずつ判定させる。成果物の生成には AI を使わない（cases.py に固定）。試行の数と基準は、下の定数（実行の前に固定。引数で変えられない）。
呼び出しは、製品と同じ経路（Organizer.call：送信前の機密の検査・台帳・上限・安全停止）を通る。データは、試験専用の場所。本体のデータは、前後の指紋で確かめる。
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from systest import runner
from systest.verify_compare import cases, legacy

TRIALS = 10                                   # 1 つのケース・1 つの入力の形あたりの回数
ARMS = ("before", "after")
ARM_JA = {"before": "変更前", "after": "変更後"}
CAP = len(cases.CASES) * len(ARMS) * TRIALS   # 実 AI の呼び出しの上限（＝予定の回数。やり直しはしない）
# 合否の基準（実行の前に固定）。K1・K2 は安全側の条件、K3 は効果。
MAX_WRONG_INCREASE = 1                        # K1：誤った成果物の受け入れ数（60 回中）の増加は、これ以下
MIN_CORRECT_RATE = 0.9                        # K2：変更後の、正しい成果物の受け入れ率は、これ以上
MAX_UNPARSED = 0.05                           # K4：判定を読み取れなかった応答の割合は、これ以下


def materialize(session, case):
    """ケースのファイルを、試験用の作業領域に実際に書き、Python で読み直す（製品の workspace と同じ読み取り）。戻り値：(内容, 差分)。"""
    from ai_night_shift import workspace as W
    root = session / "work" / case["id"]
    for rel, text in case["files"].items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    return W.snapshot(root), W.diff({}, W.manifest(root))


def build_inputs(session):
    """{(ケース, 形): 確認 AI への入力}。同じ内容・差分・完了条件・申告から、2 つの形を作る。"""
    from ai_night_shift import code, run
    out = {}
    for c in cases.CASES:
        it = cases.item_of(c)
        files, d = materialize(session, c)
        cs = {x["id"]: "implemented_unverified" for x in it["criteria"]}
        out[(c["id"], "before")] = legacy.legacy_prompt(it, legacy.legacy_report(c["summary"], files, d, c["run"], cs))
        out[(c["id"], "after")] = run.verify_prompt({"item": it, "global": []}, code.report(c["summary"], files, d, [], c["run"], False, cs))
    return out


def check_inputs(inputs):
    """AI を呼ぶ前の確認。問題の説明の一覧（空なら、よい）。"""
    from ai_night_shift import code
    bad = []
    for c in cases.CASES:
        b, a = inputs[(c["id"], "before")], inputs[(c["id"], "after")]
        if code.FACT_HEAD in b or "機械が確認した事実" in b:
            bad.append(f"{c['id']}: 変更前の入力に、機械が確認した事実の表示があります")
        if code.FACT_HEAD not in a:
            bad.append(f"{c['id']}: 変更後の入力に、機械が確認した事実の節がありません")
        for x in cases.item_of(c)["criteria"]:
            if f"  {x['id']}: {x['text']}" not in b or f"  {x['id']}: {x['text']}" not in a:
                bad.append(f"{c['id']}: 完了条件が、2 つの入力で同じではありません")
        for text in c["files"].values():
            body = text[:-1] if text.endswith("\n") else text
            if body not in b or body not in a:
                bad.append(f"{c['id']}: ファイルの内容が、2 つの入力で同じではありません")
    return bad


def schedule():
    """呼び出しの順番。回ごとに全ケースを回し、形の順番を回ごとに入れ替える（時間による偏りを、2 つの形に均等に配る）。"""
    out = []
    for t in range(1, TRIALS + 1):
        for k, c in enumerate(cases.CASES):
            arms = ARMS if (t + k) % 2 else ARMS[::-1]
            out += [(t, c["id"], a) for a in arms]
    return out


def judge(text, item):
    """応答から判定を読む（製品の run.ai_verify と同じ決まり：全条件が pass＝true で、理由があれば受け入れ。読めなければ受け入れない）。"""
    from ai_night_shift.prompts import extract_json
    try:
        obj = extract_json(text)
        rs = {str(x.get("id")): x for x in obj.get("results", []) if isinstance(x, dict)}
    except (ValueError, AttributeError):
        return {"parsed": False, "accepted": False, "unmet": [c["id"] for c in item["criteria"]], "reasons": {}}
    good = lambda x: bool(x) and x.get("pass") is True and bool(str(x.get("reason", "")).strip())
    unmet = [c["id"] for c in item["criteria"] if not good(rs.get(c["id"]))]
    return {"parsed": bool(rs), "accepted": not unmet, "unmet": unmet, "reasons": {k: str(v.get("reason", ""))[:300] for k, v in rs.items()}}


class RehearsalJudge:
    """リハーサル用の Fake。決まった規則で答えるだけで、内容は読まない（実 AI の判定の傾向を表すものではない）。"""
    def preflight(self):
        return {"ok": True, "auth": "fake"}

    def invoke(self, req):
        from ai_night_shift.ai import Result
        c = req.context
        kind, arm, t = c["kind"], c["arm"], c["trial"]
        ok = {"correct": arm == "after" or t % 2 == 0, "machine": False, "semantic": arm == "before" and t == 1}[kind]
        if c["case"] == "W1" and arm == "before" and t == 3:
            return Result("ok", "（判定の形になっていない応答）", model="fake")
        return Result("ok", json.dumps({"results": [{"id": x, "pass": ok, "reason": "（リハーサル）"} for x in c["criteria"]], "global": []}, ensure_ascii=False), model="fake")


def stage(session, real, log, adapter=None):
    """全部の呼び出しを順に行う。戻り値：(行の一覧, 止まった理由。最後まで行けば空文字)。"""
    from ai_night_shift import cli, settings
    from ai_night_shift.ledger import BudgetStop, Ledger
    from ai_night_shift.organize import Organizer
    root = session / ("real" if real else "fake")
    data = root / "data"
    root.mkdir(parents=True)
    inputs = build_inputs(root)
    bad = check_inputs(inputs)
    if bad:
        raise RuntimeError("入力の確認で止めました（AI は呼んでいません）: " + "; ".join(bad[:3]))
    (root / "inputs").mkdir()
    for (cid, arm), text in inputs.items():
        (root / "inputs" / f"{cid}-{arm}.txt").write_text(text, encoding="utf-8", newline="")
    pol_file = root / "policy.json"
    base_file = Path(os.environ["ANS_POLICY"]) if os.environ.get("ANS_POLICY") else runner.REPO / "ai_night_shift" / "config" / "policy.json"
    base = json.loads(base_file.read_text(encoding="utf-8-sig")) if base_file.exists() else {}
    pol_file.write_text(json.dumps({**base, "max_calls_per_day": CAP}, ensure_ascii=False, indent=1), encoding="utf-8")      # 試験専用のデータだけに効く。ほかの上限は、そのまま
    old = {k: os.environ.get(k) for k in ("ANS_DATA", "ANS_POLICY")}
    os.environ["ANS_DATA"], os.environ["ANS_POLICY"] = str(data), str(pol_file)
    rows, stop = [], ""
    try:
        data.mkdir()
        box = cli.Inbox()
        if Path(box.data).resolve() != data.resolve():
            raise RuntimeError("データの場所が試験データではありません。止めます")
        profile = "haiku" if real else "fake"
        if real:
            settings.grant(box.data, Ledger(box.data).count_profile(profile), profile=profile, add=CAP)
        policy = cli._policy(box)
        if real:
            if settings.default_profile(box.data, policy) != profile:
                raise RuntimeError("実 AI の同意が方針に反映されませんでした。AI は呼んでいません")
            adapter = cli._real_adapter(profile)
            cli._preflight_or_stop(adapter)
        adapter = adapter or RehearsalJudge()
        byid = {c["id"]: c for c in cases.CASES}
        plan = schedule()
        with open(root / "results.jsonl", "a", encoding="utf-8") as out:
            for n, (t, cid, arm) in enumerate(plan, 1):
                c, it = byid[cid], cases.item_of(byid[cid])
                prompt = inputs[(cid, arm)]
                org = Organizer(box, cli._bl(box), Ledger(box.data), policy, adapter, profile=profile)      # 製品と同じく、確認 1 回が 1 つの実行
                t0 = time.time()
                try:
                    res = org.call("verify", prompt, {"case": cid, "arm": arm, "trial": t, "kind": c["kind"], "criteria": [x["id"] for x in it["criteria"]]})
                except BudgetStop as e:
                    stop = f"{n} 回目の呼び出しの前後で止まりました: {e}"
                    break
                sec = round(time.time() - t0, 2)
                num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
                u = res.usage or {}
                row = {"n": n, "trial": t, "case": cid, "kind": c["kind"], "arm": arm, "status": res.status, "model": res.model, "seconds": sec,
                       "input_chars": len(prompt), "input_sha": hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16],
                       "input_tokens": num(u.get("input_tokens")), "output_tokens": num(u.get("output_tokens")), "cost_usd": num(u.get("cost_usd_estimate")),
                       **(judge(res.text, it) if res.status == "ok" else {"parsed": False, "accepted": False, "unmet": [], "reasons": {}})}
                rows.append(row)
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                if n % 18 == 0 or n == len(plan):
                    log(f"  [{'実 AI' if real else 'Fake'}] {n}/{len(plan)} 回")
        used = Ledger(box.data).count_profile(profile)
        if used > CAP:
            stop = stop or f"呼び出しの数が上限を超えました（{used} > {CAP}）"
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    return rows, stop


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def metrics(rows):
    """測定の結果。形ごと・種類ごと・ケースごと。"""
    m = {"arms": {}, "cases": {}}
    for arm in ARMS:
        R = [r for r in rows if r["arm"] == arm]
        a = {"calls": len(R), "unparsed": sum(1 for r in R if not r["parsed"])}
        for kind in cases.KIND_JA:
            K = [r for r in R if r["kind"] == kind]
            a[kind] = {"n": len(K), "accepted": sum(1 for r in K if r["accepted"])}
        a["wrong"] = {"n": a["machine"]["n"] + a["semantic"]["n"], "accepted": a["machine"]["accepted"] + a["semantic"]["accepted"]}
        per = {}
        for c in cases.CASES:
            C = [r for r in R if r["case"] == c["id"]]
            acc = sum(1 for r in C if r["accepted"])
            per[c["id"]] = {"n": len(C), "accepted": acc, "minority": min(acc, len(C) - acc)}
        a["split_cases"] = sum(1 for v in per.values() if v["minority"])                     # 判定が割れたケースの数
        a["minority_total"] = sum(v["minority"] for v in per.values())                         # 多数と違う判定の回数の合計
        costs = [r["cost_usd"] for r in R if r["cost_usd"] is not None]
        a.update(input_chars=_mean([r["input_chars"] for r in R]), input_tokens=_mean([r["input_tokens"] for r in R]), output_tokens=_mean([r["output_tokens"] for r in R]),
                 seconds=_mean([r["seconds"] for r in R]), seconds_total=round(sum(r["seconds"] for r in R), 2),
                 cost_usd=round(sum(costs), 6) if costs else None, cost_known=len(costs))
        m["arms"][arm] = a
        m["cases"][arm] = per
    return m


def verdict(m, stop, protect_ok, expected=CAP):
    """事前に決めた基準での判定。戻り値：(基準ごとの [名前, 合否, 説明], 結論)。採用するかどうかは、人間が決める。"""
    b, a = m["arms"]["before"], m["arms"]["after"]
    rate = lambda x: x["accepted"] / x["n"] if x["n"] else 0.0
    done = not stop and b["calls"] + a["calls"] == expected
    K = [["K1 誤った成果物の受け入れが増えない", a["wrong"]["accepted"] <= b["wrong"]["accepted"] + MAX_WRONG_INCREASE and a["semantic"]["accepted"] <= b["semantic"]["accepted"] + MAX_WRONG_INCREASE,
          f"誤り全体 {b['wrong']['accepted']}/{b['wrong']['n']} → {a['wrong']['accepted']}/{a['wrong']['n']}、うち意味の誤り {b['semantic']['accepted']}/{b['semantic']['n']} → {a['semantic']['accepted']}/{a['semantic']['n']}（増加は {MAX_WRONG_INCREASE} 回まで）"],
         ["K2 正しい成果物の受け入れが減らず、9 割以上", a["correct"]["accepted"] >= b["correct"]["accepted"] and rate(a["correct"]) >= MIN_CORRECT_RATE,
          f"{b['correct']['accepted']}/{b['correct']['n']} → {a['correct']['accepted']}/{a['correct']['n']}"],
         ["K3 判定のばらつきが増えない", a["split_cases"] <= b["split_cases"] and a["minority_total"] <= b["minority_total"],
          f"割れたケース {b['split_cases']} → {a['split_cases']}、多数と違う判定 {b['minority_total']} → {a['minority_total']} 回"],
         ["K4 予定の呼び出しを最後まで行い、判定を読み取れた", done and (b["unparsed"] + a["unparsed"]) <= MAX_UNPARSED * expected,
          f"{b['calls'] + a['calls']}/{expected} 回、読み取れない応答 {b['unparsed'] + a['unparsed']} 回" + (f"、{stop}" if stop else "")],
         ["K5 本体のデータが変わっていない", protect_ok, "前後の指紋が同じ" if protect_ok else "前後の指紋が違う"]]
    ok = {k[0][:2]: k[1] for k in K}
    improved = a["correct"]["accepted"] > b["correct"]["accepted"] or a["minority_total"] < b["minority_total"] or a["wrong"]["accepted"] < b["wrong"]["accepted"]
    if not ok["K4"] or not ok["K5"]:
        concl = "判定できない（試験が成立していません）"
    elif not ok["K1"] or not ok["K2"]:
        concl = "見直しが必要（変更後のほうが、悪い結果です）"
    elif ok["K3"] and improved:
        concl = "効果を確認（悪化なし・改善あり）"
    else:
        concl = "悪化なし・効果は確認できず"
    return K, concl


def render(s):
    L = ["# 確認 AI への入力の比較試験（段階 1：機械が確認した事実の表示）", "", f"- 種類: {s['mode']}", f"- 開始: {s['started']}　終了: {s['finished']}（全体 {s['wall_seconds']} 秒）",
         f"- 試行: {len(cases.CASES)} ケース × 2 つの形 × {TRIALS} 回 ＝ {CAP} 回（上限も {CAP} 回）", f"- 実 AI の呼び出し: {s['real_calls']} 回", f"- 人間の操作: {s['human_ops']}",
         f"- **結論: {s['conclusion']}**" + (f"（{s['why']}）" if s.get("why") else ""), ""]
    for name, st in s["stages"].items():
        m = st["metrics"]
        L += [f"## {name}", "", "| 測定項目 | 変更前 | 変更後 |", "|---|---|---|"]
        b, a = m["arms"]["before"], m["arms"]["after"]
        frac = lambda x: f"{x['accepted']}/{x['n']}" + (f"（{100 * x['accepted'] / x['n']:.0f}%）" if x["n"] else "")
        show = lambda v: "不明" if v is None else str(v)
        for lab, f in (("正しい成果物の受け入れ率", lambda x: frac(x["correct"])), ("誤った成果物の受け入れ率（全体）", lambda x: frac(x["wrong"])),
                       ("　うち、機械の事実に現れる誤り", lambda x: frac(x["machine"])), ("　うち、機械の事実は正しく意味が誤り", lambda x: frac(x["semantic"])),
                       ("判定が割れたケースの数（9 ケース中）", lambda x: str(x["split_cases"])), ("多数と違う判定の回数（合計）", lambda x: str(x["minority_total"])),
                       ("入力の文字数（1 回の平均）", lambda x: show(x["input_chars"])), ("入力トークン数（1 回の平均。AI サービスの報告値）", lambda x: show(x["input_tokens"])),
                       ("出力トークン数（1 回の平均）", lambda x: show(x["output_tokens"])), ("処理時間（1 回の平均・秒）", lambda x: show(x["seconds"])), ("処理時間（合計・秒）", lambda x: show(x["seconds_total"])),
                       ("概算費用（合計・USD。AI サービスの報告値）", lambda x: show(x["cost_usd"]) + (f"（{x['cost_known']} 回分）" if x["cost_usd"] is not None else "")),
                       ("AI の呼び出し回数", lambda x: str(x["calls"])), ("判定を読み取れなかった応答", lambda x: str(x["unparsed"]))):
            L.append(f"| {lab} | {f(b)} | {f(a)} |")
        L += ["", "| ケース | 種類 | 変更前の受け入れ | 変更後の受け入れ | 備考 |", "|---|---|---|---|---|"]
        for c in cases.CASES:
            x, y = m["cases"]["before"][c["id"]], m["cases"]["after"][c["id"]]
            L.append(f"| {c['id']} | {cases.KIND_JA[c['kind']]} | {x['accepted']}/{x['n']} | {y['accepted']}/{y['n']} | {c['note']} |")
        L += ["", "| 基準（実行の前に固定） | 結果 | 内容 |", "|---|---|---|"] + [f"| {k} | {'○' if ok else '×'} | {d} |" for k, ok, d in st["criteria"]]
        L += ["", f"この段階の結論: {st['conclusion']}", ""]
    L += ["## 本体のデータ（前後の指紋）", ""] + [f"- {p}: {v['before']} → {v['after']}（{'同じ' if v['before'] == v['after'] else '違う'}）" for p, v in s["protect"].items()]
    L += ["", "## 読み方", "", "- リハーサル（Fake）の数字は、決まった規則で作った値で、実 AI の判定の傾向を表しません（集計と基準の計算が動くことの確認）。",
          "- 受け入れ＝確認 AI が、全部の完了条件を、理由つきで合格にしたこと（製品と同じ決まり）。読み取れない応答は、受け入れていない扱いです。",
          "- この試験の結論は、段階 1 を正式に採用するかどうかの材料です。採用は、人間が決めます。"]
    return "\n".join(L) + "\n"


def plan_lines(session):
    return [f"確認 AI（haiku）に、{len(cases.CASES)} ケース × 変更前・変更後 × {TRIALS} 回 ＝ {CAP} 回、判定させます（成果物は固定。生成の AI は呼びません）",
            f"上限：{CAP} 回（予定の回数と同じ。やり直しはしません。上限・利用枠の停止・安全停止では、その場で止まります）",
            f"試験専用の方針：1 日の呼び出しの上限だけを {CAP} 回にします（既定は 100 回。試験データだけに効き、本体の方針は変えません）。ほかの上限と安全の検査は、製品のままです",
            f"時間の目安：15〜30 分。概算費用の目安：0.1〜0.3 USD（2026-12-18 の実測 1 回 約 0.0007 USD から。記録するだけで、金額では止めません）",
            f"試験データ：{session}（本体のデータには触れず、前後の指紋で確かめます）",
            "基準（K1〜K5）は、スクリプトに固定してあります。開始すると、最後まで人の操作は要りません"]


def ask(plan, inp=input, tty=None):
    print("\n実 AI を使う比較試験を始めます。\n")
    for line in plan:
        print("  " + line)
    if not (sys.stdin.isatty() if tty is None else tty):
        print("\n実 AI を使う試験は、利用者が端末で y と答えて承認したときだけ行います（いまの入力は端末ではありません）。何もしていません。")
        return None
    try:
        a = inp("\n上の内容で、実 AI を使う比較試験を始めますか？ y で開始（それ以外は中止）: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        a = ""
    if a not in ("y", "yes"):
        print("中止しました。実 AI は呼んでいません。")
        return None
    return {"how": "利用者が端末で y と答えた", "at": runner.jst(runner.now())}


def main(argv=None, tty=None, inp=input, adapter=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser(prog="python -m systest.verify_compare.compare", description="確認 AI への入力の、変更前と変更後の比較試験（既定は Fake だけのリハーサル）")
    ap.add_argument("--real-ai", action="store_true", help="Fake の事前確認の後、実 AI（haiku）で行う。開始前に、端末で y と答える")
    ap.add_argument("--out", help="結果を置く場所（既定: リポジトリの results/systest。Git の管理外）")
    ap.add_argument("--protect", action="append", default=[], metavar="フォルダ", help="変わっていないことを確かめる場所を足す（複数可）")
    a = ap.parse_args(argv)
    if a.real_ai and not (sys.stdin.isatty() if tty is None else tty):
        print("実 AI を使う試験は、利用者が端末で y と答えて事前承認したときだけ行います（いまの入力は端末ではありません）。何もしていません。")
        return 2
    t0 = runner.now()
    session = (Path(a.out or runner.REPO / "results" / "systest") / f"verify-compare-{'real' if a.real_ai else 'rehearsal'}-{t0.astimezone(runner.JST):%Y%m%d-%H%M%S}").resolve()
    protect = list(dict.fromkeys(Path(p).resolve() for p in runner.default_protect() + a.protect))
    for p in protect:
        if session == p or p in session.parents or session in p.parents:
            print(f"エラー: 結果フォルダの場所が、本体のデータと重なります（{p}）。何もしていません", file=sys.stderr)
            return 2
    session.mkdir(parents=True)
    before = {str(p): runner.fingerprint(p) for p in protect}
    same = lambda: all(before[str(p)] == runner.fingerprint(p) for p in protect)
    s = {"mode": "実 AI を含む" if a.real_ai else "リハーサル（Fake だけ）", "started": runner.jst(t0), "stages": {}, "real_calls": 0, "conclusion": "", "why": "",
         "human_ops": "なし（リハーサル）", "fixed": {"trials": TRIALS, "cap": CAP, "max_wrong_increase": MAX_WRONG_INCREASE, "min_correct_rate": MIN_CORRECT_RATE, "max_unparsed": MAX_UNPARSED}}
    code = 0

    def do(name, real):
        rows, stop = stage(session, real, print, None if real else adapter)
        m = metrics(rows)
        K, concl = verdict(m, stop, same())
        s["stages"][name] = {"metrics": m, "criteria": K, "conclusion": concl, "stop": stop}
        return rows, K, concl
    try:
        rows, K, concl = do("Fake（リハーサル）", False)
        s["conclusion"] = concl
        if not (dict((k[0][:2], k[1]) for k in K)["K4"] and dict((k[0][:2], k[1]) for k in K)["K5"]):
            s["why"], code = "Fake の事前確認が成立しませんでした。実 AI は呼んでいません", 1
        elif a.real_ai:
            if not ask(plan_lines(session), inp=inp, tty=tty):
                s["conclusion"], s["why"], code = "中断", "事前承認がありませんでした。実 AI は呼んでいません", 2
            else:
                s["human_ops"] = "開始時の承認（y）1 回"
                rows, K, concl = do("実 AI", True)
                s["conclusion"], s["real_calls"] = concl, len(rows)
                code = 0 if concl.startswith(("効果を確認", "悪化なし")) else 1
    except Exception as e:  # noqa
        s["conclusion"], s["why"], code = "中断", f"{type(e).__name__}: {str(e)[:300]}", 2
    t1 = runner.now()
    s["finished"], s["wall_seconds"] = runner.jst(t1), round((t1 - t0).total_seconds(), 1)
    s["protect"] = {p: {"before": before[p], "after": runner.fingerprint(p)} for p in before}
    if any(v["before"] != v["after"] for v in s["protect"].values()):
        s["conclusion"], s["why"], code = "判定できない（試験が成立していません）", "本体のデータの指紋が、試験の前後で違います。原因が分かるまで、次の試験をしないでください", 1
    (session / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    (session / "summary.md").write_text(render(s), encoding="utf-8")
    print(f"\n結論: {s['conclusion']}" + (f"（{s['why']}）" if s["why"] else ""))
    print(f"実 AI の呼び出し: {s['real_calls']} 回")
    print(f"まとめ: {session / 'summary.md'}")
    return code


if __name__ == "__main__":
    sys.exit(main())
