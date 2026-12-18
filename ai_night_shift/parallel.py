"""複数の仕事の同時実行（段階 3）。既定は 1（従来どおり、1 つずつ）。

- 最大同時実行数は、利用者が ans parallel で設定する（データの場所ごと。<データの場所>/parallel.json）。方針ファイルの
  max_parallel_runs（既定 4）と、固定の上限 HARD_MAX を超えない。利用枠の天井（割合）を設定している環境と、無人運用（夜勤）では 1 にする。
- 調整役（ans run・ans resume のプロセス）が、仕事ごとに実行のプロセス（ans run-worker）を起動する。実行の中身は、1 つずつのときと同じ。
- 上限は、すべての実行で共有する：台帳は 1 つで、枠の確保は 1 つのロックの中（ledger.reserve）。1 回の実行の回数と時間は、
  まとめた実行（同じ run_id・同じ開始時刻）で数える。
- 互いに関係する仕事（先にやること・待ち・関連・製品全体の条件）は、同時に実行しない。同じ仕事は、実行権で 1 つだけ。
- 止まるとき：停止の依頼・上限・利用枠・安全停止のどれでも、新しい仕事を始めず、実行中の呼び出しの完了を待つ。
  ほかの実行は、次の呼び出しの確保の直前（確保と同じロックの中）に、止まる印を見て、新しい呼び出しをしない。"""
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import fsutil, lease
from .fsutil import StoreError, append_event, iso, read_json, utc_now, write_json_atomic

HARD_MAX = 4            # 設定できる最大（暫定）。止まる条件の後に完了しうる呼び出しは、最大で「同時実行数 − 1」回
WORKER_STOP = 3         # 実行のプロセスの終了コード：全体を止める条件に当たった（停止の依頼・上限など）
QUOTA_CEILINGS = ("quota_five_hour_stop_at", "quota_week_ceiling", "quota_own_week_share", "quota_own_session_share")


def _path(data):
    return Path(data) / "parallel.json"


def setting(data):
    """利用者が設定した最大同時実行数。設定がなければ 1。壊れていれば 1（安全側）。"""
    try:
        n = read_json(_path(data)).get("max_parallel_runs")
        return n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else 1
    except (OSError, ValueError, AttributeError):
        return 1


def ceiling(policy):
    c = policy.get("max_parallel_runs", HARD_MAX)
    c = c if isinstance(c, int) and not isinstance(c, bool) and c >= 1 else 1
    return min(c, HARD_MAX)


def set_setting(data, n, policy):
    if not isinstance(n, int) or n < 1:
        raise StoreError("最大同時実行数は 1 以上の整数です")
    if n > ceiling(policy):
        raise StoreError(f"最大同時実行数は {ceiling(policy)} までです（方針ファイルの max_parallel_runs と、固定の上限 {HARD_MAX} の小さいほう）")
    write_json_atomic(_path(data), {"max_parallel_runs": n, "set_utc": iso(utc_now())})
    append_event(data, "parallel_set", n=n)


def effective(data, policy, unattended=False):
    """(実際に使う同時実行数, 1 に下げた理由 or "")。"""
    n = min(setting(data), ceiling(policy))
    if n <= 1:
        return 1, ""
    if unattended:
        return 1, "無人運用では、同時に実行する仕事は 1 つです"
    on = [k for k in QUOTA_CEILINGS if policy.get(k) is not None]
    if on:
        return 1, "利用枠の天井（" + ", ".join(on) + "）を設定している環境では、同時に実行する仕事は 1 つにしています（実行中の呼び出しの分が、利用枠の信号にまだ現れないため）"
    return n, ""


def conflicts(items, a, running):
    """仕事 a が、実行中の仕事のどれかと関係しているか（関係していれば、同時に実行しない）。items：{仕事ID: 記録}。"""
    if not running:
        return False
    wide = lambda i: (items.get(i) or {}).get("scope") == "product_wide"       # noqa: E731
    if wide(a) or any(wide(b) for b in running):
        return True              # 製品全体の条件を持つ仕事は、単独で実行する

    def up(i):                   # i が（間接的にでも）先に必要とする仕事
        seen, todo = set(), [i]
        while todo:
            x = todo.pop()
            for y in list((items.get(x) or {}).get("depends_on", [])) + list((items.get(x) or {}).get("blocked_by", [])):
                if y not in seen:
                    seen.add(y)
                    todo.append(y)
        return seen
    ua = up(a)
    for b in running:
        if b == a or b in ua or a in up(b):
            return True
        if b in (items.get(a) or {}).get("relates_to", []) or a in (items.get(b) or {}).get("relates_to", []):
            return True
    return False


