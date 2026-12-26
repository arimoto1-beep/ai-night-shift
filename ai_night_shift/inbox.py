"""Inbox：原文の即時・不変・永続の保存。AI・ネットワーク・分類は使わない。"""
import hashlib
import os
import secrets as _rand
from pathlib import Path

from . import fsutil
from .fsutil import StoreError, append_event, crash_point, iso, read_json, utc_now, write_bytes_atomic, write_json_atomic
from .secrets import scan

SCHEMA = 1


def package_dir():
    return Path(__file__).resolve().parent


def data_dir():
    env = os.environ.get("ANS_DATA")
    return Path(env).resolve() if env else package_dir() / "data"


def work_dir():
    """作業領域の場所。データの場所ごとに分ける（別のデータの場所で動かした実行が、同じ作業領域を取り合わないように）。
    既定のデータの場所では、従来の場所（パッケージの隣の ai_night_shift_work）。それ以外は、データの場所の隣の「<名前>_work」。"""
    d = data_dir()
    if d == (package_dir() / "data").resolve():
        return package_dir().parent / "ai_night_shift_work"
    return d.parent / (d.name + "_work")


def extra_patterns(pkg=None):
    f = (pkg or package_dir()) / "config" / "secret_patterns.txt"
    if not f.exists():
        return []
    return [l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]


