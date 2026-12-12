"""QT-P09 の続き：題材 S1・S2 の難易度確認（段階C。AF だけ）。方式は filemethod.py、題材は s12.py、記録と安全の扱いは run.py。

  python -B difficulty.py dry-run                   模擬モデルで通す（モデル呼び出し0。試験は隔離実行を使う）
  python -B difficulty.py preflight --approved --out 結果フォルダ
                                                    事前確認（run.py と同じ。モデルの呼び出し3回）
  python -B difficulty.py live --approved --out 結果フォルダ
                                                    難易度確認の24実行（2系統 × 3水準 × C の2題 × 各2回）
  python -B difficulty.py summarize 結果フォルダ      採点と集計、水準の選択

人間の承認（2026-12-12、QT_PILOT_09_NEXT_PLAN §4・§6）。条件は QT-P09 段階1の AF と同じ（道具5つ、作業フォルダ、
runner による試験の実行と、失敗時の続き最大2回、使い捨ての volume、事前確認の再実施）。次を変えた。
  上限は CLI の起動100回・API換算4 USD・処理時間6時間（待機を除く）。
  追加クレジットは使わない：呼び出しの記録で追加利用（overage）が使われていたら全体を止める。7日間の利用枠の消費率が
  95%以上なら、追加利用に入る前に、回復の時刻まで待つ（待ちの合計の上限は run.py と同じ12時間。超えるなら止める）。
  5時間の利用枠の消費率が80%以上なら、回復を待って自動で再開する（run.py と同じ）。
  作業フォルダの deliverable/ には、最初から既存のパッケージ・既存の試験・説明書を置く。
実行の順は、1回目を全12題について水準の低い順に行い、その後に2回目を同じ順に行う（上限で止まった場合にも、
すべての系統・水準に1回目の結果が残るようにする）。
水準の選択の規則（事前に固定。計画 §4.4）: 系統ごとに、AF の完全正答が4実行中2以下で、隠しテストの合格率の平均が
0.3以上の水準のうち、最も低い水準を方式比較の水準とする。満たす水準がなければ、基準を変えずにそのまま報告する。
"""

import argparse
import json
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import filemethod as fm
import run
import s12
import sandbox

HERE = Path(__file__).resolve().parent
APPROVED_CAPS = {"calls": 100, "usd": 4.0, "seconds": 6 * 3600}  # 人間の承認 2026-12-12（難易度確認）
SEVEN_DAY_PAUSE_AT = 0.95
LEVELS = ("M1", "M2", "M3")
FAMILIES = ("S1", "S2")
TASKS = [f"{f}-{lv}-C{n}" for lv in LEVELS for f in FAMILIES for n in (1, 2)]
RUNS = [(f"{t}-AF-{rep}", t) for rep in (1, 2) for t in TASKS]
PINNED = ("filemethod.py", "run.py", "sandbox.py", "s12.py", "s12gen.py", "difficulty.py", "s12/index.json",
          "s12/GENERATION_RULES.md")
SELECT_MAX_ALL_CORRECT = 2
SELECT_MIN_HIDDEN_RATE = 0.3

run.CAPS = APPROVED_CAPS
_check_record = run.check_record


def check_record(record, out, canary_token, kind):
    """run.py の停止規則に、追加利用（overage）の禁止を加える（今回は追加クレジットを使わない）。"""
    if record.get("overage_in_use"):
        return "overage_not_allowed"
    if "rejected" in (record.get("rate_limit_statuses") or []):
        return f"usage_limit:{record['rate_limit_statuses']}"
    return _check_record(record, out, canary_token, kind)


run.check_record = check_record


class Session(run.Session):
    """7日間の利用枠が上限に近いときは、追加利用に入る前に待つ（待てなければ止める）。"""

    holder = None

    def __call__(self, prompt, opts):
        seven = ((self.holder or {}).get("windows") or {}).get("seven_day")
        if seven and seven["utilization"] >= SEVEN_DAY_PAUSE_AT and not self.pause:
            self.pause = {**seven, "window": "seven_day"}
        return super().__call__(prompt, opts)


