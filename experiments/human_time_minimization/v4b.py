import os, sys, subprocess, tempfile
from pathlib import Path
tree = sys.argv[1]; sys.path.insert(0, tree)
env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=tree)
def ans(data, *a):
    return subprocess.run([sys.executable, "-m", "ai_night_shift", *a], env=dict(env, ANS_DATA=str(data)), capture_output=True, text=True, encoding="utf-8", cwd=tree)
fails = 0
for trial in range(4):
    ds = [Path(tempfile.mkdtemp(prefix=f"v4_{k}_")) / "data" for k in range(4)]
    for x in ds:
        ans(x, "add", "仕事"); ans(x, "plan", "--fake"); ans(x, "allow", "T001", "--yes")
    ps = [subprocess.Popen([sys.executable, "-m", "ai_night_shift", "run", "T001", "--fake"], env=dict(env, ANS_DATA=str(x)), cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for x in ds]
    for p in ps:
        o, e = p.communicate()
        if p.returncode:
            fails += 1
            print("FAIL rc", p.returncode, (o.decode("utf-8", "replace") + e.decode("utf-8", "replace")).strip()[-600:])
print("失敗", fails, "/ 16")
# 逐次なら？
x = Path(tempfile.mkdtemp(prefix="v4s_")) / "data"
ans(x, "add", "仕事"); ans(x, "plan", "--fake"); ans(x, "allow", "T001", "--yes"); r = ans(x, "run", "T001", "--fake"); print("逐次 rc", r.returncode)
