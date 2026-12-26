"""V2：同じデータの場所での並列（排他）／V4：別々のデータの場所での並列（上限は場所ごと）／V5：報告と試験記録の食い違いを機械が見ない。Fake のみ。"""
import os, sys, subprocess, tempfile, time, json
from pathlib import Path
tree = sys.argv[1]; sys.path.insert(0, tree)
env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=tree)
def ans(data, *a, **k):
    return subprocess.run([sys.executable, "-m", "ai_night_shift", *a], env=dict(env, ANS_DATA=str(data)), capture_output=True, text=True, encoding="utf-8", cwd=tree, **k)
# ---- V2
tmp = Path(tempfile.mkdtemp(prefix="v2_")); d = tmp / "data"
for t in ("仕事A", "仕事B"):
    ans(d, "add", t); ans(d, "plan", "--fake")
print("V2 準備:", ans(d, "allow", "T001", "T002", "--yes").returncode)
from ai_night_shift import fsutil
with fsutil.Lock(d):                      # 別の操作（実行中の ans run に相当）がロックを持っている間
    t0 = time.time()
    r = ans(d, "run", "T002", "--fake")
    print(f"V2 ロック中の run: rc={r.returncode} {time.time()-t0:.1f}秒 {(r.stderr or r.stdout).strip()[:60]}")
    r = ans(d, "allow", "T002", "--yes"); print("V2 ロック中の allow:", r.returncode, (r.stderr or r.stdout).strip()[:40])
    r = ans(d, "add", "仕事C"); print("V2 ロック中の add（登録）:", r.returncode)
    r = ans(d, "backlog"); print("V2 ロック中の backlog（読み取り）:", r.returncode)
# ---- V4：別々のデータの場所で、同時に実行
ds = [Path(tempfile.mkdtemp(prefix=f"v4_{k}_")) / "data" for k in range(3)]
for x in ds:
    ans(x, "add", "仕事"); ans(x, "plan", "--fake"); ans(x, "allow", "T001", "--yes")
t0 = time.time()
ps = [subprocess.Popen([sys.executable, "-m", "ai_night_shift", "run", "T001", "--fake"], env=dict(env, ANS_DATA=str(x)), cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for x in ds]
rcs = [p.wait() for p in ps]
from ai_night_shift.ledger import Ledger
from ai_night_shift.backlog import Backlog
calls = [Ledger(x).count_calls() for x in ds]
print(f"V4 3 つの場所で同時に run: rc={rcs} {time.time()-t0:.1f}秒 状態={[Backlog(x).get_item('T001')['state'] for x in ds]} 台帳の回数={calls} 合計={sum(calls)}（上限は場所ごとに数える）")
# ---- V5
tmp = Path(tempfile.mkdtemp(prefix="v5_")); d = tmp / "data"
ans(d, "add", "仕事"); ans(d, "plan", "--fake"); ans(d, "delegate", "T001", "--to", "x", "--yes")
(tmp / "r.md").write_text("依頼ID: DL001\n| C1 | 満たした | 試験 12 件がすべて合格 |\n", encoding="utf-8")
(tmp / "t.log").write_text("Ran 12 tests\nFAILED (failures=5)\n", encoding="utf-8")
r = ans(d, "receive", "DL001", "--report", str(tmp / "r.md"), "--test-log", str(tmp / "t.log")); print("V5 食い違う報告と試験記録の取り込み: rc", r.returncode)
r = ans(d, "delegation", "DL001"); print("V5", [l.strip()[:110] for l in r.stdout.splitlines() if "機械の検証" in l or "確認していない" in l])
r = ans(d, "confirm", "DL001", "pass", "--criterion", "C1"); r2 = ans(d, "adopt", "DL001", "--yes"); print("V5 合格の記録→採用: rc", r.returncode, r2.returncode, (r2.stdout + r2.stderr).strip()[:60])