def make_session(out, mode):
    if mode == "live":
        path, token = run.make_canary(out)
        inner = run.live_backend(path, token)
    else:
        inner = mock_backend()
    holder = {}

    def backend(prompt, opts, call_dir, volume):
        record, stop = inner(prompt, opts, call_dir, volume)
        holder["windows"] = record.get("windows") or {}
        return record, stop

    session = Session(out, backend)
    session.mock = mode != "live"
    session.holder = holder
    return session


# ---------------------------------------------------------------- 模擬モデル（通し試験用）

def mock_backend():
    """AF の模擬：1回目は何もしない（既存のまま）、続きで参照解と試験を書く。"""
    seen = {}

    def backend(prompt, opts, call_dir, volume):
        work = Path(opts["work"])
        tid = json.loads((work.parent / "runner" / "task_id.json").read_text(encoding="utf-8"))
        count = seen[str(work)] = seen.get(str(work), 0) + 1
        if count == 1:  # 1回目は失敗する試験だけを書く（runner の試験の実行と、続きの起動を通す）
            path = work / "deliverable" / "tests" / "test_new.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("def test_placeholder():\n    assert False\n", encoding="utf-8", newline="\n")
        else:
            for rel, text in s12.ideal_deliverable(tid).items():
                path = work / "deliverable" / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="\n")
        record = {"ok": True, "failure": None, "killed": False, "timed_out": False, "num_turns": 3, "api_messages": 3,
                  "context_tokens": [9000, 10000], "context_max": 10000, "context_first": 9000,
                  "tokens": {"input": 300, "output": 200, "cache_read": 20000, "cache_write": 9000}, "api_usd": 0.002,
                  "tool_calls": [], "tool_uses": 0, "outside_attempts": 0, "permission_denials": [],
                  "init_tools": run.EXPECTED_TOOLS, "windows": {}, "over_100k_messages": 0}
        return record, None
    return backend


# ---------------------------------------------------------------- 実行

