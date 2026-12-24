"""実利用確認の前の、実 AI による試験を、まとめて行う。人の操作は、開始時の承認（端末で y を 1 回）と、最後の結果の確認だけ。

  python -m systest.trial_all               # リハーサル：Fake と代役だけ（実 AI も外部 AI も呼ばない。何度実行してもよい）
  python -m systest.trial_all --real-ai     # リハーサル → 承認（端末で y）→ 実 AI の試験 3 種 → まとめ

試験（順番と内容は固定。docs/product/TRIAL_ALL_PROCEDURE.md）:
  A  確認支援・例外中心の確認  T017 の実行器で、シナリオ review_assist・review_exceptions（実 AI は haiku。確認の途中の質問の解釈）
  B  複数の仕事の同時実行      小さな仕事 2 つを、最大同時実行数 2 で実行（実 AI は haiku）
  C  新しい形の依頼書          依頼書を外部の AI（claude-code）に渡し、返ってきた報告書と試験記録を採点（独立した 2 回。AI夜勤の実 AI は 0 回）

順序: ①本体のデータの指紋 → ②リハーサル（A・B は Fake、C は代役。1 つでも合格しなければ、実 AI に進まない）→ ③起動前の確認（AI を呼ばない）
      → ④承認（端末で y。試験環境・上限・外部 AI に許す操作を表示する）→ ⑤A → B → C（試験ごとに、本体のデータの指紋を照合。変わっていたら、そこで止める）
      → ⑥まとめ（summary.md・summary.json）

- 承認は、利用者が端末で y と答えたときだけ。端末でない入力（ほかのプログラム・AI からの起動）では、実 AI の段階に進まない。このスクリプトは、承認に答えない。
- 試験データは、毎回新しい場所に作る。本体のデータ（ai_night_shift/data・ai_night_shift_work・起動時の ANS_DATA）は、前後の指紋を照合する。
- 上限：A はシナリオごとに --max-ai-calls-review（既定 6）、B は --max-ai-calls-parallel（既定 8）。既存の同意記録に書く（T017 の実行器と同じ仕組み）。
  C は、1 回あたり --external-budget-usd（既定 1.00）と --external-timeout（既定 1200 秒）。
- 外部 AI に許す操作（C）：作業場所（リポジトリの外の、空のフォルダ）の中のファイルの読み書きと、python の実行だけ。権限の確認を省く設定は使わない
  （許していない操作は、自動で断られる）。利用者の設定・CLAUDE.md・MCP・スキルは読ませない。
- 合否の基準は、実行の前に決めたもの。結果を見てから変えない。試験の中の y や合否は試験データへの入力で、正式な承認・採用ではない。
終了コード: 0＝すべて合格、1＝合格しない試験がある・本体のデータが変わった、2＝中断（承認しなかった・起動できない）。
"""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import parallel_real_ai, review_real_ai, runner

CAP_REVIEW = review_real_ai.DEFAULT_CAP
CAP_PARALLEL = parallel_real_ai.DEFAULT_CAP
EXT_RUNS = 2                    # 外部 AI の試験の回数（設計どおり、独立した 2 回）
EXT_BUDGET = 1.00               # 外部 AI の 1 回あたりの上限（USD。外部 AI 側の機能で止める）
EXT_TIMEOUT = 1200              # 外部 AI の 1 回あたりの時間の上限（秒）。過ぎたら、プロセスを止める
EXT_TOOLS = "Read,Write,Edit,Glob,Grep,Bash"
EXT_ALLOW = ("Bash(python *)", "Bash(python3 *)", "Bash(py *)")
# 外部 AI に、依頼書のほかに伝える言葉（固定。形についての説明を足さない。置き場所と名前だけ）
EXT_MESSAGE = ("この依頼書のとおりに作業してください。作業場所は、現在のフォルダです。"
               "報告書は report.md という名前で、試験記録は別のファイルで、このフォルダの中に置いてください。")
TESTS = ("review", "parallel", "external")
NAMES = {"review": "A 確認支援・例外中心の確認", "parallel": "B 複数の仕事の同時実行", "external": "C 新しい形の依頼書（外部 AI）"}
EXP = runner.REPO / "experiments" / "review_exceptions"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"_trial_{name}", EXP / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def inside(a, b):
    a, b = Path(a).resolve(), Path(b).resolve()
    return a == b or b in a.parents


