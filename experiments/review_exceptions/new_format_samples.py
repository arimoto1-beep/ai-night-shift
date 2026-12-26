"""新しい形の報告書の試験用サンプルを、実際の T013・T017 の報告書と証跡から作り、以前の形と比べる。Fake・AI 0 回・一時フォルダ。

使い方: PYTHONUTF8=1 python experiments/review_exceptions/new_format_samples.py [結果を書く Markdown]

- 元の報告書・試験記録（D:\\work\\ans-delegation\\T013・T017）は読むだけ。正式な報告書・採用済みの記録・本体のデータは変えない。
- サンプル（samples/）は試験用。正式な報告書ではない。説明の欄は、元の報告書の根拠の文をそのまま使う（読む量を公平に比べるため）。
- 評価・根拠の種類・試験名は、下の MAP の規則で開発 AI が付け直した（元の報告者が書いたものではない）:
    評価の注記のうち、確かめ方（Fake・実 AI・試験用アダプタ）と、人間が承認済みの解釈は、説明の欄へ移す → 評価は「満たした」
    「判断は利用者」と、名前を挙げた試験がない条件は、根拠の種類を「人の確認」にする
    試験名は、元の根拠の文に出てくるクラス名・試験名（試験記録にある名前）をそのまま使う
- 試験記録: T017 は systest_v.txt の写し。T013 は test_record.md に貼られた unittest -v の出力の写し。
"""
import os, re, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SRC = Path(r"D:\work\ans-delegation")
OUT = Path(__file__).resolve().parent / "samples"
S = "Scenarios."
MAP = {      # 条件: (評価, 根拠の種類, 試験名)
    "T017": {"C1": ("満たした", "試験", S + "test_every_scenario_runs_to_the_end_and_passes_with_fake"), "C2": ("満たした", "試験", "Metrics"), "C3": ("満たした", "試験", "Mismatch、Stopped"),
             "C4": ("満たした", "人の確認", "-"), "C5": ("満たした", "人の確認", "-"), "C6": ("満たした", "人の確認", "-"),
             "C7": ("満たした", "試験", S + "test_part1_covers_refusals_cancel_and_stale_confirmation"),
             "C8": ("満たした", "試験", S + "test_c8_task_state_is_explicitly_checked_after_cancel、" + S + "test_part1_covers_refusals_cancel_and_stale_confirmation"),
             "C9": ("満たした", "試験", S + "test_part1_covers_refusals_cancel_and_stale_confirmation"), "C10": ("満たした", "試験", "Isolation"),
             "C11": ("満たした", "試験", "Isolation.test_approvals_in_the_test_happen_only_in_the_test_data"), "C12": ("満たした", "試験", "FakeByDefault、Approval"), "C13": ("満たした", "試験", "Cap")},
    "T013": {"C1": ("満たした", "試験", "C1_Delegate、Propose"), "C2": ("満たした", "試験", "C2_Status"), "C3": ("満たした", "人の確認", "-"), "C4": ("満たした", "人の確認", "-"),
             "C5": ("満たした", "人の確認", "-"), "C6": ("満たした", "試験", "C5_C6_Receive、ProposeReceive、R01_Context、R01_PythonAsk"),
             "C7": ("満たした", "試験", "C7_Check、Walkthrough"), "C8": ("満たした", "試験", "C8_Adopt、ProposeAdopt")},
}
NOTE = re.compile(r"^(満たした|満たす)[（(](.*)[）)]$")


def rows(text, n):
    """元の報告書の、条件ごとの行。[(条件ID, 条件の文, 評価, 根拠)]"""
    out = {}
    for ln in text.splitlines():
        m = re.match(r"\|\s*(C\d+)\s+(.*?)\s*\|\s*(.*?)\s*\|\s*(.*)\|\s*$", ln)
        if m and m.group(1) not in out and int(m.group(1)[1:]) <= n:
            out[m.group(1)] = (m.group(1), m.group(2), m.group(3), m.group(4).strip())
    return [out[f"C{k}"] for k in range(1, n + 1)]


def log_of(name):
    if name == "T017":
        return (SRC / "T017" / "systest_v.txt").read_text(encoding="utf-8")
    t = (SRC / "T013" / "test_record.md").read_text(encoding="utf-8")
    return t[t.index("```", t.index("## DL003 の試験")) + 3:].split("```")[0].lstrip("\n")


def new_report(name, rs):
    L = ["依頼ID: DL001", "", f"（試験用サンプル。{name} の実際の報告書の内容を、新しい形に写したもの。正式な報告書ではない）", "", "## 完了の条件ごとの根拠", "",
         "| 条件 | 評価 | 根拠の種類 | 試験名 | 説明 |", "|---|---|---|---|---|"]
    for cid, _, ev, basis in rs:
        e, kind, tests = MAP[name][cid]
        m = NOTE.match(ev)
        L.append(f"| {cid} | {e} | {kind} | {tests} | " + (f"（元の評価の注記: {m.group(2)}）" if m else "") + basis + " |")
    return "\n".join(L) + "\n"


