"""N-4：コードの成果物の取り出し・同一性の確認・確認結果の登録支援。Fake と機械検査。AI夜勤はコードを実行しない。"""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai_night_shift import cli, deliver
from ai_night_shift.fsutil import StoreError
from ai_night_shift.review import Reviser, Versions
from tests.test_e1 import APP, TEST, code
from tests.test_n1 import N1Base


class N4Base(N1Base):
    def setUp(self):
        super().setUp()
        self.dest_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.dest_tmp.cleanup)
        self.dest = os.path.join(self.dest_tmp.name, "proj")
        self.produce()
        self.rv = self.reviser()
        self.rv._load("T003")                                                    # 第1版の取り込み

    def vfiles(self):
        return Versions(self.data).get("T003", 1)["files"]


class Export(N4Base):
    def test_export_writes_identical_files_without_running_anything(self):
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("実行してはいけない")), mock.patch.object(subprocess, "Popen", side_effect=AssertionError("実行してはいけない")):
            r = self.rv.export("T003", self.dest)
        self.assertEqual((sorted(r["new"]), r["same"], r["version"]), (["calc.py", "test_calc.py"], [], 1))
        for k, v in self.vfiles().items():
            self.assertEqual(Path(self.dest, k).read_bytes(), v.encode("utf-8"))
        self.assertEqual(self.fenv.runs, [])
        self.assertTrue(self.rv.verify_export("T003")["ok"])                     # dest を省くと直近の取り出し先
        self.assertEqual(Versions(self.data).state("T003")["exports"][-1]["files"], deliver.__dict__["W"].manifest_of(self.vfiles()))

    def test_reexport_same_is_ok_but_different_is_refused_and_nothing_written(self):
        self.rv.export("T003", self.dest)
        self.assertEqual(self.rv.export("T003", self.dest)["same"].__len__(), 2)       # 同じ内容なら何もしない
        Path(self.dest, "calc.py").write_text("人間が手で直した\n", encoding="utf-8")
        with self.assertRaises(StoreError) as cm:
            self.rv.export("T003", self.dest)
        self.assertIn("上書きしません", str(cm.exception))
        self.assertEqual(Path(self.dest, "calc.py").read_text(encoding="utf-8"), "人間が手で直した\n")

    def test_conflict_prevents_writing_other_new_files(self):
        os.makedirs(self.dest)
        Path(self.dest, "test_calc.py").write_text("別の内容", encoding="utf-8")
        with self.assertRaises(StoreError):
            self.rv.export("T003", self.dest)
        self.assertFalse(Path(self.dest, "calc.py").exists())                    # 1つでも衝突すれば、何も書かない

    def test_forbidden_destinations(self):
        from ai_night_shift.inbox import package_dir
        for bad in (str(self.data / "x"), str(package_dir() / "x"), str(package_dir().parent / "ai_night_shift_work" / "x")):
            with self.assertRaises(StoreError, msg=bad):
                self.rv.export("T003", bad)
        with self.assertRaises(StoreError):
            self.rv.export("T003", os.path.join(self.dest_tmp.name, ".git", "x"))

    def test_bad_paths_are_rejected(self):
        for bad in ("../x.py", "/abs.py", "a\\b.py", "C:/x.py", ".git/config", ".env"):
            with self.assertRaises(StoreError, msg=bad):
                deliver.plan({bad: "x"}, self.dest)
        self.assertFalse(os.path.exists(self.dest))

    def test_text_deliverable_and_secret_are_refused(self):
        p = self.data / "artifacts" / "T003" / "v001.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        d["files"]["calc.py"] += "\ntoken = 'abcdefghijklmnop'\n"
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(StoreError):
            self.rv.export("T003", self.dest)
        self.assertFalse(os.path.exists(self.dest))
        d["files"] = None
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(StoreError):
            self.rv.export("T003", self.dest)


class Verify(N4Base):
    def test_detects_modified_and_missing(self):
        self.rv.export("T003", self.dest)
        Path(self.dest, "calc.py").write_text("x\n", encoding="utf-8")
        os.remove(Path(self.dest, "test_calc.py"))
        r = self.rv.verify_export("T003")
        self.assertEqual((r["ok"], r["modified"], r["missing"]), (False, ["calc.py"], ["test_calc.py"]))

    def test_no_export_is_an_error(self):
        with self.assertRaises(StoreError):
            self.rv.verify_export("T003")

    def test_extra_files_in_target_project_do_not_matter(self):
        self.rv.export("T003", self.dest)
        Path(self.dest, "README.md").write_text("対象 PJ の別のファイル", encoding="utf-8")
        self.assertTrue(self.rv.verify_export("T003")["ok"])


