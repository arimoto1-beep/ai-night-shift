"""V1：完了条件の数 N と、人間の操作回数（発言・y）の関係。Fake なし（定型の言い方だけ・AI 0 回）。隔離した試験データ。"""
import os, sys, tempfile, json
from pathlib import Path
tree, label = sys.argv[1], sys.argv[2]
sys.path.insert(0, tree)
out = []
for n in (3, 8, 13, 20):
    tmp = Path(tempfile.mkdtemp(prefix="v1_"))
    os.environ["ANS_DATA"] = str(tmp / "data")
    from ai_night_shift import dialogue
    from ai_night_shift.backlog import Backlog
    run = dialogue.run_cli
    run(["add", "練習：説明書を整理したい"]); run(["plan", "--fake"])
    bl = Backlog(tmp / "data"); it = bl.get_item("T001")
    it["criteria"] = it["criteria"][:1] + [{"id": f"C{k}", "text": f"条件{k}", "fragments": []} for k in range(2, n + 1)]
    bl.save_item(it)
    rc, o = run(["delegate", "T001", "--to", "x", "--yes"]); assert rc == 0, o
    rp = tmp / "r.md"
    rp.write_text("依頼ID: DL001\n| 条件 | 評価 | 根拠 |\n|---|---|---|\n" + "".join(f"| C{k} | 満たした | 試験 t{k} |\n" for k in range(1, n + 1)), encoding="utf-8")
    rc, o = run(["receive", "DL001", "--report", str(rp)]); assert rc == 0, o
    eng = dialogue.Engine(tmp / "data")
    says = ys = 0
    def say(t):
        global says, ys
        says += 1
        rep = eng.handle(t)
        if rep.confirm:
            ys += 1
            rep = eng.answer_confirm(rep.confirm.token, True)
        return rep
    rep = say("DL001を確認したい")
    if label == "branch":
        say("すべて合格")
    else:
        for _ in range(n):
            rep = say("合格")
    say("DL001を採用する")
    from ai_night_shift.delegate import Delegations
    st = Delegations(tmp / "data").get("DL001")["status"]
    out.append((n, says, ys, st))
print(label, out)
