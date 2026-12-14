"""HD-4 の最終確認：no_exec で実際に必要な能力の、機械的に確かめられる範囲（AI を呼ばない）。

1) 起動時のツール制限の確認の証跡（安全性の判断に必要な事実だけ。認証情報・本文・場所を含まない）が台帳に残る。
2) 作業領域の保護：no_exec で実際に使う書き込み経路（Guard の検証 → apply_changes）が、実際の OS（この環境）で、
   管理領域・作業領域の外・秘匿ファイル・OS が別の名前として扱う名前に書けない。
   ※ OS による隔離や、任意のコードを安全に実行できることの確認ではない（AI夜勤は生成コードを実行しない）。
"""
import ast
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

from ai_night_shift import workspace as w
from ai_night_shift.ai import Request, Result
from ai_night_shift.claudecode import ClaudeCodeAdapter
from ai_night_shift.env import NoExecEnv
from ai_night_shift.ledger import Ledger

from tests.test_claudecode import STUB

PKG = Path(__file__).resolve().parent.parent / "ai_night_shift"


class Evidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "stub.py").write_text(STUB, encoding="utf-8")

    def call(self, sc):
        (self.dir / "scenario.json").write_text(json.dumps(sc), encoding="utf-8")
        a = ClaudeCodeAdapter(exe=[sys.executable, str(self.dir / "stub.py")])
        return a.invoke(Request("haiku", "check", "疎通確認です"))

    def test_ok_evidence_has_needed_facts_and_no_secrets(self):
        r = self.call({"init": {"cwd": "C:/Users/someone/secret", "session_id": "SESSION-123", "apiKey": "sk-ant-SECRETKEY",
                                "email": "a@example.com", "slash_commands": ["a", "b"], "plugins": [{"name": "cc-plugin-agents-md", "path": "builtin", "source": "cc-plugin-agents-md@builtin", "token": "TOK"}]}})
        self.assertEqual(r.status, "ok")
        ev = r.evidence
        self.assertEqual((ev["tools_enabled"], ev["mcp_servers"], ev["tools_flag_empty"], ev["init_seen"]), ([], [], True, True))
        self.assertEqual((ev["api_key_source"], ev["tool_use"], ev["stray_files"], ev["slash_commands"]), ("none", [], 0, 2))
        self.assertEqual(ev["plugins"], [{"name": "cc-plugin-agents-md", "source": "cc-plugin-agents-md@builtin", "path": "builtin"}])
        text = json.dumps(ev, ensure_ascii=False)
        for secret in ("SECRETKEY", "SESSION-123", "a@example.com", "TOK", "someone", "システム"):
            self.assertNotIn(secret, text)
        self.assertNotIn("あなたは", text)           # システムプロンプトの本文は含めない

    def test_unsafe_start_keeps_evidence_of_why(self):
        r = self.call({"init": {"tools": ["Bash"]}})
        self.assertEqual(r.status, "safety")
        self.assertEqual(r.evidence["tools_enabled"], ["Bash"])

    def test_no_init_means_not_confirmed_and_recorded_as_such(self):
        r = self.call({"init": {"type": "other", "subtype": "x"}})        # init として認識されない出力
        self.assertEqual(r.status, "safety")
        self.assertFalse(r.evidence["init_seen"])

    def test_ledger_stores_evidence_only_when_given(self):
        led = Ledger(self.dir / "d")
        c1 = led.intent("haiku", "check", 3, "r")
        led.result(c1, "ok", {}, "m", evidence={"tools_enabled": []})
        c2 = led.intent("fake", "check", 3, "r")
        led.result(c2, "ok", {}, "fake")
        rs = {r["call_id"]: r for r in led.records() if r["type"] == "result"}
        self.assertEqual(rs[c1]["evidence"], {"tools_enabled": []})
        self.assertNotIn("evidence", rs[c2])               # 証跡がない呼び出しに、確認したとは書かない

    def test_organizer_writes_evidence_into_ledger(self):
        from ai_night_shift.ai import FakeAdapter
        from ai_night_shift.backlog import Backlog
        from ai_night_shift.inbox import Inbox
        from ai_night_shift.ledger import DEFAULT_POLICY
        from ai_night_shift.organize import Organizer
        data = self.dir / "d2"
        pol = dict(DEFAULT_POLICY)
        o = Organizer(Inbox(data), Backlog(data), Ledger(data), pol, FakeAdapter([Result("ok", "{}", model="m", evidence={"tools_enabled": [], "init_seen": True})]), run_id="r1")
        o.call("check", "x", {})
        res = [r for r in Ledger(data).records() if r["type"] == "result"]
        self.assertEqual(res[0]["evidence"], {"tools_enabled": [], "init_seen": True})


