"""実際の報告書（T017・T013。以前の形。読み取りのみ・複製して使う）を、いまの機械の照合にかける。AI 0 回・一時フォルダ。
使い方: PYTHONUTF8=1 python experiments/review_exceptions/real_reports.py"""
import os, re, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
for name, n in (("T017", 13), ("T013", 8)):
    src_p = Path(rf"D:\work\ans-delegation\{name}\report.md")
    if not src_p.exists():
        print(f"{name}: 報告書がありません（{src_p}）")
        continue
    tmp = Path(tempfile.mkdtemp(prefix="real_"))
    os.environ["ANS_DATA"] = str(tmp / "data")
    from ai_night_shift import dialogue
    from ai_night_shift.backlog import Backlog
    from ai_night_shift.delegate import Delegations
    run = dialogue.run_cli
    run(["add", "練習"]); run(["plan", "--fake"])
    bl = Backlog(tmp / "data"); it = bl.get_item("T001")
    it["criteria"] = it["criteria"][:1] + [{"id": f"C{k}", "text": f"条件{k}", "fragments": []} for k in range(2, n + 1)]
    bl.save_item(it)
    run(["delegate", "T001", "--to", "x", "--yes"])
    rp = tmp / "report.md"
    rp.write_text(re.sub(r"依頼ID\s*[:：]\s*DL\d+", "依頼ID: DL001", src_p.read_text(encoding="utf-8")), encoding="utf-8")
    rc, o = run(["receive", "DL001", "--report", str(rp), "--unmarked"]); assert rc == 0, o
    d = Delegations(tmp / "data"); tri = d.triage(d.get("DL001")); fd = d.findings(d.get("DL001"))
    by = {s: [c for c, v in tri["criteria"].items() if v["status"] == s] for s in ("exception", "unverified", "checked")}
    eng = dialogue.Engine(tmp / "data")
    ov = eng.handle("DL001を確認したい").text
    rep = eng.handle("すべて合格")
    print(f"{name}: 条件 {n}／要確認 {len(by['exception'])} {by['exception']}／未照合 {len(by['unverified'])}／照合済み {len(by['checked'])}／一覧 {len(ov)} 文字／「すべて合格」のあと確認画面 {'あり' if rep.confirm else 'なし（要確認の条件にとどまる）'}")
    for c in by["exception"]:
        print(f"    {c}: 評価「{fd[c]['eval'][:60]}」 ← " + "／".join(tri["criteria"][c]["reasons"])[:90])