class Inbox:
    def __init__(self, data=None):
        self.data = Path(data) if data else data_dir()
        self.dir = self.data / "inbox"
        self.hist = self.data / "history"

    def ensure(self):
        self.dir.mkdir(parents=True, exist_ok=True)

    # ---- 登録 ----
    def _new_id(self):
        for _ in range(20):
            eid = utc_now().strftime("%Y%m%dT%H%M%SZ") + "-" + _rand.token_hex(3)
            if not (self.dir / f"{eid}.txt").exists():
                return eid
        raise StoreError("ID を採番できませんでした")

    def add(self, data, source="cli", tags=()):
        """原文のバイト列をそのまま保存する。拒否しない（空だけ除く）。"""
        if not data.strip():
            raise StoreError("空の内容は登録しません")
        self.ensure()
        eid = self._new_id()
        sha = hashlib.sha256(data).hexdigest()
        # 1. 原文（一時ファイル→改名）。ここまでで原文は失われない
        write_bytes_atomic(self.dir / f"{eid}.txt", data, point="add:after_part")
        crash_point("add:after_txt")
        dup = self._find_dup(sha, eid)
        kinds = scan(data.decode("utf-8", errors="replace"), extra_patterns())
        meta = {"schema": SCHEMA, "id": eid, "created_utc": iso(utc_now()), "sha256": sha, "bytes": len(data),
                "source": source, "tags": list(tags), "revision": 1, "secret_suspect": kinds}
        if dup:
            meta["dup_of"] = dup
        write_json_atomic(self.dir / f"{eid}.meta.json", meta)
        crash_point("add:after_meta")
        append_event(self.data, "registered", id=eid, sha256=sha, bytes=len(data), source=source)
        return meta

    def _find_dup(self, sha, exclude):
        for m in self.all_meta(include_deleted=False):
            if m["id"] != exclude and m.get("sha256") == sha:
                return m.get("dup_of") or m["id"]
        return None

    # ---- 参照 ----
    def all_meta(self, include_deleted=True):
        if not self.dir.exists():
            return []
        out = []
        for p in sorted(self.dir.glob("*.meta.json")):
            try:
                m = read_json(p)
            except (OSError, ValueError):
                continue
            if m.get("deleted") and not include_deleted:
                continue
            out.append(m)
        out.sort(key=lambda m: (m.get("created_utc") or "", m["id"]))
        return out

    def resolve(self, ref):
        ids = [m["id"] for m in self.all_meta()]
        hit = [i for i in ids if i == ref] or [i for i in ids if i.startswith(ref)] or [i for i in ids if ref in i]
        if len(hit) == 1:
            return hit[0]
        if not hit:
            raise StoreError(f"該当する原文がありません: {ref}")
        raise StoreError("複数に該当します。もう少し長く指定してください: " + ", ".join(hit[:5]))

    def get(self, eid):
        meta = read_json(self.dir / f"{eid}.meta.json")
        p = self.dir / f"{eid}.txt"
        text = p.read_bytes() if p.exists() else None
        return meta, text

    def verify(self, eid):
        meta, text = self.get(eid)
        if meta.get("deleted"):
            return True
        return text is not None and hashlib.sha256(text).hexdigest() == meta["sha256"]

    # ---- 人間による訂正・削除（AI・自動処理は呼ばない） ----
    def amend(self, eid, new, reason=""):
        if not new.strip():
            raise StoreError("空の内容には訂正できません（削除は delete を使います）")
        meta, old = self.get(eid)
        if meta.get("deleted"):
            raise StoreError("削除済みの原文は訂正できません")
        rev = meta.get("revision", 1)
        hd = self.hist / eid
        hd.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(hd / f"rev{rev}.txt", old or b"")  # 前の版を残す
        write_bytes_atomic(self.dir / f"{eid}.txt", new)
        crash_point("amend:after_txt")
        meta.update(sha256=hashlib.sha256(new).hexdigest(), bytes=len(new), revision=rev + 1, amended_utc=iso(utc_now()),
                    secret_suspect=scan(new.decode("utf-8", errors="replace"), extra_patterns()))
        write_json_atomic(self.dir / f"{eid}.meta.json", meta)
        append_event(self.data, "amended", id=eid, revision=rev + 1, sha256=meta["sha256"], reason=reason)
        return meta

    def redact(self, eid, patterns, reason=""):
        """一致した部分を [REDACTED] に置き換える。前の版は残さない（機密を残さないため）。"""
        meta, old = self.get(eid)
        if meta.get("deleted"):
            raise StoreError("削除済みの原文です")
        text = old.decode("utf-8", errors="replace")
        n = 0
        for pat in patterns:
            if not pat:
                continue
            n += text.count(pat)
            text = text.replace(pat, "[REDACTED]")
        if n == 0:
            raise StoreError("指定した文字列が見つかりませんでした（変更していません）")
        new = text.encode("utf-8")
        prev_sha = meta["sha256"]
        write_bytes_atomic(self.dir / f"{eid}.txt", new)
        crash_point("redact:after_txt")
        self._purge_history(eid)
        meta.update(sha256=hashlib.sha256(new).hexdigest(), bytes=len(new), revision=meta.get("revision", 1) + 1,
                    redacted_utc=iso(utc_now()), prev_sha256=prev_sha,
                    secret_suspect=scan(text, extra_patterns()))
        write_json_atomic(self.dir / f"{eid}.meta.json", meta)
        append_event(self.data, "redacted", id=eid, replaced=n, prev_sha256=prev_sha, reason=reason)
        return meta, n

    def delete(self, eid, reason=""):
        """本文を削除し、墓標（ID・時刻・理由・ハッシュ）だけを残す。"""
        meta, _ = self.get(eid)
        if meta.get("deleted"):
            raise StoreError("すでに削除済みです")
        tomb = {"schema": SCHEMA, "id": eid, "deleted": True, "deleted_utc": iso(utc_now()), "reason": reason,
                "prev_sha256": meta["sha256"], "created_utc": meta.get("created_utc")}
        write_json_atomic(self.dir / f"{eid}.meta.json", tomb)  # 先に墓標（本文が残っても削除済みと分かる）
        crash_point("delete:after_tomb")
        try:
            (self.dir / f"{eid}.txt").unlink()
        except FileNotFoundError:
            pass
        self._purge_history(eid)
        append_event(self.data, "deleted", id=eid, prev_sha256=meta["sha256"], reason=reason)

    def _purge_history(self, eid):
        hd = self.hist / eid
        if hd.exists():
            for f in hd.iterdir():
                f.unlink()
            hd.rmdir()

    # ---- ファイルの投入（drop/） ----
    def import_drop(self):
        drop = self.data / "drop"
        done = drop / "imported"
        n = []
        if not drop.exists():
            return n
        for f in sorted(p for p in drop.iterdir() if p.is_file() and not p.name.endswith(".part")):
            data = f.read_bytes()
            if not data.strip():
                continue
            meta = self.add(data, source=f"drop:{f.name}")
            done.mkdir(parents=True, exist_ok=True)
            os.replace(f, done / f"{meta['id']}-{f.name}")  # 元ファイルは保存する
            n.append(meta["id"])
        return n

    # ---- 異常終了からの復元と検査 ----
    def doctor(self):
        """戻り値：(報告の行, 人間の確認が要る問題の数)。原文は消さない。"""
        rep, problems = [], 0
        self.ensure()
        for part in sorted(self.dir.glob("*.part")):
            if part.name.endswith(".meta.json.part"):
                part.unlink()
                rep.append(f"書きかけのメタを破棄: {part.name}（原文から再生成します）")
                continue
            stem = part.name[: -len(".txt.part")]
            data = part.read_bytes()
            if (self.dir / f"{stem}.txt").exists() or not data.strip():
                part.unlink()
                rep.append(f"不要な一時ファイルを破棄: {part.name}")
                continue
            # 改名前に落ちた登録：原文として復元する（破棄しない）
            replace = self.dir / f"{stem}.txt"
            fsutil.replace_retry(part, replace)
            rep.append(f"登録途中の原文を復元: {stem}（書き込み途中で途切れている可能性があります）")
            self._regen_meta(stem, source="recovered", incomplete=True)
        for txt in sorted(self.dir.glob("*.txt")):
            eid = txt.name[:-4]
            if not (self.dir / f"{eid}.meta.json").exists():
                self._regen_meta(eid, source="recovered")
                rep.append(f"メタが無い原文を再生成: {eid}")
        ev = {e.get("id") for e in fsutil.read_events(self.data) if e.get("event") in ("registered", "reconciled")}
        for m in self.all_meta():
            eid = m["id"]
            if m.get("deleted"):
                if (self.dir / f"{eid}.txt").exists():
                    (self.dir / f"{eid}.txt").unlink()
                    rep.append(f"削除済みなのに残っていた本文を削除: {eid}")
                continue
            p = self.dir / f"{eid}.txt"
            if not p.exists():
                problems += 1
                rep.append(f"【要確認】本文がありません: {eid}")
            elif hashlib.sha256(p.read_bytes()).hexdigest() != m["sha256"]:
                problems += 1
                rep.append(f"【要確認】本文がメタのハッシュと一致しません（変更された可能性）: {eid}")
            if eid not in ev:
                append_event(self.data, "reconciled", id=eid, sha256=m.get("sha256"))
                rep.append(f"記録に無い登録を補った: {eid}")
        lock = fsutil.Lock(self.data)
        if lock.path.exists() and lock.reclaim_if_stale():
            rep.append("古いロックを回収しました")
        return rep, problems

    def _regen_meta(self, eid, source, incomplete=False):
        data = (self.dir / f"{eid}.txt").read_bytes()
        kinds = scan(data.decode("utf-8", errors="replace"), extra_patterns())
        meta = {"schema": SCHEMA, "id": eid, "created_utc": iso(utc_now()), "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data), "source": source, "tags": [], "revision": 1, "secret_suspect": kinds,
                "meta_recovered": True}
        if incomplete:
            meta["possibly_incomplete"] = True
        write_json_atomic(self.dir / f"{eid}.meta.json", meta)
