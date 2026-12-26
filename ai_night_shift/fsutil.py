"""原子的な書き込み、ロック、追記専用イベント記録、障害注入の点。"""
import json
import os
import time
import uuid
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
    """追記専用 JSONL。1行を1回の書き込みで追記する。本文の値は記録しない。
    追記は、短い追記ロックの中で行う（Windows では、ロックなしの同時の追記で行が失われるため）。"""
    d = Path(data_dir) / "events"
    d.mkdir(parents=True, exist_ok=True)
    rec = {"ts": iso(utc_now()), "event": event, **fields}
    line = (json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    append_line(data_dir, d / "events.jsonl", line)


def append_line(data_dir, path, line):
    """1 行を追記する（追記ロックの中で、1 回の書き込み）。台帳と出来事の記録が使う。"""
    with hold(data_dir, APPEND_LOCK, timeout=APPEND_TIMEOUT):
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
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


def proc_start(pid):
    """プロセスの開始時刻（比較用の整数）。取れなければ None。プロセス番号の使い回しを見分けるために使う。"""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, int(pid))
            if not h:
                return None
            try:
                c, e, kt, ut = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
                if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                    return None
                return (c.dwHighDateTime << 32) | c.dwLowDateTime
            finally:
                k.CloseHandle(h)
        with open(f"/proc/{int(pid)}/stat", "rb") as f:
            return int(f.read().rsplit(b")", 1)[1].split()[19])
    except Exception:  # noqa
        return None


def owner_alive(info):
    """記録（{"pid", "start"}）の持ち主のプロセスが、いまも生きているか。番号が同じでも、開始時刻が違えば別のプロセス（生きていない）。"""
    try:
        pid = int(info.get("pid", 0))
    except (TypeError, ValueError, AttributeError):
        return False
    if not pid or not pid_alive(pid):
        return False
    want = info.get("start")
    if want is None:
        return True
    got = proc_start(pid)
    return got is None or got == want


def create_exclusive(path, data):
    """中身ごと、排他的に作る（すでにあれば FileExistsError）。作っている途中の空のファイルを、ほかのプロセスに見せない。"""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        if os.name == "nt":
            try:
                os.rename(tmp, path)          # Windows：すでにあれば失敗する（上書きしない）
            except PermissionError:
                raise FileExistsError(str(path))     # 消している途中・ほかのプロセスが開いている：取り合いとして扱う
        else:
            os.link(tmp, path)                # すでにあれば失敗する
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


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


APPEND_LOCK = "append.lock"       # 台帳・出来事の記録への追記と、上限の「数える＋書く」を守る短いロック（全体のロックとは別。順序は 全体 → 追記）
APPEND_TIMEOUT = 60.0
REACQUIRE_TIMEOUT = 600.0         # AI の応答を待つ間に手放した全体のロックを、取り直すまでの待ち


class Lock:
    """排他的作成のロックファイル。古いロックはプロセスの生存を確認して回収する。
    取り合いの中でも異常終了しない：取るとき・放すときの PermissionError（Windows で、ほかのプロセスがロックファイルを開いている・
    消している瞬間に起きる）は、取り合いとして扱ってやり直す。"""

    def __init__(self, data_dir, name="lock"):
        self.path = Path(data_dir) / name

    def acquire(self, timeout=5.0):
        end = time.time() + timeout
        body = json.dumps({"pid": os.getpid(), "start": proc_start(os.getpid()), "ts": iso(utc_now())}).encode()
        while True:
            try:
                create_exclusive(self.path, body)
                return self
            except FileExistsError:
                if self.reclaim_if_stale():
                    continue
                if time.time() >= end:
                    raise StoreError("他の AI夜勤の操作が実行中です（ロック）。少し待ってやり直してください")
                time.sleep(0.02)

    def reclaim_if_stale(self):
        info = None
        for i in range(2):
            try:
                info = json.loads(self.path.read_text(encoding="utf-8"))
                break
            except FileNotFoundError:
                return True                     # もう放されている
            except PermissionError:
                return False                    # 消している途中・開いている途中：持ち主がいるものとして待つ
            except (OSError, ValueError):
                if i == 0:
                    time.sleep(0.1)             # 書きかけ（以前の形のロック）の可能性があるので、短く待ってからもう一度見る
        if isinstance(info, dict) and owner_alive(info):
            return False
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            return False
        return True

    def release(self):
        for i in range(400):
            try:
                self.path.unlink()
                return
            except FileNotFoundError:
                return
            except PermissionError:             # 待っている側が、ちょうど読んでいる：少し待ってやり直す
                time.sleep(0.005)
        raise StoreError(f"ロックを放せませんでした: {self.path}")

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *a):
        self.release()


_HELD = {}      # このプロセスが持っているロック：{ロックファイルの場所: [Lock, 深さ]}


class hold:
    """ロックを持つ（同じプロセスの中では、入れ子にできる）。すでに持っていれば、深さを数えるだけ。"""

    def __init__(self, data_dir, name="lock", timeout=5.0):
        self.data, self.name, self.timeout = Path(data_dir), name, timeout
        self.key = os.path.normcase(os.path.abspath(str(self.data / name)))

    def __enter__(self):
        h = _HELD.get(self.key)
        if h:
            h[1] += 1
            return self
        self.data.mkdir(parents=True, exist_ok=True)
        _HELD[self.key] = [Lock(self.data, self.name).acquire(timeout=self.timeout), 1]
        return self

    def __exit__(self, *a):
        h = _HELD.get(self.key)
        if not h:
            return
        h[1] -= 1
        if h[1] <= 0:
            del _HELD[self.key]
            h[0].release()


def holding(data_dir, name="lock"):
    return os.path.normcase(os.path.abspath(str(Path(data_dir) / name))) in _HELD


class yield_held:
    """このプロセスが全体のロックを持っていれば、その間だけ手放す（AI の応答を待つ間、ほかの操作を止めないため）。
    出るときに取り直す。持っていなければ、何もしない。"""

    def __init__(self, data_dir, name="lock"):
        self.data, self.name = Path(data_dir), name
        self.key = os.path.normcase(os.path.abspath(str(self.data / name)))
        self.h = None

    def __enter__(self):
        self.h = _HELD.get(self.key)
        if self.h:
            self.h[0].release()
        return self

    def __exit__(self, *a):
        if self.h:
            self.h[0].acquire(timeout=REACQUIRE_TIMEOUT)


def claim_number(data_dir, prefix, used):
    """番号を、排他的作成で取る（一覧の最大＋1 を、同時に 2 つの操作が取らないように）。used：すでに使われている番号の一覧。
    取った印は <データの場所>/ids/ に残る。同じプロセスが前に取って使わなかった番号は、取り直す。ほかのプロセスが取った番号は、使われていなくても飛ばす。"""
    d = Path(data_dir) / "ids"
    d.mkdir(parents=True, exist_ok=True)
    used = set(used)
    n = max(used) + 1 if used else 1
    me = {"pid": os.getpid(), "start": proc_start(os.getpid())}
    body = json.dumps(me).encode()
    while True:
        p = d / f"{prefix}{n:03d}"
        try:
            create_exclusive(p, body)
            return n
        except FileExistsError:
            try:
                info = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                info = None
            if isinstance(info, dict) and info.get("pid") == me["pid"] and info.get("start") == me["start"]:
                return n                          # このプロセスが前に取って、使わなかった番号
            n += 1