class Confirm(N4Base):
    def test_confirm_checks_export_identity_and_records_evidence(self):
        self.rv.export("T003", self.dest)
        ev = os.path.join(self.dest_tmp.name, "result.txt")
        Path(ev).write_bytes("OK: 6 tests passed\n".encode("utf-8"))
        rec = self.rv.confirm("T003", "pass", "手元で実行", evidence=ev)
        self.assertEqual(rec["export"]["state"], "identical")
        self.assertEqual((rec["evidence"]["name"], rec["evidence"]["bytes"], rec["evidence"]["excerpt"]), ("result.txt", 19, "OK: 6 tests passed\n"))
        self.assertEqual(len(rec["evidence"]["sha256"]), 64)
        self.assertFalse(rec["machine_verified"])
        self.assertTrue(self.rv.adopt("T003")["adopted"])                       # 既存の採用条件は同じ（人間の合格の記録）

    def test_pass_refused_when_files_differ_but_fail_is_recorded(self):
        self.rv.export("T003", self.dest)
        Path(self.dest, "calc.py").write_text("手で直した\n", encoding="utf-8")
        with self.assertRaises(StoreError) as cm:
            self.rv.confirm("T003", "pass")
        self.assertIn("異なります", str(cm.exception))
        self.assertEqual(Versions(self.data).state("T003")["human_checks"], [])
        rec = self.rv.confirm("T003", "fail", "動かない")
        self.assertEqual((rec["export"]["state"], rec["export"]["modified"]), ("different", ["calc.py"]))

    def test_confirm_with_explicit_dest_for_hand_copied_files(self):
        os.makedirs(self.dest)
        for k, v in self.vfiles().items():
            Path(self.dest, k).write_text(v, encoding="utf-8", newline="")
        rec = self.rv.confirm("T003", "pass", dest=self.dest)
        self.assertEqual(rec["export"]["state"], "identical")

    def test_no_export_means_identity_not_checked(self):
        rec = self.rv.confirm("T003", "pass")
        self.assertEqual(rec["export"]["state"], "none")

    def test_evidence_with_secret_keeps_only_the_hash(self):
        ev = os.path.join(self.dest_tmp.name, "r.txt")
        Path(ev).write_text("password = abcdefghijkl\n", encoding="utf-8")
        rec = self.rv.confirm("T003", "pass", evidence=ev)
        self.assertIsNone(rec["evidence"]["excerpt"])
        self.assertEqual(len(rec["evidence"]["sha256"]), 64)
        with self.assertRaises(StoreError):
            self.rv.confirm("T003", "pass", evidence=os.path.join(self.dest_tmp.name, "ない.txt"))

    def test_human_check_is_tied_to_the_version_with_export(self):
        self.rv.export("T003", self.dest)
        self.rv.confirm("T003", "pass")
        st = Versions(self.data).state("T003")
        self.assertEqual([e["version"] for e in st["exports"]], [1])
        self.assertEqual(st["human_checks"][-1]["version"], 1)


class MultipleDests(N4Base):
    def test_check_without_dest_covers_all_and_confirm_needs_dest(self):
        d2 = os.path.join(self.dest_tmp.name, "proj2")
        self.rv.export("T003", self.dest)
        self.rv.export("T003", d2)
        self.assertEqual(self.rv.export_dests("T003"), [str(Path(d2).resolve()), str(Path(self.dest).resolve())])
        Path(self.dest, "calc.py").write_text("x", encoding="utf-8")            # 古い方の取り出し先だけを変えた
        with self.assertRaises(StoreError) as cm:
            self.rv.confirm("T003", "pass")                                     # どちらを確かめたか分からないので、場所の指定が要る
        self.assertIn("--dest", str(cm.exception))
        self.assertTrue(self.rv.confirm("T003", "pass", dest=d2)["export"]["state"] == "identical")
        self.assertEqual(self.rv.confirm("T003", "fail", dest=self.dest)["export"]["state"], "different")


class CliSmoke(N4Base):
    def run_cli(self, *argv):
        buf, old = io.StringIO(), os.environ.get("ANS_DATA")
        os.environ["ANS_DATA"] = str(self.data)
        try:
            with contextlib.redirect_stdout(buf):
                rc = cli.main(list(argv))
        finally:
            os.environ.pop("ANS_DATA") if old is None else os.environ.__setitem__("ANS_DATA", old)
        return rc, buf.getvalue()

    def test_flow(self):
        rc, out = self.run_cli("result", "T003")
        self.assertIn("取り出し: まだ", out)
        rc, out = self.run_cli("export", "T003", self.dest)
        self.assertEqual(rc, 0)
        self.assertIn("実行しません", out)
        self.assertIn("ans confirm", out)
        self.assertEqual(self.run_cli("export", "T003", "--check")[0], 0)
        rc, out = self.run_cli("export", "T003", self.dest)
        self.assertIn("すでに同じ内容で入っています", out)
        Path(self.dest, "calc.py").write_text("x", encoding="utf-8")
        rc, out = self.run_cli("export", "T003", "--check")
        self.assertEqual(rc, 1)
        self.assertIn("内容が違う", out)
        Path(self.dest, "calc.py").write_text(self.vfiles()["calc.py"], encoding="utf-8", newline="")
        ev = os.path.join(self.dest_tmp.name, "r.txt")
        Path(ev).write_text("OK", encoding="utf-8")
        rc, out = self.run_cli("confirm", "T003", "pass", "確認した", "--evidence", ev)
        self.assertEqual(rc, 0)
        self.assertIn("版と同一であることを確かめました", out)
        self.assertIn("r.txt", out)
        rc, out = self.run_cli("result", "T003")
        self.assertIn(self.dest.replace("\\", "/").split("/")[-1], out.replace("\\", "/"))

    def test_export_requires_dest(self):
        self.assertEqual(self.run_cli("export", "T003")[0], 2)


if __name__ == "__main__":
    unittest.main()