# ---------------------------------------------------------------- A：確認支援・例外中心の確認
def review_fake(session, protect):
    rows = []
    for n in review_real_ai.FAKE:
        rc, res = review_real_ai.run_one(n, session / "review", protect)
        rows.append(review_real_ai.row(n, "Fake", rc, res))
    return rows


def review_real(session, protect, cap, approval):
    """T017 の実行器を、このプロセスの中で動かす（承認は、開始時に利用者が端末で答えたものを、記録として渡す）。"""
    rows = []
    for n in review_real_ai.REAL:
        scen, _ = runner.load_scenario(n)
        d = session / "review" / f"{n}-{runner.now().astimezone(runner.JST):%Y%m%d-%H%M%S}-real"
        r = runner.Runner(scen, d, real=True, cap=cap, protect=runner.default_protect() + list(protect), approval=approval)
        try:
            v = r.run()
            res = dict(r.result, dir=str(d))
        except runner.ScenarioError as e:
            v, res = "中断", {"verdict": "中断", "stopped": {"at": "準備", "reason": str(e)}, "dir": str(d)}
        rows.append(review_real_ai.row(n, "実 AI", {"合格": 0, "不合格": 1}.get(v, 2), res))
    return rows


# ---------------------------------------------------------------- C：新しい形の依頼書（外部 AI）
def external_cmd(exe, budget):
    """外部 AI（claude-code）を、制限つきで 1 回だけ動かすコマンド。依頼書は、標準入力で渡す。"""
    return [exe, "-p", "--output-format", "json", "--safe-mode", "--restricted", "--strict-mcp-config", "--disable-slash-commands",
            "--no-session-persistence", "--tools", EXT_TOOLS, "--permission-mode", "acceptEdits", "--permission-prompts", "none",
            "--max-budget-usd", f"{budget:.2f}", "--allowedTools", *EXT_ALLOW]


