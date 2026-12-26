"""並行試験用：このフォルダを PYTHONPATH に入れて起動した Python（調整役が起動する実行のプロセスを含む）で、Fake の AI を遅らせ、
印を置き、障害を注入する。環境変数 ANS_PAR_MARKS があるときだけ働く。製品のコードには手を入れない。実 AI は呼ばない。

  ANS_PAR_MARKS  印を置くフォルダ。AI を呼ぶたびに <仕事ID>_<目的>.start、返す直前に .end を置く（中身は時刻）
  ANS_PAR_DELAY  1 回の呼び出しの待ち（秒）。印のフォルダに go を置くと、待ちを打ち切る
  ANS_PAR_DELAYS "T002=3,T003=0.2"：仕事ごとの待ち（ANS_PAR_DELAY より優先）
  ANS_PAR_FAULT  "<障害の点>@<仕事ID>"：その仕事の実行のプロセスだけ、その点で強制終了を模す
  ANS_PAR_KILL   "<目的>@<仕事ID>"：その呼び出しの最中に、プロセスを即座に終了する（結果を書かない）
  ANS_PAR_STATUS "<状態>@<仕事ID>"：その仕事の呼び出しの結果の状態を差し替える（safety・limit・auth など）
"""
import os
import sys
import time

if os.environ.get("ANS_PAR_MARKS"):
    def _install():
        from pathlib import Path
        from ai_night_shift import ai, fsutil
        marks = Path(os.environ["ANS_PAR_MARKS"])
        delay = float(os.environ.get("ANS_PAR_DELAY", "0"))
        argv = sys.argv
        me = argv[argv.index("run-worker") + 1] if "run-worker" in argv else ""
        for kv in filter(None, os.environ.get("ANS_PAR_DELAYS", "").split(",")):
            if kv.split("=")[0] == me:
                delay = float(kv.split("=")[1])
        n = [0]
        fault = os.environ.get("ANS_PAR_FAULT", "")
        if fault and fault.split("@")[1] == me:
            fsutil.FAULT = fault.split("@")[0]
        orig = ai.RuleFake.invoke

        def slow(self, req):
            n[0] += 1
            item = me or f"p{os.getpid()}"
            name = f"{item}_{req.purpose}_{n[0]}"
            marks.mkdir(parents=True, exist_ok=True)
            (marks / f"{name}.start").write_text(repr(time.time()))
            kill = os.environ.get("ANS_PAR_KILL", "")
            if kill and kill == f"{req.purpose}@{me}":
                os._exit(9)
            end = time.time() + delay
            while time.time() < end and not (marks / "go").exists():
                time.sleep(0.01)
            res = orig(self, req)
            st = os.environ.get("ANS_PAR_STATUS", "")
            if st and st.split("@")[1] == me:
                res = ai.Result(st.split("@")[0], "試験用の応答", model="fake")
            (marks / f"{name}.end").write_text(repr(time.time()))
            return res
        ai.RuleFake.invoke = slow
    try:
        _install()
    except Exception as e:  # noqa
        sys.stderr.write(f"par_site: {e}\n")
