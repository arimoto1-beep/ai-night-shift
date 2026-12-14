"""原子的な書き込み、ロック、追記専用イベント記録、障害注入の点。"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path


class StoreError(Exception):
    pass


class SimulatedCrash(BaseException):
    """試験用：その点で強制終了したことを表す（except Exception で捕まらない）。"""


FAULT = None  # 試験が点の名前を入れる


def crash_point(name):
    if FAULT == name:
        raise SimulatedCrash(name)


def utc_now():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def replace_retry(src, dst, attempts=6):
    """os.replace。Windows で他のプロセス等が開いていて失敗する場合に再試行する。"""
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == attempts - 1:
                raise StoreError(f"ファイルの置換に失敗しました（他のプログラムが使用中の可能性）: {dst}")
            time.sleep(0.05 * (i + 1))


def write_bytes_atomic(path, data, part_suffix=".part", point=None):
    """同じディレクトリの一時ファイル→フラッシュ→改名。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + part_suffix)
    with open(part, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if point:
        crash_point(point)
    replace_retry(part, path)


def write_json_atomic(path, obj, point=None):
    data = (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    write_bytes_atomic(path, data, point=point)


def read_json(path):
    with open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def append_event(data_dir, event, **fields):
    """追記専用 JSONL。1行を1回の書き込みで追記する。本文の値は記録しない。"""
    d = Path(data_dir) / "events"
    d.mkdir(parents=True, exist_ok=True)
    rec = {"ts": iso(utc_now()), "event": event, **fields}
    line = (json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(d / "events.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line)
        os.fsync(fd)
    finally:
        os.close(fd)


def read_events(data_dir):
    p = Path(data_dir) / "events" / "events.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            out.append({"event": "_corrupt_line", "raw_len": len(line)})
    return out


def pid_alive(pid):
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Lock:
    """排他的作成のロックファイル。古いロックはプロセスの生存を確認して回収する。"""

    def __init__(self, data_dir, name="lock"):
        self.path = Path(data_dir) / name

    def acquire(self, timeout=5.0):
        end = time.time() + timeout
        while True:
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                os.write(fd, json.dumps({"pid": os.getpid(), "ts": iso(utc_now())}).encode())
                os.close(fd)
                return self
            except FileExistsError:
                if self.reclaim_if_stale():
                    continue
                if time.time() >= end:
                    raise StoreError("他の AI夜勤の操作が実行中です（ロック）。少し待ってやり直してください")
                time.sleep(0.05)

    def reclaim_if_stale(self):
        try:
            info = json.loads(self.path.read_text(encoding="utf-8"))
            pid = int(info.get("pid", 0))
        except (OSError, ValueError):
            # 書きかけの可能性があるので、短く待ってからもう一度見る
            time.sleep(0.1)
            try:
                info = json.loads(self.path.read_text(encoding="utf-8"))
                pid = int(info.get("pid", 0))
            except (OSError, ValueError):
                pid = 0
        if pid and pid_alive(pid):
            return False
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            return False
        return True

    def release(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *a):
        self.release()
