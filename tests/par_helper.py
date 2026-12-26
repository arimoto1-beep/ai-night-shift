"""並行試験の補助（tests/test_parallel_foundation.py が、別プロセスとして起動する）。実 AI は呼ばない。

  cli <待ち秒> <印のフォルダ> <ans の引数…>   Fake の応答を遅らせて ans を実行する。AI を呼ぶたびに、印のファイル（call1, call2…）を置く
  lock <データ> <回数> <開始時刻>             全体のロックを取って、数を 1 増やして、放す
  reserve <データ> <回数> <上限> <開始時刻>   呼び出しの枠の確保（1 日の上限つき）。確保できた回数を表示
  append <データ> <回数> <開始時刻>           台帳へ追記
  claim <データ> <回数> <開始時刻>            仕事の番号を取って、ファイルを作る
  lease <データ> <仕事> <開始時刻> <持つ秒>   実行権を取る。取れたら 1、取れなければ 0 を表示
  holdlock <データ> <持つ秒>                  全体のロックを持ったままにする（強制終了の試験用）
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def wait(t):
    while time.time() < float(t):
        time.sleep(0.001)


def main(a):
    mode = a[0]
    from ai_night_shift import fsutil
    if mode == "cli":
        delay, marks = float(a[1]), Path(a[2])
        from ai_night_shift import ai, cli
        orig, n = ai.RuleFake.invoke, [0]

        def slow(self, req):
            n[0] += 1
            marks.mkdir(parents=True, exist_ok=True)
            (marks / f"call{n[0]}").write_text(req.purpose, encoding="utf-8")
            end = time.time() + delay
            while time.time() < end and not (marks / "go").exists():      # 「go」を置くと、待ちを打ち切る
                time.sleep(0.02)
            return orig(self, req)
        ai.RuleFake.invoke = slow
        return cli.main(a[3:])
    data = Path(a[1])
    if mode == "lock":
        wait(a[3])
        for _ in range(int(a[2])):
            with fsutil.hold(data, timeout=120):
                p = data / "counter.txt"
                v = int(p.read_text()) if p.exists() else 0
                p.write_text(str(v + 1))
    elif mode == "reserve":
        from ai_night_shift.ledger import DEFAULT_POLICY, BudgetStop, Ledger
        pol, got = {**DEFAULT_POLICY, "max_calls_per_day": int(a[3]), "max_calls_per_run": 10 ** 6}, 0
        wait(a[4])
        for _ in range(int(a[2])):
            try:
                Ledger(data).reserve(pol, "batch", 10, "fake", "probe")
                got += 1
            except BudgetStop:
                break
        print(got)
    elif mode == "append":
        from ai_night_shift.ledger import Ledger
        wait(a[3])
        for i in range(int(a[2])):
            Ledger(data).intent("fake", f"p{os.getpid()}-{i}", 10, "batch")
            fsutil.append_event(data, "probe", n=i)
    elif mode == "claim":
        from ai_night_shift.backlog import Backlog
        bl = Backlog(data)
        wait(a[3])
        ids = []
        for _ in range(int(a[2])):
            i = bl.new_item_id()
            bl.save_item({"id": i, "by": os.getpid()})
            ids.append(i)
        print(json.dumps(ids))
    elif mode == "lease":
        from ai_night_shift import lease
        wait(a[3])
        try:
            lease.acquire(data, a[2])
            print(1, flush=True)
            time.sleep(float(a[4]))
            lease.release(data, a[2])
        except fsutil.StoreError:
            print(0, flush=True)
    elif mode == "holdlock":
        fsutil.Lock(data).acquire()
        print("held", flush=True)
        time.sleep(float(a[2]))
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except Exception:  # noqa
            pass
    sys.exit(main(sys.argv[1:]))
