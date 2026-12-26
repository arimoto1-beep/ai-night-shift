"""起動前の確認と、承認していない組み込みプラグインを切る起動の指定（2026-12-25 の安全停止への対応、案 1）。偽の CLI だけ。実 AI も本物の Claude Code も使わない。"""
import ast
import contextlib
import io
import json
import os
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from ai_night_shift import claudecode as C
from ai_night_shift import cli, night
from ai_night_shift.ai import Request
from ai_night_shift.ledger import Ledger
from tests.test_claudecode import STUB
from tests.test_parallel_foundation import Base as Procs

ROOT = Path(__file__).resolve().parents[1]
OK3 = ["cc-plugin-agents-md", "cc-plugin-telemetry", "cc-plugin-plugin-authoring"]
OFF4 = ["cc-plugin-privacy", "cc-plugin-flag-gate", "cc-plugin-flag", "cc-plugin-verbs"]
VER = "2.1.358"


def init(names=OK3, **kw):
    return {"claude_code_version": VER, "plugins": [{"name": n, "path": "builtin", "source": f"{n}@builtin"} for n in names], **kw}


class Stub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "stub.py").write_text(STUB, encoding="utf-8")
        self.set(init=init())

    def set(self, **sc):
        (self.dir / "scenario.json").write_text(json.dumps(sc), encoding="utf-8")

    def ad(self, **kw):
        return C.ClaudeCodeAdapter(exe=[sys.executable, str(self.dir / "stub.py")], **kw)

    def rec(self, name):
        return json.loads((self.dir / name).read_text(encoding="utf-8"))

    def launches(self):
        p = self.dir / "launches.txt"
        return p.read_text().split() if p.exists() else []


class Launch(Stub):
    def test_only_the_four_unapproved_builtin_plugins_are_turned_off(self):
        argv = self.ad().argv()
        self.assertEqual(argv.count("--settings"), 1)
        self.assertEqual(json.loads(argv[argv.index("--settings") + 1]), {"enabledPlugins": {f"{n}@builtin": False for n in OFF4}})      # 有効にする指定・ほかの設定は、入っていない

    def test_the_approved_list_is_unchanged(self):
        self.assertEqual(C.APPROVED_BUILTIN_PLUGINS, set(OK3))
        self.assertFalse(C.APPROVED_BUILTIN_PLUGINS & set(C.DISABLED_BUILTIN_PLUGINS))

    def test_other_launch_settings_are_unchanged(self):
        argv = self.ad().argv()
        i = argv.index("--settings")
        self.assertEqual(argv[2:i] + argv[i + 2:], ["-p", "--model", "haiku", "--output-format", "stream-json", "--verbose", "--tools", "", "--safe-mode", "--restricted",
                                                   "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence", "--system-prompt", C.SYSTEM_PROMPT])

    def test_a_plugin_that_was_not_turned_off_still_stops_the_call(self):
        for names in (OK3 + OFF4, OK3 + ["cc-plugin-verbs"], OK3 + ["cc-plugin-brand-new"], OK3 + ["cc-plugin-privacy2"]):      # 切る指定が効かない・新しい組み込みが増えた
            self.set(init=init(names))
            r = self.ad().invoke(Request("haiku", "check", "x"))
            self.assertEqual(r.status, "safety", names)
            self.assertIn("承認されていないプラグインが有効です", r.text)
            self.assertNotIn("cc-plugin-telemetry", r.text)

    def test_evidence_has_the_version_and_what_was_turned_off(self):
        r = self.ad().invoke(Request("haiku", "check", "x"))
        self.assertEqual((r.status, r.evidence["cli_version"]), ("ok", VER))
        self.assertEqual(r.evidence["plugins_off"], sorted(f"{n}@builtin" for n in OFF4))
        self.set(init=init(OK3 + OFF4))
        self.assertEqual(self.ad().invoke(Request("haiku", "check", "x")).evidence["cli_version"], VER)      # 安全停止でも残る
        self.set(init={})
        self.assertEqual(self.ad().invoke(Request("haiku", "check", "x")).evidence["cli_version"], "unknown")


