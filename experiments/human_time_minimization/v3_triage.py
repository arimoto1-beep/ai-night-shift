"""V3：実際の報告書（T017・T013。読み取りのみ・複製して使う）で、(a) 確認の画面で読む量、(b) 例外だけに絞る試作の効果。AI 0 回。"""
import os, sys, re, shutil, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
CAVEAT = re.compile(r"判断は利用者|一部|確認できていない|未確認|未実施|満たしていない|ただし|解釈|試験用アダプタ|人間が承認")
MACHINE = re.compile(r"試験|test|Test|【機械】")
for name, n in (("T017", 13), ("T013", 8)):
    tmp = Path(tempfile.mkdtemp(prefix="v3_")); os.environ["ANS_DATA"] = str(tmp / "data")
    from ai_night_shift import dialogue
    from ai_night_shift.backlog import Backlog
    from ai_night_shift.delegate import Delegations
    run = dialogue.run_cli
    run(["add", "練習"]); run(["plan", "--fake"])
    bl = Backlog(tmp / "data"); it = bl.get_item("T001")
    it["criteria"] = it["criteria"][:1] + [{"id": f"C{k}", "text": f"条件{k}", "fragments": []} for k in range(2, n + 1)]
    bl.save_item(it)
    run(["delegate", "T001", "--to", "x", "--yes"])
    src = Path(rf"D:\work\ans-delegation\{name}\report.md").read_text(encoding="utf-8")
    rp = tmp / "report.md"; rp.write_text(re.sub(r"依頼ID\s*[:：]\s*DL\d+", "依頼ID: DL001", src), encoding="utf-8")
    rc, o = run(["receive", "DL001", "--report", str(rp), "--unmarked"]); assert rc == 0, o
    d = Delegations(tmp / "data"); rec = d.get("DL001"); fd = d.findings(rec)
    eng = dialogue.Engine(tmp / "data")
    ov = eng.handle("DL001を確認したい").text
    rep = eng.handle("すべて合格"); cf = "\n".join(rep.confirm.lines)
    full = sum(len(v["eval"]) + len(v["basis"]) for v in fd.values())
    exc = [c for c, v in fd.items() if CAVEAT.search(v["eval"] + v["basis"]) or not MACHINE.search(v["basis"])]
    plain = [c for c in fd if c not in exc]
    exc_chars = sum(len(fd[c]["eval"]) + len(fd[c]["basis"]) for c in exc)
    print(f"{name}: 条件 {n}／抜き出し {len(fd)}／報告書 {len(src)} 文字")
    print(f"  読む量: 一覧 {len(ov)} 文字＋確認画面 {len(cf)} 文字（根拠の全文は計 {full} 文字）")
    print(f"  例外の候補（注記つき・機械の根拠なし）: {len(exc)} 件 {exc}／それ以外: {len(plain)} 件 → 例外の根拠の全文 {exc_chars} 文字")
    for c in exc:
        print(f"    {c}: {fd[c]['eval'][:50]}")
