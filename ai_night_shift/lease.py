"""仕事ごとの実行権。1 つの仕事を実行できるのは、実行権を持つ 1 つのプロセスだけ（二重実行の防止）。
実行権は、排他的作成のファイル（<データの場所>/runs/leases/<仕事ID>.json）。持ち主のプロセスが生きていない実行権は、
途中で終わった実行として回収する：実行の記録に中断（プロセスの終了）を残し、仕事の状態を、実行できる状態へ戻す。
結果の記録がない呼び出しは、回収しても、使ったものとして数えたままにする（実際に呼んだかは分からないため。安全側）。
生きているプロセスの実行権は、どれだけ古くても自動では回収しない（二重実行より、止まったままのほうが安全）。"""
import json
import os
from pathlib import Path

from .fsutil import SimulatedCrash, StoreError, append_event, crash_point, create_exclusive, iso, owner_alive, proc_start, read_json, utc_now, write_json_atomic

_MINE = set()      # このプロセスが、いま実際に持っている実行権（ファイルの場所）。試験の強制終了の後に残ったファイルと区別する


def _dir(data):
    return Path(data) / "runs" / "leases"


def _path(data, item):
    return _dir(data) / f"{item}.json"


def _key(p):
    return os.path.normcase(os.path.abspath(str(p)))


def _read(p):
    try:
        info = read_json(p)
        return info if isinstance(info, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}


def _live(p, info):
    """生きている持ち主がいるか。このプロセスの番号でも、いま持っていない（前の実行が途中で終わった）ものは、生きていない。"""
    if not info:
        return False
    if info.get("pid") == os.getpid() and info.get("start") == proc_start(os.getpid()):
        return _key(p) in _MINE
    return owner_alive(info)


def all_leases(data):
    """[(仕事ID, 記録, 生きているか, このプロセスのものか)]"""
    out = []
    d = _dir(data)
    for p in sorted(d.glob("*.json")) if d.exists() else []:
        info = _read(p)
        if info is None:
            continue
        out.append((p.stem, info, _live(p, info), _key(p) in _MINE))
    return out


def others(data):
    """ほかのプロセスが、いま実行している仕事。{仕事ID: 記録}"""
    return {i: info for i, info, live, mine in all_leases(data) if live and not mine}


def acquire(data, item, run_id=""):
    """実行権を取る。ほかの実行が持っていれば StoreError。持ち主のいない実行権は、回収してから取る。"""
    p = _path(data, item)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"item": item, "pid": os.getpid(), "start": proc_start(os.getpid()), "ts": iso(utc_now()), "run": run_id}, ensure_ascii=False).encode("utf-8")
    for _ in range(3):
        try:
            create_exclusive(p, body)
            _MINE.add(_key(p))
            try:
                crash_point("lease:after_acquire")
            except SimulatedCrash:
                _MINE.discard(_key(p))              # 試験：強制終了では、ファイルだけが残る
                raise
            return
        except FileExistsError:
            info = _read(p)
            if info is None:
                continue
            if _key(p) in _MINE:
                return                              # このプロセスが、すでに持っている
            if _live(p, info):
                raise StoreError(f"{item} は、ほかの実行が進めています（重複して実行しません）")
            _reclaim(data, item, p)
    raise StoreError(f"{item} の実行権を取れませんでした。少し待ってやり直してください")


def release(data, item):
    p = _path(data, item)
    if _key(p) not in _MINE:
        return
    _MINE.discard(_key(p))
    crash_point("lease:before_release")
    try:
        p.unlink()
    except FileNotFoundError:
        pass


def abandon(data, item):
    """試験用：強制終了を模す。ファイルは残し、このプロセスは「持っていない」ことにする。"""
    _MINE.discard(_key(_path(data, item)))


def _reclaim(data, item, p):
    """持ち主のいない実行権を回収する。実行の記録と仕事の状態を、続きから実行できる形に整える。"""
    data = Path(data)
    runs = data / "runs"
    open_recs = []
    for rp in sorted(runs.glob("R*.json")) if runs.exists() else []:
        try:
            r = read_json(rp)
        except (OSError, ValueError):
            continue
        if r.get("item") == item and not r.get("outcome"):
            open_recs.append((rp, r))
    if open_recs:
        rp, r = open_recs[-1]
        r["interrupted"] = {"category": "crash", "reason": "実行していたプロセスが終了しました（結果の記録がない呼び出しは、使ったものとして数えています）", "ts": iso(utc_now())}
        write_json_atomic(rp, r)
    ip = data / "items" / f"{item}.json"
    try:
        it = read_json(ip)
        if it.get("state") == "running":
            it["state"] = "ready"
            write_json_atomic(ip, it)
    except (OSError, ValueError):
        pass
    try:
        p.unlink()
    except FileNotFoundError:
        pass
    if not open_recs:       # 途中の実行の記録がない：実行を始める直前か、終えた直後に止まった
        return f"{item}: 前の実行が、始める直前か終えた直後に止まっていました（実行権だけが残っていました）。片づけました"
    append_event(data, "run_interrupted", id=open_recs[-1][1]["id"], item=item, category="crash")
    return f"{item}: 前の実行が途中で終わっていました（プロセスの終了）。保存されている所までの状態を残しました。続きは ans resume"


def recover(data):
    """持ち主のいない実行権を、すべて回収する。戻り値：利用者に示す文の一覧。"""
    return [_reclaim(data, i, _path(data, i)) for i, info, live, mine in all_leases(data) if not live and not mine]


# ---------------------------------------------------------------- まとめた実行（複数の仕事の同時実行）
def _batch_path(data):
    return Path(data) / "runs" / "batch.json"


def batch_live(data):
    """いま進んでいる、まとめた実行の記録（調整役のプロセスが生きているもの）。なければ None。"""
    info = _read(_batch_path(data))
    return info if info and owner_alive(info) else None


def batch_begin(data, batch, n, **how):
    """まとめた実行を始める。ほかのプロセスのものが進んでいれば StoreError。"""
    p = _batch_path(data)
    p.parent.mkdir(parents=True, exist_ok=True)
    cur = batch_live(data)
    if cur and not (cur.get("pid") == os.getpid() and cur.get("start") == proc_start(os.getpid())):
        raise StoreError("ほかの実行が進行中です。終わるのを待つか、止めるなら ans stop")
    write_json_atomic(p, {"id": batch, "pid": os.getpid(), "start": proc_start(os.getpid()), "ts": iso(utc_now()), "max": n, **how})
    try:
        (Path(data) / "runs" / "stopping.json").unlink()        # 前の実行の、止まる印
    except FileNotFoundError:
        pass


def batch_end(data, batch):
    info = _read(_batch_path(data))
    if info and info.get("id") == batch:
        try:
            _batch_path(data).unlink()
        except FileNotFoundError:
            pass


def set_stopping(data, batch, reason):
    """全体を止める条件に当たった印を残す（最初の原因を残す）。枠の確保と同じロックの中で書くので、印の後に新しい意図は書かれない。"""
    from .fsutil import APPEND_LOCK, APPEND_TIMEOUT, hold
    p = Path(data) / "runs" / "stopping.json"
    with hold(data, APPEND_LOCK, timeout=APPEND_TIMEOUT):
        cur = _read(p)
        if cur and cur.get("batch") == batch:
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(p, {"batch": batch, "reason": str(reason)[:300], "ts": iso(utc_now())})


def stopping(data, batch):
    """この実行（batch）に、止まる印があれば、その理由。なければ ""。"""
    info = _read(Path(data) / "runs" / "stopping.json")
    return (info.get("reason") or "止まる条件") if info and info.get("batch") == batch else ""
