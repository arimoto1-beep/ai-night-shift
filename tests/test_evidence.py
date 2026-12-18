"""試験の証跡の保全の道具（systest.evidence）。読むだけであること・照合・機密の検出。"""
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from systest import evidence as ev


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ans-ev-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.src = self.root / "trial"
        (self.src / "a" / "b").mkdir(parents=True)
        (self.src / "summary.md").write_text("# まとめ\n", encoding="utf-8")
        (self.src / "a" / "b" / "ledger.jsonl").write_text('{"type": "intent"}\n', encoding="utf-8")
        (self.src / "a" / "bin.dat").write_bytes(b"\xff\xfe\x00")

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = ev.main(list(argv))
        return rc, out.getvalue()

    def state(self):
        return {p.relative_to(self.src).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns) for p in self.src.rglob("*") if p.is_file()}


class Manifest(Base):
    def test_manifest_is_written_outside_and_the_folder_is_untouched(self):
        before = self.state()
        m = self.root / "out" / "m.json"
        rc, out = self.run_main("manifest", str(self.src), "--out", str(m))
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.state(), before)                       # 中身も更新時刻も変わらない
        man = json.loads(m.read_text(encoding="utf-8"))
        self.assertEqual([e["path"] for e in man["entries"]], ["a/b/ledger.jsonl", "a/bin.dat", "summary.md"])
        self.assertEqual((man["files"], man["bytes"]), (3, sum(len(b) for b, _ in before.values())))
        self.assertNotIn("まとめ", m.read_text(encoding="utf-8"))    # 中身は持たない
        self.assertEqual(self.run_main("verify", str(self.src), str(m))[0], 0)

    def test_refuses_to_write_inside_the_folder_or_overwrite(self):
        self.assertEqual(self.run_main("manifest", str(self.src), "--out", str(self.src / "m.json"))[0], 2)
        self.assertEqual(self.run_main("manifest", str(self.src), "--out", str(self.src / "a" / "m.json"))[0], 2)
        self.assertFalse(list(self.src.rglob("m.json")))
        m = self.root / "m.json"
        self.assertEqual(self.run_main("manifest", str(self.src), "--out", str(m))[0], 0)
        self.assertEqual(self.run_main("manifest", str(self.src), "--out", str(m))[0], 2)
        self.assertEqual(self.run_main("manifest", str(self.root / "none"), "--out", str(self.root / "n.json"))[0], 2)

    def test_verify_detects_changed_missing_and_extra_files_and_checks_a_copy(self):
        m = self.root / "m.json"
        self.run_main("manifest", str(self.src), "--out", str(m))
        copy = self.root / "copy"
        shutil.copytree(self.src, copy)
        self.assertEqual(self.run_main("verify", str(copy), str(m))[0], 0)      # 写しが、原本と同じ内容
        (copy / "summary.md").write_text("# まとめ（直した）\n", encoding="utf-8")
        (copy / "a" / "bin.dat").unlink()
        (copy / "new.txt").write_text("x", encoding="utf-8")
        rc, out = self.run_main("verify", str(copy), str(m))
        self.assertEqual(rc, 1)
        for line in ("内容が変わった: summary.md", "なくなった: a/bin.dat", "一覧にない（増えた）: new.txt"):
            self.assertIn(line, out)
        self.assertEqual(self.run_main("verify", str(self.src), str(m))[0], 0)  # 原本は、そのまま
        self.assertEqual(self.run_main("verify", str(self.src), str(self.src / "summary.md"))[0], 2)

    def test_same_content_gives_the_same_manifest(self):
        copy = self.root / "other-name"
        shutil.copytree(self.src, copy)
        a, b = ev.manifest(self.src), ev.manifest(copy)
        self.assertEqual((a["entries"], a["sha256_of_list"]), (b["entries"], b["sha256_of_list"]))


class Scan(Base):
    def test_scan_reports_kinds_without_changing_anything(self):
        (self.src / "run_output.txt").write_text("認証の確認: 方式=claude.ai プラン=pro\n結果: D:\\work\\x\\summary.md\n連絡先 someone@example.com\n", encoding="utf-8")
        before = self.state()
        rc, out = self.run_main("scan", str(self.src))
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.state(), before)
        self.assertIn("機密の疑い（製品の機密検査）: 0 ファイル", out)
        self.assertIn("メールアドレス: 1 ファイル・1 箇所", out)
        self.assertIn("絶対の場所: 1 ファイル", out)
        self.assertIn("認証の方式・契約のプラン: 1 ファイル・2 箇所", out)
        self.assertIn("文字として読めないファイル（調べていません）: 1 件", out)
        self.assertIn("機密がない保証ではありません", out)
        self.assertNotIn("someone@example.com", out)                 # 見つけた文字列は表示しない

    def test_secret_is_flagged_and_not_printed(self):
        key = "sk-ant-" + "a1B2c3D4" * 6
        (self.src / "leak.txt").write_text(f"ANTHROPIC_API_KEY={key}\n", encoding="utf-8")
        rc, out = self.run_main("scan", str(self.src))
        self.assertEqual(rc, 1, out)
        self.assertIn("leak.txt", out)
        self.assertNotIn(key, out)


if __name__ == "__main__":
    unittest.main()


class Copy(Base):
    def setUp(self):
        super().setUp()
        self.m = self.root / "m.json"
        self.run_main("manifest", str(self.src), "--out", str(self.m))
        self.keep = self.root / "keep"

    def test_copy_verifies_source_and_copy_and_leaves_the_original(self):
        before = self.state()
        rc, out = self.run_main("copy", str(self.src), str(self.keep), str(self.m))
        self.assertEqual(rc, 0, out)
        for line in ("① 原本の照合: 一致（3 ファイル）", "③ 写しの照合: 一致（3 ファイル）", "④ 原本の照合（写しの後）: 一致（原本は変わっていません）"):
            self.assertIn(line, out)
        self.assertEqual(self.state(), before)                                    # 原本は、内容も時刻も、そのまま
        self.assertEqual(self.run_main("verify", str(self.keep / "trial"), str(self.m))[0], 0)

    def test_copy_never_overwrites_or_writes_inside_the_original(self):
        self.run_main("copy", str(self.src), str(self.keep), str(self.m))
        (self.keep / "trial" / "summary.md").write_text("別の内容\n", encoding="utf-8")
        rc, out = self.run_main("copy", str(self.src), str(self.keep), str(self.m))
        self.assertEqual(rc, 2)
        self.assertIn("上書きしません", out)
        self.assertEqual((self.keep / "trial" / "summary.md").read_text(encoding="utf-8"), "別の内容\n")
        before = self.state()
        for dest in (self.src, self.src / "a"):
            self.assertEqual(self.run_main("copy", str(self.src), str(dest), str(self.m))[0], 2)
        self.assertEqual(self.state(), before)

    def test_copy_is_not_made_when_the_original_differs_from_the_manifest(self):
        (self.src / "summary.md").write_text("# まとめ（変わった）\n", encoding="utf-8")
        rc, out = self.run_main("copy", str(self.src), str(self.keep), str(self.m))
        self.assertEqual(rc, 1)
        self.assertIn("写しは作っていません", out)
        self.assertFalse(self.keep.exists())
