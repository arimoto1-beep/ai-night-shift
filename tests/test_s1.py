import contextlib
import hashlib
import io
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from ai_night_shift import cli, fsutil, gitx
from ai_night_shift.fsutil import SimulatedCrash, StoreError
from ai_night_shift.inbox import Inbox
from ai_night_shift.secrets import scan


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        self.box = Inbox(self.data)
        fsutil.FAULT = None
        self.addCleanup(setattr, fsutil, "FAULT", None)

    def run_cli(self, *argv, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        env = {"ANS_DATA": str(self.data)}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if stdin is not None:
                with mock.patch("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin))):
                    rc = cli.main(list(argv))
            else:
                rc = cli.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def text_files(self):
        return sorted((self.data / "inbox").glob("*.txt"))


class AddTests(Base):
    def test_exact_bytes_and_meta(self):
        raw = "思いつき\r\n二行目 \x00 バイナリ風".encode("utf-8")
        m = self.box.add(raw)
        self.assertEqual((self.data / "inbox" / f"{m['id']}.txt").read_bytes(), raw)
        self.assertEqual(m["sha256"], sha(raw))
        self.assertTrue(self.box.verify(m["id"]))

    def test_empty_rejected_nothing_written(self):
        with self.assertRaises(StoreError):
            self.box.add(b"  \n ")
        self.assertEqual(self.text_files(), [])

    def test_duplicate_is_marked_not_rejected(self):
        a = self.box.add(b"same")
        b = self.box.add(b"same")
        self.assertEqual(b["dup_of"], a["id"])
        self.assertEqual(len(self.text_files()), 2)

    def test_secret_is_flagged_but_saved(self):
        m = self.box.add(b"api_key = abcdefgh12345678")
        self.assertIn("credential_assignment", m["secret_suspect"])
        self.assertEqual(len(self.text_files()), 1)
        self.assertNotIn(b"abcdefgh12345678", (self.data / "events" / "events.jsonl").read_bytes())

    def test_scan_kinds(self):
        self.assertIn("private_key", scan("-----BEGIN RSA PRIVATE KEY-----"))
        self.assertIn("aws_access_key", scan("AKIAABCDEFGHIJKLMNOP"))
        self.assertEqual(scan("普通の要望です"), [])

    def test_events_have_no_body(self):
        self.box.add("ひみつの本文".encode())
        self.assertNotIn("ひみつの本文".encode(), (self.data / "events" / "events.jsonl").read_bytes())

    def test_unique_ids_under_threads(self):
        ids, errs = [], []

        def work(i):
            try:
                ids.append(Inbox(self.data).add(f"要望{i}".encode())["id"])
            except Exception as e:  # noqa
                errs.append(e)
        ts = [threading.Thread(target=work, args=(i,)) for i in range(20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errs, [])
        self.assertEqual(len(set(ids)), 20)
        self.assertEqual(len(self.text_files()), 20)

    def test_unknown_meta_fields_are_ignored(self):
        m = self.box.add(b"x")
        p = self.data / "inbox" / f"{m['id']}.meta.json"
        d = fsutil.read_json(p)
        d["future_field"] = {"a": 1}
        fsutil.write_json_atomic(p, d)
        rc, out, _ = self.run_cli("list")
        self.assertEqual(rc, 0)
        self.assertIn(m["id"], out)

    def test_replace_retry_on_permission_error(self):
        calls = {"n": 0}
        real = os.replace

        def flaky(a, b):
            calls["n"] += 1
            if calls["n"] < 3:
                raise PermissionError
            return real(a, b)
        with mock.patch("os.replace", flaky):
            self.box.add(b"retry")
        self.assertEqual(len(self.text_files()), 1)

    def test_replace_permanent_failure_keeps_part_for_doctor(self):
        real = os.replace

        def bad(a, b):
            if str(b).endswith(".txt"):
                raise PermissionError
            return real(a, b)
        with mock.patch("os.replace", bad), mock.patch("time.sleep"):
            with self.assertRaises(StoreError):
                self.box.add("失われない".encode())
        rep, problems = self.box.doctor()
        self.assertEqual(problems, 0)
        self.assertEqual([p.read_bytes() for p in self.text_files()], ["失われない".encode()])


class FaultInjection(Base):
    def crash_at(self, point, raw):
        fsutil.FAULT = point
        with self.assertRaises(SimulatedCrash):
            self.box.add(raw)
        fsutil.FAULT = None

    def test_crash_before_rename_original_recoverable(self):
        raw = "改名前に落ちた".encode()
        self.crash_at("add:after_part", raw)
        self.assertEqual(self.text_files(), [])
        rep, problems = self.box.doctor()
        self.assertEqual(problems, 0)
        self.assertEqual([p.read_bytes() for p in self.text_files()], [raw])
        m = self.box.all_meta()[0]
        self.assertTrue(m["possibly_incomplete"])

    def test_crash_after_text_before_meta(self):
        raw = b"meta-less"
        self.crash_at("add:after_txt", raw)
        rep, problems = self.box.doctor()
        self.assertEqual(problems, 0)
        self.assertEqual(self.box.all_meta()[0]["sha256"], sha(raw))

    def test_crash_after_meta_before_event(self):
        self.crash_at("add:after_meta", b"no-event")
        rep, _ = self.box.doctor()
        self.assertTrue(any("記録に無い登録" in r for r in rep))
        self.assertEqual([e["event"] for e in fsutil.read_events(self.data)], ["reconciled"])

    def test_doctor_is_idempotent(self):
        self.crash_at("add:after_txt", b"x")
        self.box.doctor()
        rep, problems = self.box.doctor()
        self.assertEqual((rep, problems), ([], 0))

    def test_crash_during_amend_after_text(self):
        m = self.box.add(b"old")
        fsutil.FAULT = "amend:after_txt"
        with self.assertRaises(SimulatedCrash):
            self.box.amend(m["id"], b"new")
        fsutil.FAULT = None
        # 本文は新しい版、メタは古いハッシュ：検出され、前の版は history に残っている
        rep, problems = self.box.doctor()
        self.assertEqual(problems, 1)
        self.assertEqual((self.data / "history" / m["id"] / "rev1.txt").read_bytes(), b"old")

    def test_crash_during_delete_after_tombstone(self):
        m = self.box.add(b"secret")
        fsutil.FAULT = "delete:after_tomb"
        with self.assertRaises(SimulatedCrash):
            self.box.delete(m["id"])
        fsutil.FAULT = None
        self.box.doctor()
        self.assertEqual(self.text_files(), [])

    def test_tamper_detected_not_fixed(self):
        m = self.box.add(b"original")
        (self.data / "inbox" / f"{m['id']}.txt").write_bytes(b"changed")
        rep, problems = self.box.doctor()
        self.assertEqual(problems, 1)
        self.assertFalse(self.box.verify(m["id"]))
        self.assertEqual((self.data / "inbox" / f"{m['id']}.txt").read_bytes(), b"changed")


class HumanEdits(Base):
    def test_amend_keeps_previous(self):
        m = self.box.add(b"v1")
        m2 = self.box.amend(m["id"], b"v2", reason="誤字")
        self.assertEqual(m2["revision"], 2)
        self.assertEqual((self.data / "history" / m["id"] / "rev1.txt").read_bytes(), b"v1")
        self.assertTrue(self.box.verify(m["id"]))

    def test_redact_leaves_no_old_secret_anywhere(self):
        m = self.box.add(b"first")
        self.box.amend(m["id"], b"pw is hunter2-secret ok")
        self.box.redact(m["id"], ["hunter2-secret"])
        blob = b"".join(p.read_bytes() for p in self.data.rglob("*") if p.is_file())
        self.assertNotIn(b"hunter2-secret", blob)
        self.assertIn(b"[REDACTED]", (self.data / "inbox" / f"{m['id']}.txt").read_bytes())

    def test_redact_no_match_changes_nothing(self):
        m = self.box.add(b"abc")
        with self.assertRaises(StoreError):
            self.box.redact(m["id"], ["zzz"])
        self.assertEqual((self.data / "inbox" / f"{m['id']}.txt").read_bytes(), b"abc")

    def test_delete_leaves_tombstone(self):
        m = self.box.add(b"mistake")
        self.box.delete(m["id"], reason="誤登録")
        meta, text = self.box.get(m["id"])
        self.assertTrue(meta["deleted"])
        self.assertIsNone(text)
        self.assertEqual(meta["prev_sha256"], sha(b"mistake"))
        rc, out, _ = self.run_cli("list")
        self.assertNotIn(m["id"], out)
        rc, out, _ = self.run_cli("list", "--all")
        self.assertIn("削除済み", out)

    def test_events_record_operations(self):
        m = self.box.add(b"a")
        self.box.amend(m["id"], b"b")
        self.box.delete(m["id"])
        self.assertEqual([e["event"] for e in fsutil.read_events(self.data)], ["registered", "amended", "deleted"])


class CliTests(Base):
    def test_add_variants(self):
        rc, out, _ = self.run_cli("add", "引数から")
        self.assertEqual(rc, 0)
        rc, out, _ = self.run_cli("標準入力から", stdin=None) if False else (0, "", "")
        rc, out, _ = self.run_cli("add", stdin="標準入力から".encode())
        self.assertEqual(rc, 0)
        f = Path(self.tmp.name) / "f.txt"
        f.write_bytes("ファイルから".encode())
        rc, out, _ = self.run_cli("add", "--file", str(f))
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(p.read_bytes() for p in self.text_files()),
                         sorted(["引数から".encode(), "標準入力から".encode(), "ファイルから".encode()]))

    def test_bare_text_registers(self):
        rc, out, _ = self.run_cli("これは コマンドなしで登録")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.text_files()), 1)

    def test_mistyped_command_not_registered(self):
        rc, _, err = self.run_cli("lst")
        self.assertEqual(rc, 2)
        self.assertEqual(self.text_files(), [])

    def test_show_prefix_and_raw(self):
        m = self.box.add("本文です".encode())
        rc, out, _ = self.run_cli("show", m["id"][:10])
        self.assertIn("本文です", out)

    def test_ambiguous_prefix_is_error(self):
        self.box.add(b"a")
        self.box.add(b"b")
        rc, _, err = self.run_cli("show", "2026")
        self.assertEqual(rc, 2)

    def test_drop_import_keeps_original(self):
        drop = self.data / "drop"
        drop.mkdir(parents=True)
        (drop / "memo.md").write_bytes("置いたメモ".encode())
        rc, out, _ = self.run_cli("import")
        self.assertEqual(rc, 0)
        self.assertEqual([p.read_bytes() for p in self.text_files()], ["置いたメモ".encode()])
        self.assertEqual(len(list((drop / "imported").iterdir())), 1)
        self.assertEqual(list(drop.glob("*.md")), [])

    def test_lock_blocks_then_stale_reclaimed(self):
        self.data.mkdir(parents=True)
        lock = fsutil.Lock(self.data)
        lock.path.write_text('{"pid": 999999999, "ts": "x"}')
        rc, out, err = self.run_cli("list")  # 死んだプロセスのロックは回収される
        self.assertEqual(rc, 0)
        with fsutil.Lock(self.data):
            with self.assertRaises(StoreError):
                fsutil.Lock(self.data).acquire(timeout=0.2)

    def test_add_works_while_lock_held(self):
        self.data.mkdir(parents=True)
        with fsutil.Lock(self.data):
            rc, out, _ = self.run_cli("add", "実行中でも登録できる")
        self.assertEqual(rc, 0)