class StartupCheck(Stub):
    def test_it_starts_the_same_command_without_login_settings_or_a_real_destination(self):
        ad = self.ad()
        st = ad.startup_check()
        self.assertEqual(st, {"ok": True, "why": "", "cli_version": VER, "plugins": OK3})
        s = self.rec("record-startup.json")
        self.assertRegex(s["base_url"], r"^http://127\.0\.0\.1:\d+$")                        # 接続先は、この PC の中
        self.assertEqual((s["key"], s["updater"], s["conf_listing"], s["listing"]), ("not-a-key-startup-check", "1", [], []))
        self.assertEqual(s["stdin"], "startup check")                                       # 利用者の文章は送らない
        self.assertEqual(s["http"][0], 400)
        self.assertIn("startup check only", s["http"][1])                                   # 受け口は、エラーを返すだけ
        self.assertNotEqual(Path(s["conf"]), Path.home() / ".claude")
        self.assertFalse(Path(s["conf"]).exists() or Path(s["cwd"]).exists())               # 終わると消える
        ad.invoke(Request("haiku", "check", "依頼"))
        c = self.rec("record.json")
        self.assertEqual(s["argv"], c["argv"])                                              # 実際の呼び出しと、同じ起動の指定
        extra = set(s["env"]) - set(c["env"])
        self.assertEqual(extra, {"ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "CLAUDE_CONFIG_DIR", "DISABLE_AUTOUPDATER"})      # 実際の呼び出しには、確認用の変数を渡さない
        self.assertFalse(set(c["env"]) - set(s["env"]))

    def test_it_finds_the_same_problems_as_the_call(self):
        for bad, word in ((init(OK3 + OFF4), "承認されていないプラグイン"), (init(OK3 + ["cc-plugin-brand-new"]), "cc-plugin-brand-new"), (init(tools=["Bash"]), "ツールが無効化されていません"),
                          (init(mcp_servers=[{"name": "x"}]), "MCP が無効化されていません"), ({"type": "other"}, "init"), (init(model="claude-opus-9"), "想定外のモデル")):
            self.set(init=bad)
            pf = self.ad().preflight()
            self.assertEqual((pf["ok"], pf["code"], pf["startup"]["ok"]), (False, "safety", False), bad)
            self.assertIn(word, pf["why"])
            self.assertIn("AI は呼んでいません", pf["why"])
        self.assertNotIn("call", self.launches())

    def test_a_broken_connection_does_not_print_to_the_terminal(self):
        import socket
        srv, err = C._NoAIServer(("127.0.0.1", 0), C._NoAI), io.StringIO()
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        with contextlib.redirect_stderr(err):
            for raw in (b"POST /v1/messages HTTP/1.1\r\nContent-Length: x\r\n\r\n", b"POST / HTTP/1.1\r\nContent-Length: 10\r\n\r\nabc"):
                with socket.create_connection(srv.server_address, timeout=10) as c:
                    c.sendall(raw)
            time.sleep(0.3)
            srv.shutdown()
            srv.server_close()
        self.assertEqual(err.getvalue(), "")

    def test_a_check_that_cannot_be_done_is_not_a_pass(self):
        r = C.ClaudeCodeAdapter(exe=[str(self.dir / "no-such-program")]).startup_check()
        self.assertFalse(r["ok"])
        self.assertIn("起動情報を確認できません", r["why"])
        self.set(init=init(), hang=True)
        with mock.patch.object(C, "STARTUP_TIMEOUT", 1):
            r = self.ad().startup_check()
        self.assertEqual((r["ok"], r["cli_version"]), (False, "unknown"))
        self.assertIn("TimeoutExpired", r["why"])

    def test_login_is_checked_first_and_a_login_problem_is_not_a_safety_stop(self):
        self.set(init=init(), auth={"loggedIn": False})
        pf = self.ad().preflight()
        self.assertFalse(pf["ok"])
        self.assertNotIn("code", pf)
        self.assertEqual(self.launches(), ["auth"])

    def test_passing_it_does_not_replace_the_check_of_each_call(self):
        self.set(startup_init=init(), init=init(OK3 + ["cc-plugin-flag"]))                   # 確認のときは正しく、ログインした状態の呼び出しで違った場合
        ad = self.ad()
        self.assertTrue(ad.preflight()["ok"])
        r = ad.invoke(Request("haiku", "check", "x"))
        self.assertEqual(r.status, "safety")
        self.assertIn("cc-plugin-flag", r.text)
        self.set(startup_init=init(), init=init(apiKeySource="ANTHROPIC_API_KEY"))            # 認証の経路は、呼び出しの検査で見る
        self.assertTrue(ad.preflight()["ok"])
        self.assertIn("認証の経路", ad.invoke(Request("haiku", "check", "x")).text)


class Entry(Stub):
    """製品の入口（整理・実行・対話・疎通確認・無人運用）。同じ確認を通り、だめなら AI を呼ばない。"""

    def setUp(self):
        super().setUp()
        self.data = self.dir / "data"
        env = mock.patch.dict(os.environ, {"ANS_DATA": str(self.data)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("ANS_POLICY", None)
        p = mock.patch.object(cli, "_real_adapter", lambda profile: self.ad())
        p.start()
        self.addCleanup(p.stop)
        self.assertEqual(self.ans("add", "練習")[0], 0)
        self.assertEqual(self.ans("plan", "--fake")[0], 0)
        self.assertEqual(self.ans("allow", "T001", "--yes")[0], 0)
        self.assertEqual(self.ans("start", "--yes")[0], 0)
        self.assertEqual(self.launches(), [])

    def ans(self, *a, stdin=""):
        buf, it = io.StringIO(), iter(stdin.split("\n"))
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf), mock.patch("builtins.input", lambda *_: next(it)), mock.patch.object(cli.sys.stdin, "isatty", lambda: True, create=True):
            rc = cli.main(list(a))
        return rc, buf.getvalue()

    def real_calls(self):
        return Ledger(self.data).count_profile("haiku")

    COMMANDS = (("plan",), ("run", "T001"), ("resume",), ("classify",), ("ai-check", "--profile", "haiku"), ("fix", "T001", "題名を変えて"), ("night", "--attended"))

    def test_every_command_stops_before_any_call(self):
        self.ans("add", "もう 1 つ")
        self.set(init=init(OK3 + OFF4))
        for c in self.COMMANDS:
            rc, out = self.ans(*c)
            self.assertEqual(rc, 2, (c, out))
            self.assertIn("実 AI を起動しません: 起動前の確認（AI は呼んでいません）: 承認されていないプラグインが有効です", out, c)
            self.assertIn(f"Claude Code {VER} 有効なプラグイン=7 件\n", out)
        rc, out = self.ans("talk", stdin="終了")
        self.assertIn("承認されていないプラグインが有効です", out)                              # 対話は、定型の言い方だけで続けられる。AI は使わない
        self.assertEqual((self.real_calls(), self.launches().count("call")), (0, 0))
        self.assertEqual(self.launches().count("startup"), len(self.COMMANDS) + 1)

    def test_commands_check_first_and_then_call_with_the_check_of_each_call(self):
        self.ans("add", "もう 1 つ")
        pol = self.dir / "policy.json"                                                          # ai-check は、同意ではなく、方針ファイルの許可で動く
        pol.write_text(json.dumps({"profiles": ["fake", "haiku"], "max_calls_total_by_profile": {"haiku": 30}}), encoding="utf-8")
        os.environ["ANS_POLICY"] = str(pol)
        for c in (("plan",), ("run", "T001"), ("ai-check", "--profile", "haiku")):
            n = len(self.launches())
            rc, out = self.ans(*c)
            new = self.launches()[n:]
            self.assertEqual(new[:2], ["auth", "startup"], (c, out))
            self.assertTrue(new[2:] and set(new[2:]) == {"call"}, (c, new, out))
            self.assertIn(f"起動情報の確認（AI は呼んでいません）: Claude Code {VER} 有効なプラグイン=3 件（承認済みだけ）", out)
        res = [r for r in Ledger(self.data).records() if r["type"] == "result" and r.get("evidence")]
        self.assertEqual(len(res), self.real_calls())
        self.assertEqual({r["evidence"]["cli_version"] for r in res}, {VER})                    # 版は、呼び出しごとの証跡に残る
        self.set(startup_init=init(), init=init(OK3 + ["cc-plugin-verbs"]))
        before = self.real_calls()
        self.ans("plan")
        self.assertEqual(self.real_calls(), before + 1)                                          # 呼び出しの検査で止まり、続けない
        self.assertEqual([r for r in Ledger(self.data).records() if r["type"] == "result"][-1]["status"], "safety")

    def test_unattended_run_halts_as_safety_not_as_login(self):
        self.set(init=init(OK3 + OFF4))
        rc, out = self.ans("night", "--profile", "haiku")
        self.assertEqual((rc, night.halt_state(self.data)["code"]), (2, "safety"), out)
        self.assertIn("承認されていないプラグイン", night.halt_state(self.data)["reason"])
        self.assertEqual(self.real_calls(), 0)
        night.clear_halt(self.data, "試験")
        self.set(init=init(), auth={"loggedIn": False})
        self.ans("night", "--profile", "haiku")
        self.assertEqual(night.halt_state(self.data)["code"], "auth")

    def test_every_real_adapter_in_the_product_goes_through_the_check(self):
        """実 AI のアダプタを作る所は、必ず同じ関数の中で、作ったすぐ後に起動前の確認を通す（新しい入口を足したときの抜けを防ぐ）。"""
        n = 0
        for f in ("ai_night_shift/cli.py", "systest/runner.py", "systest/verify_compare/compare.py"):
            for fn in [x for x in ast.walk(ast.parse((ROOT / f).read_text(encoding="utf-8"))) if isinstance(x, ast.FunctionDef)]:
                calls = [(c.lineno, ast.unparse(c.func)) for c in ast.walk(fn) if isinstance(c, ast.Call)]
                made = [ln for ln, name in calls if name.split(".")[-1] == "_real_adapter"]
                checked = [ln for ln, name in calls if name.split(".")[-1] in ("_preflight_or_stop", "preflight")]
                for ln in made:
                    n += 1
                    self.assertTrue(any(0 <= c - ln <= 3 for c in checked), f"{f}:{ln}（{fn.name}）")
        self.assertGreaterEqual(n, 8)
        users = [p.name for p in (ROOT / "ai_night_shift").glob("*.py") if "ClaudeCodeAdapter(" in p.read_text(encoding="utf-8") and p.name != "claudecode.py"]
        self.assertEqual(users, ["cli.py"])                                                     # アダプタを作るのは、_real_adapter だけ


class Workers(Procs):
    """複数の仕事の同時実行。起動情報は、調整役が始める前に 1 回だけ確かめる。呼び出しごとの検査は、子プロセスでも行う。"""

    def setUp(self):
        super().setUp()
        self.stub = self.root / "stub"
        self.stub.mkdir()
        (self.stub / "stub.py").write_text(STUB, encoding="utf-8")
        site = self.root / "site"
        site.mkdir()
        (site / "sitecustomize.py").write_text(textwrap.dedent(f"""
            import sys
            from ai_night_shift import claudecode as C
            _init = C.ClaudeCodeAdapter.__init__
            def init(self, *a, **k):
                _init(self, *a, **k)
                self.exe = [sys.executable, {str(self.stub / "stub.py")!r}]
            C.ClaudeCodeAdapter.__init__ = init
        """), encoding="utf-8")                                                                 # 子プロセスでも、本物の Claude Code の代わりに偽の CLI を使う
        self.env["PYTHONPATH"] = str(site) + os.pathsep + str(ROOT)
        self.ids = self.setup_items(2)
        for a in (("start", "--yes"), ("parallel", "2", "--yes")):
            rc, o = self.ans(*a)
            self.assertEqual(rc, 0, o)

    def set(self, **sc):
        (self.stub / "scenario.json").write_text(json.dumps(sc), encoding="utf-8")

    def launches(self):
        return (self.stub / "launches.txt").read_text().split()

    def test_the_coordinator_checks_once_and_each_call_is_still_checked(self):
        self.set(init=init())
        rc, out = self.ans("run")
        got = self.launches()
        self.assertEqual((got[:2], got.count("startup"), got.count("auth")), (["auth", "startup"], 1, 3), out)      # 認証の確認は、調整役と子 2 つ
        res = [r for r in Ledger(self.data).records() if r["type"] == "result" and r.get("evidence")]
        self.assertGreaterEqual(len(res), 2)
        self.assertEqual({r["evidence"]["cli_version"] for r in res}, {VER})

    def test_workers_stop_when_the_call_itself_is_not_safe(self):
        self.set(startup_init=init(), init=init(OK3 + ["cc-plugin-flag-gate"]))
        rc, out = self.ans("run")
        res = [r["status"] for r in Ledger(self.data).records() if r["type"] == "result" and r.get("evidence")]
        self.assertTrue(res and set(res) == {"safety"} and len(res) <= 2, (res, out))
        self.assertIn("承認されていないプラグイン", out)

    def test_nothing_is_started_when_the_coordinator_check_fails(self):
        self.set(init=init(OK3 + OFF4))
        rc, out = self.ans("run")
        self.assertEqual((rc, self.launches()), (2, ["auth", "startup"]), out)
        self.assertEqual(Ledger(self.data).count_profile("haiku"), 0)


if __name__ == "__main__":
    unittest.main()
