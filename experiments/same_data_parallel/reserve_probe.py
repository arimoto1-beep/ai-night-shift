"""同じデータの場所での並列実行の設計案（docs/design/SAME_DATA_PARALLEL.md）の技術検証。Fake・AI 0 回・一時フォルダ。本体のコードは変えない。

使い方: PYTHONUTF8=1 python experiments/same_data_parallel/reserve_probe.py

全体のロックを外したときに何が起きるかと、設計案の部品（短いロックの中での確保・排他的作成）で防げるかを、複数のプロセスで確かめる。
  A  いまの数え方（gate で数える → intent を書く）を、ロックなしで同時に行う … 上限を超えるか
  B  設計案：短いロックの中で「数える＋intent を書く」を 1 つにする … 上限ちょうどで止まるか
  C  いまの採番（一覧の最大＋1）を、ロックなしで同時に行う … 番号が重なるか
  D  設計案：排他的作成（O_EXCL）で番号を取る … 重ならないか
  E  設計案：仕事ごとの実行権（排他的作成）… 同じ仕事を取れるのは 1 つだけか。持ち主のプロセスが消えたあと、回収できるか
  F  いまの台帳の追記（O_APPEND で 1 行ずつ）を、ロックなしで同時に行う … 行が失われるか
  G  設計案：短いロックの中で追記する … 行が失われないか
  H  いまのロック（fsutil.Lock）を、取り合いの中で繰り返し取って放す … 放すときに失敗するか
ここでの B・D・E・G は、設計を確かめるための試作で、製品の実装ではない。
"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ai_night_shift import fsutil                                    # noqa: E402
from ai_night_shift.ledger import DEFAULT_POLICY, BudgetStop, Ledger   # noqa: E402

PROCS, TRIES, CAP, APPENDS = 8, 5, 10, 100


def policy():
    return {**DEFAULT_POLICY, "max_calls_per_day": CAP, "max_calls_per_run": 10 ** 6}


class short_lock:
    """試作：短いロック。いまの fsutil.Lock を使い、取るとき・放すときの PermissionError（ほかのプロセスがロックファイルを
    開いている・消している瞬間に起きる）を、取り合いとして扱ってやり直す。"""

    def __init__(self, data):
        self.lock = fsutil.Lock(data, name="ledger.lock")

    def __enter__(self):
        end = time.time() + 300
        while True:
            try:
                self.lock.acquire(timeout=300)
                return
            except PermissionError:
                if time.time() > end:
                    raise
                time.sleep(0.005)

    def __exit__(self, *a):
        for i in range(200):
            try:
                self.lock.path.unlink()
                return
            except FileNotFoundError:
                return
            except PermissionError:
                time.sleep(0.005)
        raise fsutil.StoreError("ロックを放せませんでした")


def wait_until(t):
    while time.time() < t:
        time.sleep(0.001)


def worker(mode, data, start, k):
    data = Path(data)
    wait_until(float(start))
    if mode in ("A", "B"):
        led, got = Ledger(data), 0
        for _ in range(TRIES):
            try:
                if mode == "A":
                    led.gate(policy(), "batch", 10, "fake")
                    time.sleep(0.02)                                  # 数えてから書くまでの間（実際は、プロンプトの組み立てなど）
                    led.intent("fake", "probe", 10, "batch")
                else:
                    with short_lock(data):
                        led.gate(policy(), "batch", 10, "fake")
                        time.sleep(0.02)
                        led.intent("fake", "probe", 10, "batch")
                got += 1
            except BudgetStop:
                break
        print(got)
    elif mode in ("C", "D"):
        d = data / "items"
        for _ in range(TRIES):
            if mode == "C":
                nums = [int(p.stem[1:]) for p in d.glob("T*.json")]
                n = max(nums) + 1 if nums else 1
                time.sleep(0.01)
                (d / f"T{n:03d}.json").write_text(json.dumps({"by": k}), encoding="utf-8")      # 同じ番号なら、後の書き込みが前を上書きする
            else:
                n = 1
                while True:
                    try:
                        fd = os.open(d / f"T{n:03d}.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL)
                        os.write(fd, json.dumps({"by": k}).encode()); os.close(fd)
                        break
                    except FileExistsError:
                        n += 1
        print(TRIES)
    elif mode in ("F", "G"):
        led = Ledger(data)
        for i in range(APPENDS):
            if mode == "F":
                led.intent("fake", f"p{k}-{i}", 10, "batch")
            else:
                with short_lock(data):
                    led.intent("fake", f"p{k}-{i}", 10, "batch")
        print(APPENDS)
    elif mode == "H":
        bad = 0
        for i in range(APPENDS):
            lock = fsutil.Lock(data, name="h.lock")
            try:
                lock.acquire(timeout=120)
            except fsutil.StoreError:
                continue
            except PermissionError:                                   # 取るときの失敗（消している途中のファイルは作れない）
                bad += 1000
                continue
            try:
                lock.release()
            except PermissionError:
                bad += 1
                for _ in range(400):                                  # 後始末（試験を続けるため）
                    try:
                        lock.path.unlink(); break
                    except FileNotFoundError:
                        break
                    except PermissionError:
                        time.sleep(0.005)
        print(bad)
    elif mode == "E":
        try:
            fd = os.open(data / "leases" / "T001.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            os.write(fd, json.dumps({"pid": os.getpid(), "by": k}).encode()); os.close(fd)
            print(1)
        except FileExistsError:
            print(0)


def spawn(mode, data):
    start = time.time() + 1.5
    ps = [subprocess.Popen([sys.executable, __file__, "--worker", mode, str(data), str(start), str(k)], stdout=subprocess.PIPE, text=True,
                           env={**os.environ, "PYTHONUTF8": "1"}) for k in range(PROCS)]
    return [int(p.communicate()[0].strip() or 0) for p in ps]


def main():
    tmp = Path(tempfile.mkdtemp(prefix="par_probe_"))
    print(f"プロセス {PROCS} 個 × 各 {TRIES} 回。1 日の上限 {CAP} 回。試験データ: {tmp}")
    for mode, label in (("A", "いまの数え方・ロックなし"), ("B", "設計案：短いロックの中で数える＋書く")):
        d = tmp / mode; d.mkdir()
        got = spawn(mode, d)
        n = Ledger(d).count_calls()
        print(f"{mode} {label}: 台帳の呼び出し {n} 回（上限 {CAP}）→ " + ("上限を超えた" if n > CAP else "上限ちょうど" if n == CAP else "上限未満") + f"。プロセスごと {got}")
    for mode, label in (("C", "いまの採番（最大＋1）・ロックなし"), ("D", "設計案：排他的作成で番号を取る")):
        d = tmp / mode; (d / "items").mkdir(parents=True)
        spawn(mode, d)
        n = len(list((d / "items").glob("T*.json")))
        print(f"{mode} {label}: 作ろうとした {PROCS * TRIES} 件 → 残ったファイル {n} 件" + ("（番号が重なり、上書きで失われた）" if n < PROCS * TRIES else "（重なりなし）"))
    d = tmp / "E"; (d / "leases").mkdir(parents=True)
    got = spawn("E", d)
    lease = json.loads((d / "leases" / "T001.json").read_text(encoding="utf-8"))
    alive = fsutil.pid_alive(lease["pid"])
    print(f"E 設計案：仕事ごとの実行権: 取れたプロセス {sum(got)} 個（{PROCS} 個中）。持ち主のプロセスは終了済み → 生存の確認 {alive} → " + ("回収してよい（古い実行権）" if not alive else "回収しない"))
    for mode, label in (("F", "いまの台帳の追記・ロックなし"), ("G", "設計案：短いロックの中で追記")):
        d = tmp / mode; d.mkdir()
        spawn(mode, d)
        raw = (d / "ledger" / "ledger.jsonl").read_bytes().splitlines()
        okl = sum(1 for l in raw if l.strip() and _json_ok(l))
        print(f"{mode} {label}: 書いた {PROCS * APPENDS} 行 → 台帳に残った {len(raw)} 行（読める {okl} 行）" + ("（失われた）" if len(raw) < PROCS * APPENDS else "（すべて残った）"))
    d = tmp / "H"; d.mkdir()
    bad = spawn("H", d)
    print(f"H いまのロックを取り合いの中で取って放す（{PROCS} プロセス × {APPENDS} 回）: PermissionError で失敗 ―― 取るとき {sum(x // 1000 for x in bad)} 回・放すとき {sum(x % 1000 for x in bad)} 回")
    return 0


def _json_ok(l):
    try:
        json.loads(l)
        return True
    except ValueError:
        return False


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa
        pass
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        worker(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]))
    else:
        sys.exit(main())