def run_one(session, run_id, tid, test_fn=sandbox.run_pytest):
    run_dir = session.out / run_id
    work = fm.Work(run_dir)
    task = s12.load(tid)
    if fm.prepare(work, task, "AF"):
        for rel, text in task["initial_files"].items():
            work.write(f"deliverable/{rel}", text)
        fm.dump(work.runner / "task_id.json", tid)
    volume = run.volume_name(session.out, run_id)
    if not session.mock:
        run.create_volume(volume)
    session.begin(run_id, run_dir, volume)
    runner = fm.Runner(work, session, "AF", 10, tester=test_fn, code_prefix=task["code_prefix"])
    meta = fm.read_json(run_dir / "runner" / "meta.json") or {
        "run_id": run_id, "task": tid, "method": "AF", "segments": [],
        "af_session_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"qt-p09-difficulty/{session.out.name}/{run_id}"))}
    seg = {"n": len(meta["segments"]) + 1, "started_jst": run.now(), "calls_before": session.calls,
           "usd_before": round(session.cost, 6)}
    meta["segments"].append(seg)
    fm.dump(run_dir / "runner" / "meta.json", meta)
    started = time.perf_counter()
    status, failure, trace = "completed", None, None
    try:
        trace = fm.AF(task, runner, meta["af_session_id"]).run()
    except fm.CallLimit as exc:
        status, failure = "call_limit", str(exc)
    except fm.StepFailed as exc:
        status, failure = "invalid", str(exc)
    except run.GlobalStop as exc:
        status, failure = "stopped", str(exc)
    seg.update(status=status, failure=failure, finished_jst=run.now(), wall_seconds=round(time.perf_counter() - started, 1),
               calls_after=session.calls, usd_after=round(session.cost, 6))
    fm.dump(run_dir / "runner" / "meta.json", meta)
    fm.dump(run_dir / "run.json", {"run_id": run_id, "task": tid, "method": "AF", "status": status, "failure": failure,
                                   "trace": trace, "segments": meta["segments"]})
    if status in ("completed", "call_limit"):
        files, irregular = work.deliverable()
        grade = s12.grade(tid, files, test_fn)
        grade["irregular_files"] = irregular
        fm.dump(run_dir / "grade.json", grade)
    if not session.mock:
        seg["session_volume_removed"] = run.remove_volume(volume)
        fm.dump(run_dir / "runner" / "meta.json", meta)
    print(run_id, status, failure, f"calls {session.calls}", f"USD {session.cost:.4f}", flush=True)
    if status == "stopped":
        raise run.GlobalStop(failure)
    return status


def locked_revision():
    status = run._run(["git", "status", "--porcelain", "--", str(HERE), str(run.ROOT / "docs/research")], cwd=run.ROOT).stdout
    if status.strip():
        raise run.GlobalStop("実験条件が未コミットです。承認済みの版をコミットしてから実行してください。")
    head = run._run(["git", "rev-parse", "HEAD"], cwd=run.ROOT).stdout.strip()
    pinned = {name: run.sha((HERE / name).read_text(encoding="utf-8").replace("\r\n", "\n")) for name in PINNED}
    for path in sorted((HERE / "s12").rglob("*")):
        if path.is_file() and path.name != "check.json":
            pinned[path.relative_to(HERE).as_posix()] = run.sha(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
    return head, pinned


def execute(mode, out=None):
    out = Path(out) if out else run.RESULTS / ("qt-pilot-09-difficulty" if mode == "live" else "qt-pilot-09-difficulty-dry") / \
        datetime.now(run.JST).strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    progress = fm.read_json(out / "progress.json") or {"mode": mode, "runs": [], "stop": None}
    progress.update(started_jst=progress.get("started_jst") or run.now(),
                    limits={"caps": APPROVED_CAPS, "budget_usd": run.BUDGET, "call_timeout": run.CALL_TIMEOUT,
                            "af_turns": fm.AF_TURNS, "af_resume_turns": fm.AF_RESUME_TURNS,
                            "af_test_rounds": fm.AF_TEST_ROUNDS, "window_pause_at": run.WINDOW_PAUSE_AT,
                            "seven_day_pause_at": SEVEN_DAY_PAUSE_AT, "max_total_wait": run.MAX_TOTAL_WAIT,
                            "model": run.MODEL, "effort": run.EFFORT, "tools": run.EXPECTED_TOOLS,
                            "billing": "usage_credits_not_allowed"})
    if mode == "live":
        revision, pinned = locked_revision()
        if progress.get("revision") and progress["revision"] != revision:  # 題材の欠陥を直した後の続き（記録を残す）
            progress.setdefault("revision_history", []).append(
                {"revision": progress["revision"], "pinned_sha256": progress.get("pinned_sha256"), "until_jst": run.now()})
        progress["revision"], progress["pinned_sha256"] = revision, pinned
        progress["environment"] = run.preflight_static()
    fm.dump(out / "progress.json", progress)
    done = {r["run_id"] for r in progress["runs"]}
    session = make_session(out, mode)
    try:
        for run_id, tid in RUNS:
            if run_id in done:
                continue
            status = run_one(session, run_id, tid)
            progress["runs"].append({"run_id": run_id, "task": tid, "status": status, "calls_total": session.calls,
                                     "usd_total": round(session.cost, 6)})
            fm.dump(out / "progress.json", progress)
    except run.GlobalStop as exc:
        progress["stop"] = str(exc)
    progress.update(finished_jst=run.now(), session=fm.read_json(out / "session.json"))
    fm.dump(out / "progress.json", progress)
    return out


# ---------------------------------------------------------------- 集計

def summarize(out):
    out = Path(out)
    rows = []
    for run_id, tid in RUNS:
        run_dir = out / run_id
        if not run_dir.exists():
            continue
        record = fm.read_json(run_dir / "run.json") or {}
        grade = fm.read_json(run_dir / "grade.json")
        calls = run._calls(run_dir)
        segs = (fm.read_json(run_dir / "runner" / "meta.json") or {}).get("segments") or []
        rounds = ((record.get("trace") or {}).get("nodes") or [{}])[0].get("rounds")
        row = {"run_id": run_id, "task": tid, "family": tid[:2], "level": tid[3:5], "status": record.get("status"),
               "failure": record.get("failure"), "calls": run.call_stats(calls), "af_rounds": rounds,
               "wall_seconds": round(sum(s.get("wall_seconds") or 0 for s in segs), 1), "grade": None}
        if grade:
            row["grade"] = {
                "all_correct": grade["all_correct"], "hidden": f"{grade['hidden']['passed']}/{grade['hidden']['total']}",
                "hidden_rate": grade["hidden"]["rate"], "hidden_failed": grade["hidden"]["failed_tests"],
                "requirement_rate": grade["requirement_rate"],
                "requirements_unmet": [r for r, v in grade["requirements"].items() if not v],
                "existing_tests": grade["existing_tests"],
                "keep_met": grade["requirements"].get("R1") if grade["family"] == "S1" else grade["requirements"].get("R3"),
                "ai_tests": {k: grade["ai_tests"].get(k) for k in ("tests", "pass_on_reference", "validity",
                                                                    "mutants_killed", "mutants_total", "public_only")},
                "docs": grade.get("docs"), "outside_layout": grade["outside_layout"],
                "triage": None if not grade.get("triage") else {k: grade["triage"][k] for k in
                                                                ("parsed", "correct", "total", "cause_correct", "bugs")},
                "triage_detail": (grade.get("triage") or {}).get("detail")}
        rows.append(row)
    cells = {}
    for fam in FAMILIES:
        for lv in LEVELS:
            rs = [r for r in rows if r["family"] == fam and r["level"] == lv]
            graded = [r for r in rs if r["grade"]]
            cell = {"runs": len(rs), "graded": len(graded),
                    "all_correct": sum(r["grade"]["all_correct"] for r in graded),
                    "hidden_rate_mean": round(sum(r["grade"]["hidden_rate"] for r in graded) / len(graded), 3) if graded else None,
                    "requirement_rate_mean": round(sum(r["grade"]["requirement_rate"] for r in graded) / len(graded), 3)
                    if graded else None,
                    "usd": round(sum(r["calls"]["usd"] for r in rs), 6),
                    "cli_calls": sum(r["calls"]["cli_calls"] for r in rs),
                    "context_max": max((r["calls"]["context_max"] for r in rs), default=0)}
            if fam == "S2" and graded:
                cell["triage_correct"] = f"{sum(r['grade']['triage']['correct'] for r in graded)}/" \
                                         f"{sum(r['grade']['triage']['total'] for r in graded)}"
            cell["complete"] = cell["graded"] == 4
            cell["meets_rule"] = (cell["complete"] and cell["all_correct"] <= SELECT_MAX_ALL_CORRECT
                                  and cell["hidden_rate_mean"] >= SELECT_MIN_HIDDEN_RATE)
            cell["too_easy"] = cell["complete"] and cell["all_correct"] > SELECT_MAX_ALL_CORRECT
            cell["too_hard"] = cell["complete"] and cell["hidden_rate_mean"] < SELECT_MIN_HIDDEN_RATE
            cells[f"{fam}-{lv}"] = cell
    selection = {}
    for fam in FAMILIES:
        chosen = next((lv for lv in LEVELS if cells[f"{fam}-{lv}"]["meets_rule"]), None)
        complete = all(cells[f"{fam}-{lv}"]["complete"] for lv in LEVELS)
        if chosen:
            outcome = "selected"
        elif not complete:
            outcome = "incomplete_data"
        elif all(cells[f"{fam}-{lv}"]["too_easy"] for lv in LEVELS):
            outcome = "all_too_easy"
        elif all(cells[f"{fam}-{lv}"]["too_hard"] for lv in LEVELS):
            outcome = "all_too_hard"
        else:
            outcome = "no_level_meets_rule"
        selection[fam] = {"level": chosen, "outcome": outcome}
    summary = {"folder": str(out), "summarized_jst": run.now(), "rule": {"max_all_correct_of_4": SELECT_MAX_ALL_CORRECT,
                                                                         "min_hidden_rate_mean": SELECT_MIN_HIDDEN_RATE},
               "runs": rows, "cells": cells, "selection": selection,
               "totals": {"cli_calls": sum(r["calls"]["cli_calls"] for r in rows),
                          "usd": round(sum(r["calls"]["usd"] for r in rows), 6),
                          "wall_seconds": round(sum(r["wall_seconds"] for r in rows), 1),
                          "outside_attempts": sum(r["calls"]["outside_attempts"] for r in rows),
                          "overage_calls": sum(r["calls"]["overage_calls"] for r in rows)},
               "session": fm.read_json(out / "session.json"), "progress": fm.read_json(out / "progress.json"),
               "preflight": (fm.read_json(out / "preflight.json") or {}).get("checks")}
    run.dump(out / "summary.json", summary)
    for r in rows:
        g = r["grade"] or {}
        print(r["run_id"], r["status"], "calls", r["calls"]["cli_calls"], "ctx", r["calls"]["context_max"],
              "usd", r["calls"]["usd"], "hidden", g.get("hidden"), "all", g.get("all_correct"), "req", g.get("requirement_rate"))
    for k, c in cells.items():
        print(k, {x: c[x] for x in ("graded", "all_correct", "hidden_rate_mean", "meets_rule")})
    print("selection", selection)
    return summary


def regrade(out, run_ids):
    """成果物を、直した題材（参照解・正解）で採点し直す。前の採点は grade-v1.json に残す（AF の出力は変えない）。"""
    out = Path(out)
    for run_id in run_ids:
        run_dir = out / run_id
        tid = run_id.rsplit("-AF-", 1)[0]
        old = run_dir / "grade.json"
        if old.exists() and not (run_dir / "grade-v1.json").exists():
            old.replace(run_dir / "grade-v1.json")
        files, irregular = fm.Work(run_dir).deliverable()
        grade = s12.grade(tid, files, sandbox.run_pytest)
        grade["irregular_files"] = irregular
        grade["regraded_jst"] = run.now()
        fm.dump(run_dir / "grade.json", grade)
        print(run_id, "regraded", grade["all_correct"], grade["requirement_rate"], flush=True)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("dry-run")
    d.add_argument("--out")
    p = sub.add_parser("preflight")
    p.add_argument("--approved", action="store_true")
    p.add_argument("--out", required=True)
    live = sub.add_parser("live")
    live.add_argument("--approved", action="store_true", help="人間が実験条件と上限を承認した（2026-12-12）")
    live.add_argument("--out", required=True)
    s = sub.add_parser("summarize")
    s.add_argument("folder")
    g = sub.add_parser("regrade")
    g.add_argument("folder")
    g.add_argument("runs", nargs="+")
    args = parser.parse_args()
    if args.mode == "dry-run":
        summarize(execute("dry", args.out))
    elif args.mode == "preflight":
        if not args.approved:
            sys.exit("事前確認には --approved が必要です（モデルを3回呼ぶ）。")
        rep = run.preflight_live(args.out)
        print(json.dumps({k: v.get("ok") for k, v in rep["checks"].items()}, ensure_ascii=False), "ok" if rep["ok"] else "NG")
        sys.exit(0 if rep["ok"] else 1)
    elif args.mode == "live":
        if not args.approved:
            sys.exit("実機実行には --approved が必要です。")
        pre = fm.read_json(Path(args.out) / "preflight.json")
        if not pre or not pre.get("ok"):
            sys.exit("事前確認が合格していません（difficulty.py preflight）。")
        summarize(execute("live", args.out))
    elif args.mode == "regrade":
        regrade(args.folder, args.runs)
    else:
        summarize(args.folder)


if __name__ == "__main__":
    main()