def measure(name, rs, report, log):
    tmp = Path(tempfile.mkdtemp(prefix="nf_"))
    os.environ["ANS_DATA"] = str(tmp / "data")
    from ai_night_shift import dialogue
    from ai_night_shift.backlog import Backlog
    from ai_night_shift.delegate import Delegations
    run = dialogue.run_cli
    run(["add", "練習"]); run(["plan", "--fake"])
    bl = Backlog(tmp / "data"); it = bl.get_item("T001")
    it["criteria"] = [{"id": cid, "text": text, "fragments": []} for cid, text, _, _ in rs]
    bl.save_item(it)
    run(["delegate", "T001", "--to", "x", "--yes"])
    (tmp / "report.md").write_text(re.sub(r"依頼ID\s*[:：]\s*DL\d+", "依頼ID: DL001", report), encoding="utf-8")
    (tmp / "test.log").write_text(log, encoding="utf-8")
    rc, o = run(["receive", "DL001", "--report", str(tmp / "report.md"), "--test-log", str(tmp / "test.log"), "--unmarked"]); assert rc == 0, o
    d = Delegations(tmp / "data"); rec = d.get("DL001"); tri = d.triage(rec); fd = d.findings(rec)
    by = {s: [c for c, v in tri["criteria"].items() if v["status"] == s] for s in ("exception", "unverified", "checked")}
    eng = dialogue.Engine(tmp / "data")
    ov = eng.handle("DL001を確認したい").text
    says, rep = 1, eng.handle("すべて合格")                       # 確認したい → すべて合格 →（要確認に 1 つずつ）→ y
    says += 1
    while rep.confirm is None:
        rep = eng.handle("合格"); says += 1
    cf = "\n".join(rep.confirm.lines)
    done = eng.answer_confirm(rep.confirm.token, True)
    chars = lambda ids: sum(len(fd[c]["eval"]) + len(fd[c]["basis"]) for c in ids if c in fd)
    modes = {}
    for c in d.get("DL001")["checks"]:
        modes[(c["mode"], c["evidence_check"])] = modes.get((c["mode"], c["evidence_check"]), 0) + 1
    return {"n": len(rs), "by": by, "overview": len(ov), "confirm": len(cf), "says": says, "exc_chars": chars(by["exception"]), "all_chars": chars(fd), "log": tri["logs"], "overall": tri["overall"], "modes": modes,
            "reasons": {c: tri["criteria"][c]["reasons"] for c in by["exception"]}}


def main():
    OUT.mkdir(exist_ok=True)
    L = ["# 以前の形と新しい形の報告書の比較（T013・T017 を材料にした試験用サンプル。Fake・AI 0 回）", ""]
    for name, n in (("T017", 13), ("T013", 8)):
        old = (SRC / name / "report.md").read_text(encoding="utf-8")
        rs, log = rows(old, n), log_of(name)
        new = new_report(name, rs)
        (OUT / f"{name}_report_new_format.md").write_text(new, encoding="utf-8", newline="\n")
        (OUT / f"{name}_test.log").write_text(log, encoding="utf-8", newline="\n")
        a, b = measure(name, rs, old, log), measure(name, rs, new, log)
        L += [f"## {name}（条件 {n} 件）", "", "| | 以前の形（実際の報告書） | 新しい形（サンプル） |", "|---|---|---|"]
        f = lambda r, k: f"{len(r['by'][k])}" + (f"（{', '.join(r['by'][k])}）" if r["by"][k] and k == "exception" else "")
        for label, g in (("要確認（人間が 1 つずつ判断する条件）", lambda r: f(r, "exception")), ("機械では未照合（まとめて合格にできるが、確認済みではない）", lambda r: f(r, "unverified")),
                         ("機械で照合済み", lambda r: f(r, "checked")), ("要確認の条件の、評価と根拠の文字数（人間が読む必要がある量）", lambda r: str(r["exc_chars"])),
                         ("全条件の、評価と根拠の文字数", lambda r: str(r["all_chars"])), ("確認の開始時の一覧の文字数", lambda r: str(r["overview"])), ("確認画面の文字数", lambda r: str(r["confirm"])),
                         ("確認の記録までの発言の回数（確認したい・すべて合格・要確認ごとの合格）＋ y 1 回", lambda r: f"{r['says']} ＋ 1"),
                         ("記録（答え方, 照合の結果）: 件数", lambda r: "／".join(f"{m}・{e}: {k}" for (m, e), k in sorted(r["modes"].items()))),
                         ("試験記録", lambda r: "／".join(f"{l['verdict']}（{l['detail']}）" for l in r["log"]))):
            L.append(f"| {label} | {g(a)} | {g(b)} |")
        L += ["", "新しい形で要確認になった条件と理由:"] + [f"- {c}: " + "／".join(w) for c, w in b["reasons"].items()] + [""]
    text = "\n".join(L) + "\n"
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
