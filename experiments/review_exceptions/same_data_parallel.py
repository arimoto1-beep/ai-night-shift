"""同じデータの場所で、別々の仕事を同時に実行するとどうなるか（現状の確かめ）。Fake・AI 0 回・一時フォルダ。
使い方: PYTHONUTF8=1 python experiments/review_exceptions/same_data_parallel.py"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
tree = str(Path(__file__).resolve().parents[2])
env = dict(os.environ, PYTHONUTF8="1")
tmp = Path(tempfile.mkdtemp(prefix="sdp_")); d = tmp / "data"
def ans(*a):
    return subprocess.run([sys.executable, "-m", "ai_night_shift", *a], env=dict(env, ANS_DATA=str(d)), capture_output=True, text=True, encoding="utf-8", cwd=tree)
def pop(*a):
    return subprocess.Popen([sys.executable, "-m", "ai_night_shift", *a], env=dict(env, ANS_DATA=str(d)), cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
for k in range(1, 5):
    ans("add", f"仕事{k}"); ans("plan", "--fake")
items = sorted(p.stem for p in (d / "items").glob("T*.json"))
print("仕事:", items)
for t in items:
    r = ans("allow", t, "--yes"); assert r.returncode == 0, r.stdout + r.stderr
# 1. 短い実行（Fake）を、別々の仕事で同時に始める：全体のロックで 1 つずつ順に進む（待ちは 5 秒まで）
t0 = time.time(); ps = [pop("run", t, "--fake") for t in items]
res = [(p.communicate(), p.returncode) for p in ps]
print(f"1. 同時に {len(items)} 件の run（Fake・短い）: rc={[rc for _, rc in res]} {time.time() - t0:.1f} 秒")
work = Path(str(d) + "_work")
print("   作業領域:", sorted(p.name for p in work.iterdir()) if work.exists() else "なし", "／状態:", [json.loads((d / "items" / f"{t}.json").read_text(encoding="utf-8"))["state"] for t in items])
led = d / "ledger" / "ledger.jsonl"
print("   台帳の記録:", sum(1 for _ in led.open(encoding="utf-8")) if led.exists() else 0, "件（上限は、このデータの場所で共有）")
# 2. 長い実行を模す：ロックを 8 秒持ったままにして、別の仕事の操作を試す（実 AI の 1 回は数十秒かかる）
ans("add", "仕事5"); ans("plan", "--fake")
new = sorted(p.stem for p in (d / "items").glob("T*.json"))[-1]
ans("allow", new, "--yes")
holder = subprocess.Popen([sys.executable, "-c", "import sys,time; sys.path.insert(0, sys.argv[1]); from ai_night_shift import fsutil; l = fsutil.Lock(sys.argv[2]).acquire(); time.sleep(8); l.path.unlink()", tree, str(d)])
time.sleep(1.0)
for name, a in (("別の仕事の run", ("run", new, "--fake")), ("別の仕事の確認の記録（confirm）", ("confirm", "DL999", "pass", "--all")), ("一覧（backlog。読み取り）", ("backlog",)), ("登録（add）", ("add", "仕事6"))):
    t0 = time.time(); r = ans(*a)
    print(f"2. 長い実行の最中の {name}: rc={r.returncode} {time.time() - t0:.1f} 秒 {(r.stderr or r.stdout).strip().splitlines()[-1][:70] if (r.stderr or r.stdout).strip() else ''}")
holder.wait()
