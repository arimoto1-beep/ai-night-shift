"""V5 の再確認：報告書は「すべて合格」、試験記録は FAILED ―― 修正後は、取り込みで警告し、まとめての合格を記録しない。Fake・AI 0 回・一時フォルダ。
使い方: PYTHONUTF8=1 python experiments/review_exceptions/v5_recheck.py"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
tree = str(Path(__file__).resolve().parents[2])
tmp = Path(tempfile.mkdtemp(prefix="v5_")); d = tmp / "data"
def ans(*a, inp=None):
    return subprocess.run([sys.executable, "-m", "ai_night_shift", *a], env=dict(os.environ, ANS_DATA=str(d), PYTHONUTF8="1"), capture_output=True, text=True, encoding="utf-8", cwd=tree, input=inp)
ans("add", "仕事"); ans("plan", "--fake"); ans("delegate", "T001", "--to", "x", "--yes")
(tmp / "r.md").write_text("依頼ID: DL001\n| C1 | 満たした | 試験 12 件がすべて合格 |\n", encoding="utf-8")
(tmp / "t.log").write_text("Ran 12 tests\nFAILED (failures=5)\n", encoding="utf-8")
r = ans("receive", "DL001", "--report", str(tmp / "r.md"), "--test-log", str(tmp / "t.log"))
print("取り込み: rc", r.returncode)
print("  " + "\n  ".join(l.strip() for l in r.stdout.splitlines() if "失敗" in l or "例外" in l or "要確認" in l))
r = ans("confirm", "DL001", "pass", "--all"); print("まとめての合格（--all）: rc", r.returncode, (r.stdout + r.stderr).strip()[:90])
r = ans("adopt", "DL001", inp="y\n"); print("確認なしの採用: rc", r.returncode, (r.stdout + r.stderr).strip().splitlines()[-1][:90])
r = ans("confirm", "DL001", "pass", "--criterion", "C1"); print("人間が条件を名指しした合格: rc", r.returncode)
rec = json.loads(next((d / "delegations").rglob("DL001.json")).read_text(encoding="utf-8")) if list((d / "delegations").rglob("DL001.json")) else None
if rec:
    print("  記録:", [(c["criterion"], c["result"], c["mode"], c["evidence_check"]) for c in rec["checks"]])