_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_]{0,31}")       # 起動コマンドに入れてよい語（仕事の番号・まとめた実行の番号）


def worker_cmd(iid, batch):
    """実行のプロセスを起動するコマンド。このプログラム自身の run-worker だけ。入るのは、仕事の番号と、まとめた実行の番号だけ
    （どちらも、英数字の短い語であることを確かめる）。実行方法・開始時刻・参考ファイルは、コマンドに入れず、調整役の記録（runs/batch.json）から読む。"""
    for w in (iid, batch):
        if not isinstance(w, str) or not _WORD.fullmatch(w):
            raise StoreError("実行のプロセスを起動できません（番号の形が正しくありません）。実行していません")
    return [sys.executable, "-m", "ai_night_shift", "run-worker", iid, "--batch", batch]


def run_batch(runner, ids, n, fake, reference=None, keep_stop=False):
    """調整役。全体のロックを持った状態で呼ぶ（待つ間は手放す）。戻り値：表示する行。"""
    from .inbox import package_dir
    data, log = Path(runner.box.data), []
    batch, t0 = runner.run_id, runner.t0
    lease.batch_begin(data, batch, n, t0=float(t0), fake=bool(fake), profile=None if fake else runner.profile,
                      reference=str(Path(reference).resolve()) if reference else None)
    if runner.stop_file.exists() and not keep_stop and not lease.others(data):
        runner.stop_file.unlink()                # 前の停止の依頼は引き継がない（1 つずつのときと同じ）
    env = dict(os.environ, PYTHONUTF8="1")
    env["PYTHONPATH"] = str(package_dir().parent) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    running, tried, stopping = {}, set(), ""
    try:
        while True:
            if not stopping:
                if runner.stop_file.exists():
                    stopping = "停止の依頼があったため、新しい仕事は始めません"
                elif lease.stopping(data, batch):
                    stopping = "止まる条件に当たったため、新しい仕事は始めません（" + lease.stopping(data, batch) + "）"
                if stopping:
                    log.append(stopping + "。実行中の呼び出しの完了を待ちます" if running else stopping)
            if not stopping:
                todo, _ = runner.select(ids)
                items = {i["id"]: i for i in runner.bl.items()}
                for iid in todo:
                    if len(running) >= n:
                        break
                    if iid in tried or iid in running or conflicts(items, iid, running):
                        continue
                    out = tempfile.TemporaryFile()
                    p = subprocess.Popen(worker_cmd(iid, batch), env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
                    running[iid] = (p, out)
                    tried.add(iid)
            if not running:
                break
            with fsutil.yield_held(data):        # 待つ間は、全体のロックを持たない（実行のプロセスと、人間の操作が使う）
                while all(p.poll() is None for p, _ in running.values()):
                    time.sleep(0.05)
            for iid in [i for i, (p, _) in running.items() if p.poll() is not None]:
                p, out = running.pop(iid)
                out.seek(0)
                text = out.read().decode("utf-8", errors="replace").strip()
                out.close()
                if p.returncode in (0, WORKER_STOP, 2):
                    log += [ln for ln in text.splitlines() if ln.strip()]
                else:                            # 異常終了：回収して知らせる。ほかの仕事は続ける。この実行では、もう始めない
                    log.append(f"{iid}: 実行のプロセスが異常終了しました（終了コード {p.returncode}）。結果の記録がない呼び出しは、使ったものとして数えています")
                    log += lease.recover(data)
        todo, skipped = runner.select(ids)       # 実行しなかった仕事の理由（1 つずつのときと同じ扱い）
        for iid, why, hold in skipped:
            if iid in tried:
                continue
            if hold:
                it = runner.bl.get_item(iid)
                it["state"], it["hold"] = "held", {"kind": "capability", "need": it.get("needs"), "reason": why}
                runner.bl.save_item(it)
            log.append(f"{iid}: {why}")
        return log
    finally:
        lease.batch_end(data, batch)