class WorkspaceGuard(unittest.TestCase):
    """実際の OS の上で、no_exec の書き込み経路（validate_changes → apply_changes）を確かめる。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / "work"
        self.work.mkdir()

    def write(self, path, existing=()):
        ch = w.validate_changes([{"path": path, "content": "x\n"}], {e: "" for e in existing})
        w.apply_changes(self.work, ch)

    def files(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.work).replace(os.sep, "/") for d, _, fs in os.walk(self.work) for f in fs)

    def test_ordinary_paths_are_written_inside_work(self):
        self.write("a.txt")
        self.write("src/b.py")
        self.write("日本語.txt")
        self.assertEqual(self.files(), ["a.txt", "src/b.py", "日本語.txt"])

    def test_bad_paths_write_nothing_anywhere(self):
        bad = ["../x", "a/../../x", "/abs", "C:x", "C:/x", "\\\\?\\C:\\x", "a\\b", "a:ads", "a//b", "",
               # 管理領域・ツール設定（大文字小文字・OS の別名を含む）
               ".git/config", ".GIT/config", "src/.Git/h", "ai_night_shift/x.py", "Ai_Night_Shift/x.py", ".claude/s.json", ".Claude/s.json",
               ".git./config", ".git /config", "GIT~1/x", "AI_NIG~1/x.py",
               # OS の予約名・末尾のドットや空白・制御文字
               "NUL", "con.txt", "aux/x.txt", "sub/COM1.txt", "LPT9", "a.txt.", "a\x01b",
               # 秘匿ファイル
               ".env", ".ENV", ".env.local", "id_rsa", "ID_RSA", "k.pem", "creds/credentials.json", ".mcp.json", ".MCP.JSON"]
        for p in bad:
            with self.subTest(path=p), self.assertRaises(w.ChangeRejected):
                self.write(p)
        self.assertEqual(self.files(), [])
        self.assertEqual(sorted(os.listdir(self.root)), ["work"])                  # 作業領域の外にも何も作られていない

    def test_case_only_difference_from_existing_is_refused(self):
        self.write("a.txt")
        with self.assertRaises(w.ChangeRejected):
            self.write("A.TXT", existing=["a.txt"])

    def test_link_pointing_outside_or_into_excluded_is_refused(self):
        outside = self.root / "outside"
        outside.mkdir()
        link = self.work / "lnk"
        try:
            if os.name == "nt":
                import subprocess
                r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True)   # 管理者権限不要のジャンクション
                if r.returncode != 0:
                    self.skipTest("ジャンクションを作れない環境")
            else:
                os.symlink(outside, link, target_is_directory=True)
        except OSError:
            self.skipTest("リンクを作れない環境")
        with self.assertRaises(w.ChangeRejected):
            self.write("lnk/pwned.txt")
        self.assertEqual(os.listdir(outside), [])
        # 作業領域の内側の除外場所へのリンク
        git = self.work / ".git"
        git.mkdir()
        link2 = self.work / "gl"
        try:
            if os.name == "nt":
                import subprocess
                subprocess.run(["cmd", "/c", "mklink", "/J", str(link2), str(git)], capture_output=True)
            else:
                os.symlink(git, link2, target_is_directory=True)
        except OSError:
            self.skipTest("リンクを作れない環境")
        if link2.exists():
            with self.assertRaises(w.ChangeRejected):
                self.write("gl/config")
            self.assertEqual(os.listdir(git), [])

    def test_all_or_nothing(self):
        ch = [{"path": "ok.txt", "content": "x\n"}, {"path": ".GIT/c", "content": "x\n"}]
        with self.assertRaises(w.ChangeRejected):
            w.validate_changes(ch, {})
        self.assertEqual(self.files(), [])


class NoExecStructure(unittest.TestCase):
    """no_exec の構造：生成コード・提案コマンドを実行する経路がない。書き込みは Guard を通る。"""

    def test_noexec_env_does_not_execute(self):
        self.assertFalse(NoExecEnv.executes)

    def test_subprocess_is_used_only_by_known_modules(self):
        allowed = {"claudecode.py", "gitx.py", "probes.py", "sandbox.py", "survey.py"}
        users = set()
        for f in PKG.glob("*.py"):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for n in ast.walk(tree):
                if (isinstance(n, ast.Import) and any(a.name == "subprocess" for a in n.names)) or (isinstance(n, ast.ImportFrom) and n.module == "subprocess"):
                    users.add(f.name)
        self.assertEqual(users - allowed, set())
        # 生成コードの実行に使いうる入口（sandbox・probes）を、no_exec の経路（run.py・code.py・env.py・cli.py）から使っていない
        for name in ("run.py", "code.py", "env.py", "cli.py", "review.py", "deliver.py"):
            src = (PKG / name).read_text(encoding="utf-8")
            self.assertNotRegex(src, r"^\s*(from|import)\s+.*\b(sandbox|probes)\b", f"{name}")
            self.assertNotIn("subprocess", src, name)

    def test_work_area_writes_go_through_guard(self):
        """AI の変更を作業領域に書く経路（apply_changes）の呼び出し元は、必ず validate_changes を通している。
        保存した版から作業領域を作り直す経路（apply_changes_new）は、env.py の 1 か所だけ（apply_changes のパス検査は共通）。"""
        for f in PKG.glob("*.py"):
            src = f.read_text(encoding="utf-8")
            if f.name == "workspace.py":
                continue
            if re.search(r"\bapply_changes\(", src):
                self.assertIn("validate_changes", src, f"{f.name}: apply_changes を validate_changes なしで使っている")
            if "apply_changes_new(" in src:
                self.assertEqual(f.name, "env.py")


if __name__ == "__main__":
    unittest.main()