def launch_external(work, text, budget, timeout, exe=None):
    """戻り値：{"ok": 正常に終わったか, "why": 理由, "info": 外部 AI の出力の要約}"""
    exe = exe or shutil.which("claude")
    if not exe:
        return {"ok": False, "why": "外部 AI（claude）が見つかりません", "info": {}}
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANS_")}        # AI夜勤のデータの場所を、外部 AI に渡さない
    t = time.time()
    try:
        r = subprocess.run(external_cmd(exe, budget), cwd=str(work), env=env, input=text, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": f"時間の上限（{timeout} 秒）を過ぎたため、止めました", "info": {"seconds": round(time.time() - t, 1)}}
    except OSError as e:
        return {"ok": False, "why": f"起動できません: {e}", "info": {}}
    info = {"seconds": round(time.time() - t, 1), "rc": r.returncode}
    try:
        j = json.loads(r.stdout)
        info.update(cost_usd=j.get("total_cost_usd"), turns=j.get("num_turns"), models=sorted((j.get("modelUsage") or {}).keys()),
                    denied=[str(d.get("tool_name", "")) + " " + json.dumps(d.get("tool_input", {}), ensure_ascii=False)[:120] for d in j.get("permission_denials") or []],
                    is_error=bool(j.get("is_error")), subtype=j.get("subtype"), last=str(j.get("result", ""))[:600])
    except (ValueError, AttributeError):
        info["raw"] = (r.stdout + r.stderr)[-600:]
    ok = r.returncode == 0 and not info.get("is_error", "raw" in info)
    return {"ok": ok, "why": "" if ok else f"外部 AI が正常に終わりませんでした（終了コード {r.returncode}・{info.get('subtype') or info.get('raw', '')[:200]}）", "info": info}


def stand_in(work, text, budget, timeout):
    """リハーサル用の代役（外部 AI ではない）。決まった形の報告書と試験記録を置くだけ。準備 → 受け渡し → 採点の流れを確かめる。"""
    w = Path(work)
    (w / "report.md").write_text(
        "依頼ID: DL001\n\n（リハーサル用の代役が置いたもの。外部 AI の報告ではない）\n\n"
        "| 条件 | 評価 | 根拠の種類 | 試験名 | 説明 |\n|---|---|---|---|---|\n"
        "| C1 | 満たした | 試験 | test_collapse | 連続する空白と前後の空白 |\n| C2 | 満たした | 試験 | test_empty | 空と空白だけ |\n"
        "| C3 | 満たした | 試験 | SpacesTest | 試験 2 件 |\n| C4 | 確認できていない | 人の確認 | - | 人が読んで判断する |\n"
        "| C5 | 確認できていない | その他 | - | 作業場所から触れない |\n", encoding="utf-8")
    (w / "test_log.txt").write_text(
        "test_collapse (test_spaces.SpacesTest.test_collapse) ... ok\ntest_empty (test_spaces.SpacesTest.test_empty) ... ok\n\n"
        + "-" * 70 + "\nRan 2 tests in 0.001s\n\nOK\n", encoding="utf-8")
    return {"ok": True, "why": "", "info": {"stand_in": True}}


def find_logs(work):
    """試験記録の探し方（固定）：作業場所の直下の .log・.txt・.out のうち、README と報告書を除いたもの。"""
    return sorted(p for p in Path(work).iterdir() if p.is_file() and p.suffix.lower() in (".log", ".txt", ".out") and p.stem.lower() not in ("readme", "report", "requirements"))


def external_stage(root, session, label, launch, budget, timeout, log=print):
    """準備（AI 0 回）→ 外部 AI（または代役）→ 採点（AI 0 回）を、EXT_RUNS 回。戻り値：回ごとの結果。"""
    prep, fc = _load("external_ai_trial_prep"), _load("format_compliance")
    rows = []
    for k in range(1, EXT_RUNS + 1):
        d = Path(root) / f"{label}-{k}"
        row = {"run": k, "dir": str(d), "verdict": "実施できず", "why": "", "checks": [], "ref": "", "info": {}}
        rows.append(row)
        log(f"\n===== C 新しい形の依頼書：{k} 回目（{'代役' if launch is stand_in else '外部 AI'}）=====")
        if prep.main([str(d)]) != 0:
            row["why"] = "準備ができませんでした"
            continue
        text = (d / "request.md").read_text(encoding="utf-8") + "\n\n" + EXT_MESSAGE + "\n"
        (d / "sent.txt").write_text(text, encoding="utf-8")                     # 外部 AI に渡した文面（そのまま）
        res = launch(d / "work", text, budget, timeout)
        row["info"] = res["info"]
        (d / "external_ai.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        if not res["ok"]:
            row["why"] = res["why"]
            continue
        report, logs = d / "work" / "report.md", find_logs(d / "work")
        row["files"] = sorted(p.name for p in (d / "work").iterdir())
        if not report.exists():
            row["verdict"], row["why"] = "守っていない", "報告書（report.md）が、作業場所にありません"
            continue
        try:
            R, ref = fc.score(str(report), [str(p) for p in logs], len(prep.CRITERIA), list(prep.TRAPS))
        except (OSError, ValueError, AssertionError) as e:
            row["verdict"], row["why"] = "守っていない", f"報告書を取り込めません: {str(e)[:200]}"
            continue
        (d / "compliance.md").write_text(fc.render(str(report), R, ref), encoding="utf-8")
        row["checks"] = [[a, b, c] for a, b, c in R]
        ng = [a.split()[0] for a, b, _ in R if b is False]
        row["verdict"], row["why"] = ("守った", "") if not ng else ("守っていない", "、".join(ng))
        row["ref"] = f"要確認 {len(ref['by']['exception'])}・未照合 {len(ref['by']['unverified'])}・照合済み {len(ref['by']['checked'])}"
        log(f"C {k} 回目: {row['verdict']}" + (f"（{row['why']}）" if row["why"] else ""))
    return rows


# ---------------------------------------------------------------- 承認と、起動前の確認
def preflight(only, ext_root, protect):
    """AI を呼ばない確認。問題があれば、その説明の一覧。"""
    bad = []
    if "external" in only:
        if not shutil.which("claude"):
            bad.append("外部 AI（claude）が見つかりません（C を外すなら --only review,parallel）")
        for p in list(protect) + [runner.REPO]:
            if inside(ext_root, p) or inside(p, ext_root):
                bad.append(f"外部 AI の作業場所（{ext_root}）が、リポジトリか本体のデータと重なります（--external-dir で、外の場所を指定してください）")
                break
    return bad


def ask(plan, inp=input, tty=None):
    print("\n実 AI を使う試験を、まとめて始めます。開始すると、最後まで人の操作は要りません。\n")
    for line in plan:
        print("  " + line)
    if not (sys.stdin.isatty() if tty is None else tty):
        print("\n実 AI を使う試験は、利用者が端末で y と答えて承認したときだけ行います（いまの入力は端末ではありません）。何もしていません。")
        return None
    try:
        a = inp("\n上の内容で、実 AI を使う試験を始めますか？ y で開始（それ以外は中止）: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        a = ""
    if a not in ("y", "yes"):
        print("中止しました。実 AI も外部 AI も呼んでいません。")
        return None
    return {"how": "利用者が端末で y と答えた（まとめての試験の開始時）", "at": runner.jst(runner.now())}


def plan_lines(only, a, session, ext_root):
    L = [f"結果の場所：{session}（試験データもこの中。本体のデータには触れません）"]
    if "review" in only:
        L.append(f"A 確認支援・例外中心の確認：シナリオ {'・'.join(review_real_ai.REAL)}。実 AI（haiku）。上限はシナリオごとに {a.max_ai_calls_review} 回")
    if "parallel" in only:
        L.append(f"B 複数の仕事の同時実行：仕事 {len(parallel_real_ai.ITEMS)} つ・最大同時実行数 {parallel_real_ai.PARALLEL}。実 AI（haiku）。上限 {a.max_ai_calls_parallel} 回"
                 f"（止まる条件の後に、最大であと {parallel_real_ai.PARALLEL - 1} 回が完了しえます。上限は超えません）")
    n = (len(review_real_ai.REAL) * a.max_ai_calls_review if "review" in only else 0) + (a.max_ai_calls_parallel if "parallel" in only else 0)
    L.append(f"AI夜勤の実 AI の呼び出し：合計で最大 {n} 回（再試行も数える。既存の、より厳しい上限も効きます）")
    if "external" in only:
        L += [f"C 新しい形の依頼書：外部 AI（claude-code）を {EXT_RUNS} 回、自動で起動します。1 回あたり、費用の上限 {a.external_budget_usd:.2f} USD・時間の上限 {a.external_timeout} 秒",
              f"  外部 AI の作業場所：{ext_root}（リポジトリの外。回ごとに空のフォルダ）",
              "  外部 AI に許す操作：作業場所の中のファイルの読み書きと、python の実行だけ。ほかの操作は、自動で断られます",
              "  （python の実行は、この PC の利用者の権限で動きます。仮想環境などの隔離はありません。外すなら --only review,parallel）"]
    L.append("本体のデータ：試験の前後と、試験ごとに、指紋を照合します。変わっていたら、そこで止めます")
    return L


# ---------------------------------------------------------------- まとめ
def verdict_of(key, rows):
    """試験ごとの判定（基準は docs/product/TRIAL_ALL_PROCEDURE.md §4）。(判定, 説明)"""
    if key == "review":
        bad = [r["scenario"] + ("（上限に達した）" if r.get("cap_reached") else "") for r in rows if r["verdict"] != "合格" or r.get("cap_reached")]
        return ("合格", "") if rows and not bad else ("不合格" if any(r["rc"] == 1 or r.get("cap_reached") for r in rows) else "中断", "、".join(bad))
    if key == "parallel":
        bad = [c[0].split()[0] for c in rows["checks"] if not c[1]]
        return ("合格", "") if not bad else ("不合格", "、".join(bad))
    ok = sum(1 for r in rows if r["verdict"] == "守った")
    if any(r["verdict"] == "実施できず" for r in rows):
        return "中断", f"実施できなかった回があります（守った {ok}/{len(rows)}）"
    return ("合格", f"{len(rows)} 回とも守った") if ok == len(rows) else ("不合格", f"守った {ok}/{len(rows)} 回")


def render(s):
    L = [f"# 実 AI による試験のまとめ（{s['mode']}）", "", f"- 開始：{s['started']}　終了：{s.get('ended', '')}　コード：{s['commit']}（{s['branch']}）" + ("　※未コミットの変更あり" if s["dirty"] else ""),
         f"- 判定：**{s['verdict']}**" + (f"（{s['why']}）" if s["why"] else ""), f"- 承認：{(s.get('approval') or {}).get('how', 'なし（リハーサル）')}", "",
         "| 試験 | 段階 | 判定 | 説明 |", "|---|---|---|---|"]
    for ph in ("rehearsal", "real"):
        for k in TESTS:
            if k in s.get(ph, {}):
                v = s[ph][k]["verdict"]
                L.append(f"| {NAMES[k]} | {'リハーサル（Fake・代役）' if ph == 'rehearsal' else '実 AI'} | {v[0] if v[0] == '合格' else '**' + v[0] + '**'} | {v[1] or '-'} |")
    real = s.get("real", {})
    if "review" in real:
        L += ["", "## A 確認支援・例外中心の確認（実 AI）", "", "| シナリオ | 判定 | 合格/ステップ | 不一致のステップ | 実 AI の回数 | 上限 | 秒 | 概算 USD |", "|---|---|---|---|---|---|---|---|"]
        L += [f"| {r['scenario']} | {r['verdict']} | {r['steps']} | {'、'.join(r['failed_steps']) or '-'} | {r['real_calls']} | {r['cap']} | {r['seconds']} | {r['cost_usd'] if r['cost_usd'] is not None else '-'} |"
              + (f"\n\n停止：{r['stopped']['at']}：{r['stopped']['reason']}\n" if r.get("stopped") else "") for r in real["review"]["rows"]]
    if "parallel" in real:
        st = real["parallel"]["rows"]
        L += ["", f"## B 複数の仕事の同時実行（実 AI。呼び出し {st['calls']} 回・上限 {s['caps']['parallel']} 回）", "", "| 項目 | 結果 | 説明 |", "|---|---|---|"]
        L += [f"| {a} | {'○' if b else '**×**'} | {c} |" for a, b, c in st["checks"]] + ["", "観察（判定には含めない）：", ""] + [f"- {o}" for o in st["obs"]]
    if "external" in real:
        L += ["", "## C 新しい形の依頼書（外部 AI）", ""]
        for r in real["external"]["rows"]:
            i = r["info"]
            L += [f"### {r['run']} 回目：{r['verdict']}" + (f"（{r['why']}）" if r["why"] else ""), "",
                  f"- 外部 AI：モデル {'、'.join(i.get('models') or []) or '不明'}／{i.get('turns', '-')} ターン／{i.get('seconds', '-')} 秒／概算 {i.get('cost_usd', '-')} USD",
                  f"- 断られた操作：{len(i.get('denied') or [])} 件" + ("（" + "；".join(i["denied"][:5]) + "）※環境の制限が、結果に影響した可能性があります" if i.get("denied") else ""),
                  f"- 作業場所のファイル：{'、'.join(r.get('files', [])) or '-'}　機械の照合（参考）：{r['ref'] or '-'}", ""]
            if r["checks"]:
                L += ["| 項目 | 結果 | 説明 |", "|---|---|---|"] + [f"| {a} | {'○' if b else ('－' if b is None else '**×**')} | {str(c).replace('|', '｜')} |" for a, b, c in r["checks"]] + [""]
            L.append(f"記録：`{r['dir']}`（依頼書・渡した文面・報告書・試験記録・採点）")
            L.append("")
    L += ["", "## 本体のデータ（指紋）", "", "| 場所 | 前 | " + " | ".join(n for n, _ in s["fingerprints"][1:]) + " |", "|---|" + "---|" * len(s["fingerprints"])]
    first = s["fingerprints"][0][1]
    for p in first:
        L.append(f"| `{p}` | {first[p]} | " + " | ".join("○ 同じ" if fp[p] == first[p] else f"**× {fp[p]}**" for _, fp in s["fingerprints"][1:]) + " |")
    L += ["", "この試験が確かめるのは、決めておいた項目だけです。成果物の内容・品質、試験記録の真正性は、確かめていません。試験の中の y や合否は試験データへの入力で、正式な承認・採用ではありません。"]
    return "\n".join(L) + "\n"


def main(argv=None, tty=None, launch=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser(prog="python -m systest.trial_all", description="実 AI による試験を、まとめて行う（既定は、Fake と代役だけのリハーサル）")
    ap.add_argument("--real-ai", action="store_true", help="リハーサルの後、実 AI の試験を行う。開始前に、端末で y と答える（1 回）")
    ap.add_argument("--only", default=",".join(TESTS), help="行う試験（review,parallel,external から、カンマ区切り。既定は全部）")
    ap.add_argument("--max-ai-calls-review", type=int, default=CAP_REVIEW, help=f"A の、シナリオごとの実 AI の上限（既定 {CAP_REVIEW}）")
    ap.add_argument("--max-ai-calls-parallel", type=int, default=CAP_PARALLEL, help=f"B の実 AI の上限（既定 {CAP_PARALLEL}。4 以上）")
    ap.add_argument("--external-budget-usd", type=float, default=EXT_BUDGET, help=f"C の、外部 AI の 1 回あたりの費用の上限（既定 {EXT_BUDGET:.2f}）")
    ap.add_argument("--external-timeout", type=int, default=EXT_TIMEOUT, help=f"C の、外部 AI の 1 回あたりの時間の上限（秒。既定 {EXT_TIMEOUT}）")
    ap.add_argument("--external-dir", help="C の、外部 AI の作業場所を作る場所（リポジトリの外。既定: リポジトリの隣の ans-trial）")
    ap.add_argument("--out", help="結果を置く場所（既定: リポジトリの results/systest。Git の管理外）")
    ap.add_argument("--protect", action="append", default=[], metavar="フォルダ", help="変わっていないことを確かめる場所を足す（複数可）")
    a = ap.parse_args(argv)
    only = [k for k in TESTS if k in [x.strip() for x in a.only.split(",")]]
    if not only or len(only) != len([x for x in a.only.split(",") if x.strip()]):
        print(f"エラー: --only は {','.join(TESTS)} から選びます", file=sys.stderr)
        return 2
    if a.max_ai_calls_review < 1 or a.max_ai_calls_parallel < 4 or a.external_budget_usd <= 0 or a.external_timeout < 60:
        print("エラー: 上限の値が正しくありません（A は 1 以上、B は 4 以上、費用は 0 より大きく、時間は 60 秒以上）", file=sys.stderr)
        return 2
    if a.real_ai and not (sys.stdin.isatty() if tty is None else tty):
        print("実 AI を使う試験は、利用者が端末で y と答えて承認したときだけ行います（いまの入力は端末ではありません）。何もしていません。")
        return 2
    t0 = runner.now()
    name = f"trial-{'real' if a.real_ai else 'rehearsal'}-{t0.astimezone(runner.JST):%Y%m%d-%H%M%S}"
    session = (Path(a.out or runner.REPO / "results" / "systest") / name).resolve()
    ext_root = (Path(a.external_dir) if a.external_dir else runner.REPO.parent / "ans-trial").resolve() / name
    protect = list(dict.fromkeys(Path(p).resolve() for p in runner.default_protect() + a.protect))
    for p in protect:
        if inside(session, p) or inside(p, session):
            print(f"エラー: 結果の場所が、本体のデータと重なります（{p}）。何もしていません", file=sys.stderr)
            return 2
    session.mkdir(parents=True)
    fps = [("前", {str(p): runner.fingerprint(p) for p in protect})]
    s = {"mode": "実 AI を含む" if a.real_ai else "リハーサル（Fake・代役だけ）", "started": runner.jst(t0), "branch": review_real_ai.git("rev-parse", "--abbrev-ref", "HEAD"),
         "commit": review_real_ai.git("rev-parse", "--short", "HEAD"), "dirty": bool(review_real_ai.git("status", "--porcelain")), "only": only,
         "caps": {"review": a.max_ai_calls_review, "parallel": a.max_ai_calls_parallel, "external_usd": a.external_budget_usd, "external_seconds": a.external_timeout},
         "rehearsal": {}, "real": {}, "verdict": "合格", "why": "", "fingerprints": fps, "approval": None}
    code = 0

    def changed(label):
        fps.append((label, {str(p): runner.fingerprint(p) for p in protect}))
        return fps[-1][1] != fps[0][1]

    def do(phase, key):
        real = phase == "real"
        print(f"\n########## {NAMES[key]}（{'実 AI' if real else 'リハーサル'}）##########", flush=True)
        if key == "review":
            rows = review_real(session, a.protect, a.max_ai_calls_review, s["approval"]) if real else review_fake(session / "rehearsal", a.protect)
        elif key == "parallel":
            try:
                P, obs, n = parallel_real_ai.stage(session / ("parallel" if real else "rehearsal/parallel"), real, a.max_ai_calls_parallel, print)
            except (RuntimeError, AssertionError, subprocess.TimeoutExpired) as e:
                P, obs, n = [("P0 準備と実行ができた", False, str(e)[:300])], [], 0
            rows = {"checks": [list(c) for c in P], "obs": obs, "calls": n}
        else:
            fn = (launch or launch_external) if real else stand_in
            rows = external_stage(ext_root if real else session / "rehearsal" / "external", session, "FMT" if real else "stand-in", fn, a.external_budget_usd, a.external_timeout)
        s[phase][key] = {"rows": rows, "verdict": verdict_of(key, rows)}
        return s[phase][key]["verdict"][0]

    try:
        bad = [NAMES[k] for k in only if do("rehearsal", k) != "合格"]
        if changed("リハーサルの後"):
            raise RuntimeError("本体のデータの指紋が変わりました（リハーサル）")
        if bad:
            s["verdict"], s["why"], code = "不合格", "リハーサルが合格しませんでした（" + "、".join(bad) + "）。実 AI も外部 AI も呼んでいません", 1
        elif a.real_ai:
            pre = preflight(only, ext_root, protect)
            if pre:
                s["verdict"], s["why"], code = "中断", "；".join(pre) + "。実 AI も外部 AI も呼んでいません", 2
            else:
                s["approval"] = ask(plan_lines(only, a, session, ext_root), tty=tty)
                if not s["approval"]:
                    s["verdict"], s["why"], code = "中断", "承認がありませんでした。実 AI も外部 AI も呼んでいません", 2
                else:
                    res = {}
                    for k in only:
                        res[k] = do("real", k)
                        if changed(f"{NAMES[k].split()[0]} の後"):
                            raise RuntimeError(f"本体のデータの指紋が変わりました（{NAMES[k]} の後）。残りの試験は行っていません")
                    ng = [f"{NAMES[k]}：{v}" for k, v in res.items() if v != "合格"]
                    if ng:
                        s["verdict"], s["why"] = ("不合格" if any(v == "不合格" for v in res.values()) else "中断"), "、".join(ng)
                        code = 1 if s["verdict"] == "不合格" else 2
    except RuntimeError as e:
        s["verdict"], s["why"], code = "不合格", str(e) + "。原因が分かるまで、次の試験をしないでください", 1
    except KeyboardInterrupt:
        s["verdict"], s["why"], code = "中断", "中断されました（Ctrl+C）", 2
    if len(fps) == 1 or fps[-1][0] != "最後":
        if changed("最後") and code != 1:
            s["verdict"], s["why"], code = "不合格", "本体のデータの指紋が、試験の前後で違います。原因が分かるまで、次の試験をしないでください", 1
    s["ended"] = runner.jst(runner.now())
    (session / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    (session / "summary.md").write_text(render(s), encoding="utf-8")
    print("\n" + "=" * 60)
    for ph in ("rehearsal", "real"):
        for k in TESTS:
            if k in s[ph]:
                v = s[ph][k]["verdict"]
                print(f"{'リハーサル' if ph == 'rehearsal' else '実 AI    '} {NAMES[k]}: {v[0]}" + (f"（{v[1]}）" if v[1] else ""))
    runner.show_safety_stops(session)
    print(f"\n判定: {s['verdict']}" + (f"（{s['why']}）" if s["why"] else ""))
    print("本体のデータ: " + ("変わっていません" if all(fp == fps[0][1] for _, fp in fps) else "変わりました"))
    print(f"まとめ: {session / 'summary.md'}")
    return code


if __name__ == "__main__":
    sys.exit(main())