@unittest.skipUnless(subprocess.run(["git", "--version"], capture_output=True).returncode == 0, "git なし")
class InitTests(Base):
    def make_repo(self):
        repo = Path(self.tmp.name) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        return repo

    def test_init_appends_once_and_keeps_existing(self):
        repo = self.make_repo()
        ex = repo / ".git" / "info" / "exclude"
        ex.write_text("# 既存\n*.log", encoding="utf-8")  # 末尾改行なし
        (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
        data = repo / "ai_night_shift" / "data"
        l1, t1 = gitx.init_exclude(data)
        l2, t2 = gitx.init_exclude(data)
        text = ex.read_text(encoding="utf-8")
        self.assertIn("# 既存\n*.log\n", text)
        self.assertEqual(text.count("/ai_night_shift/data/"), 1)
        self.assertEqual((repo / ".gitignore").read_text(encoding="utf-8"), "build/\n")
        self.assertIn("変更なし", l2[0])

    def test_data_is_actually_ignored(self):
        repo = self.make_repo()
        data = repo / "ai_night_shift" / "data"
        data.mkdir(parents=True)
        (data / "x.txt").write_text("x")
        gitx.init_exclude(data)
        r = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "")

    def test_tracked_files_reported_not_changed(self):
        repo = self.make_repo()
        data = repo / "ai_night_shift" / "data"
        data.mkdir(parents=True)
        (data / "t.txt").write_text("t")
        subprocess.run(["git", "-C", str(repo), "add", "-f", "."], check=True)
        lines, tracked = gitx.init_exclude(data)
        self.assertEqual(len(tracked), 1)
        self.assertTrue(any("要確認" in l for l in lines))

    def test_no_repo_changes_nothing(self):
        d = Path(self.tmp.name) / "plain" / "data"
        d.mkdir(parents=True)
        lines, tracked = gitx.init_exclude(d)
        self.assertIn("何も変更していません", lines[0])


if __name__ == "__main__":
    unittest.main()
