import json
import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from ai_night_shift.ai import Request
from ai_night_shift.claudecode import ClaudeCodeAdapter, billing_signs, child_env

STUB = textwrap.dedent('''
    import json, os, sys
    here = os.path.dirname(os.path.abspath(__file__))
    sc = json.load(open(os.path.join(here, "scenario.json")))
    startup = "CLAUDE_CONFIG_DIR" in os.environ                  # 起動前の確認（AI を呼ばない）の起動。実際の呼び出しでは、この変数を渡さない
    open(os.path.join(here, "launches.txt"), "a").write("auth\\n" if sys.argv[1:2] == ["auth"] else "startup\\n" if startup else "call\\n")
    if sys.argv[1:2] == ["auth"]:
        print(json.dumps(sc.get("auth", {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "pro", "email": "x@example.com"})))
        sys.exit(0)
    rec = {"argv": sys.argv[1:], "env": sorted(os.environ), "cwd": os.getcwd(), "stdin": sys.stdin.buffer.read().decode("utf-8"), "listing": os.listdir(".")}
    if startup:
        import http.client
        c = http.client.HTTPConnection(os.environ["ANTHROPIC_BASE_URL"].split("//")[1], timeout=20)
        c.request("POST", "/v1/messages", body=b"{}")
        r = c.getresponse()
        rec.update(http=[r.status, r.read().decode()], conf=os.environ["CLAUDE_CONFIG_DIR"], conf_listing=os.listdir(os.environ["CLAUDE_CONFIG_DIR"]),
                   base_url=os.environ["ANTHROPIC_BASE_URL"], key=os.environ["ANTHROPIC_API_KEY"], updater=os.environ.get("DISABLE_AUTOUPDATER"))
    json.dump(rec, open(os.path.join(here, "record-startup.json" if startup else "record.json"), "w"))
    if sc.get("write_file"):
        open("created.txt", "w").write("x")
    if sc.get("hang"):
        import time; time.sleep(30)
    init = {"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "model": "claude-haiku-x", "apiKeySource": "none"}
    init.update(sc.get("startup_init" if startup and "startup_init" in sc else "init", {}))
    if startup:
        init["apiKeySource"] = "ANTHROPIC_API_KEY"
    print(json.dumps(init))
    for t in sc.get("tool_use", []):
        print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": t}]}}))
    res = {"type": "result", "subtype": "success", "is_error": False, "result": sc.get("result", '{"ok": true}'),
           "usage": {"input_tokens": 12, "output_tokens": 3}, "total_cost_usd": 0.0012, "modelUsage": {sc.get("model", "claude-haiku-x"): {}}}
    res.update(sc.get("res", {}))
    print(json.dumps(res))
    sys.exit(sc.get("rc", 0))
''')


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "stub.py").write_text(STUB, encoding="utf-8")
        self.set({})

    def set(self, sc):
        (self.dir / "scenario.json").write_text(json.dumps(sc), encoding="utf-8")

    def ad(self, **kw):
        return ClaudeCodeAdapter(exe=[sys.executable, str(self.dir / "stub.py")], **kw)

    def call(self, **kw):
        a = self.ad(**kw)
        return a, a.invoke(Request("haiku", "check", "疎通確認です"))

    def record(self):
        return json.loads((self.dir / "record.json").read_text(encoding="utf-8"))

    def test_ok_path_and_arguments(self):
        a, r = self.call()
        self.assertEqual((r.status, r.text), ("ok", '{"ok": true}'))
        self.assertEqual(r.usage["input_tokens"], 12)
        self.assertEqual(r.model, "claude-haiku-x")
        rec = self.record()
        argv = rec["argv"]
        for flag in ("-p", "--safe-mode", "--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence", "--verbose"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--tools") + 1], "")                      # ツールは空
        self.assertEqual(argv[argv.index("--model") + 1], "haiku")
        self.assertNotIn("--bare", argv)
        self.assertEqual(rec["stdin"], "疎通確認です")                              # 指示文は標準入力
        self.assertEqual(rec["listing"], [])                                        # 作業フォルダは空
        self.assertFalse(Path(rec["cwd"]).exists())                                 # 終了後は消える
        self.assertNotIn(str(Path(__file__).resolve().parent.parent), rec["cwd"])   # リポジトリの外

    def test_env_is_allow_list_only(self):
        fake = {"PATH": "p", "SYSTEMROOT": "r", "USERPROFILE": "u", "ANTHROPIC_API_KEY": "k", "ANTHROPIC_AUTH_TOKEN": "t",
                "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_OAUTH_TOKEN": "o", "AWS_BEARER_TOKEN_BEDROCK": "b", "RANDOM": "z"}
        self.assertEqual(sorted(child_env(fake)), ["PATH", "SYSTEMROOT", "USERPROFILE"])
        self.assertEqual(billing_signs(fake), ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "AWS_BEARER_TOKEN_BEDROCK", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK"])
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-secret", "CLAUDE_CODE_SESSION_ID": "s"}):
            self.call()
        env = self.record()["env"]
        self.assertFalse(any(k.startswith(("ANTHROPIC", "CLAUDE")) for k in env))

    def test_tools_not_disabled_is_safety_stop(self):
        self.set({"init": {"tools": ["Bash", "Read"]}})
        a, r = self.call()
        self.assertEqual(r.status, "safety")
        self.assertIn("ツールが無効化されていません", r.text)

    def test_mcp_enabled_is_safety_stop(self):
        self.set({"init": {"mcp_servers": [{"name": "x"}]}})
        self.assertEqual(self.call()[1].status, "safety")

    def test_missing_init_cannot_confirm_disablement(self):
        self.set({"init": {"type": "other"}})
        a, r = self.call()
        self.assertEqual(r.status, "safety")
        self.assertIn("init", r.text)

    def test_approved_builtin_plugins_only(self):
        ok = [{"name": n, "path": "builtin", "source": f"{n}@builtin"} for n in ("cc-plugin-agents-md", "cc-plugin-telemetry", "cc-plugin-plugin-authoring")]
        self.set({"init": {"plugins": ok}})
        a, r = self.call()
        self.assertEqual(r.status, "ok")
        self.assertIn("未確認", r.note)
        self.assertIn("未確認", a.last["plugins_note"])
        for bad in ([*ok, {"name": "cc-plugin-new", "path": "builtin", "source": "cc-plugin-new@builtin"}],      # 想定外の builtin
                    [{"name": "cc-plugin-telemetry", "path": "C:/x", "source": "cc-plugin-telemetry@local"}],     # 名前だけ同じ
                    [{"name": "cc-plugin-telemetry", "path": "builtin", "source": "evil@builtin"}]):
            self.set({"init": {"plugins": bad}})
            r = self.call()[1]
            self.assertEqual(r.status, "safety")
            self.assertIn("承認されていないプラグイン", r.text)

    def test_unknown_key_source_is_safety_stop(self):
        self.set({"init": {"apiKeySource": "ANTHROPIC_API_KEY"}})
        r = self.call()[1]
        self.assertEqual(r.status, "safety")
        self.assertIn("認証の経路", r.text)

    def test_tool_use_trace_and_stray_files(self):
        self.set({"tool_use": ["Read"]})
        self.assertIn("ツールが使われました", self.call()[1].text)
        self.set({"write_file": True})
        r = self.call()[1]
        self.assertEqual(r.status, "safety")
        self.assertIn("created.txt", r.text)

    def test_wrong_model_is_safety_stop(self):
        self.set({"model": "claude-opus-9", "init": {"model": "claude-opus-9"}})
        r = self.call()[1]
        self.assertEqual(r.status, "safety")
        self.assertIn("想定外のモデル", r.text)

    def test_error_result_and_nonzero_exit(self):
        self.set({"res": {"is_error": True, "result": "Usage limit reached"}, "rc": 1})
        self.assertEqual(self.call()[1].status, "limit")
        self.set({"res": {"is_error": True, "result": "boom"}, "rc": 1})
        self.assertEqual(self.call()[1].status, "error")

    def test_timeout(self):
        self.set({"hang": True})
        a, r = self.call(timeout=1)
        self.assertEqual((r.status, r.stop_reason), ("error", "timeout"))

    def test_preflight_requires_subscription_auth_and_hides_identity(self):
        pf = self.ad().preflight()
        self.assertTrue(pf["ok"])
        self.assertNotIn("x@example.com", json.dumps(pf))
        self.set({"auth": {"loggedIn": True, "authMethod": "api_key", "apiProvider": "firstParty"}})
        self.assertFalse(self.ad().preflight()["ok"])
        self.set({"auth": {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "bedrock"}})
        self.assertFalse(self.ad().preflight()["ok"])

    def test_organizer_stops_on_safety_and_saves_nothing(self):
        from ai_night_shift.backlog import Backlog
        from ai_night_shift.inbox import Inbox
        from ai_night_shift.ledger import DEFAULT_POLICY, Ledger
        from ai_night_shift.organize import Organizer
        self.set({"init": {"tools": ["Bash"]}})
        data = self.dir / "data"
        box = Inbox(data)
        box.add("要望です".encode())
        pol = {**DEFAULT_POLICY, "profiles": ["haiku"], "max_calls_total_by_profile": {"haiku": 4}}
        o = Organizer(box, Backlog(data), Ledger(data), pol, self.ad(), profile="haiku")
        self.assertEqual(o.run(), [])
        self.assertTrue(any("安全停止" in r for r in o.report))
        self.assertEqual(Backlog(data).items(), [])
        led = Ledger(data).records()
        self.assertEqual([r["type"] for r in led], ["intent", "result"])
        self.assertEqual(led[1]["status"], "safety")

    def test_profile_total_cap_and_time_limit(self):
        from ai_night_shift.backlog import Backlog
        from ai_night_shift.inbox import Inbox
        from ai_night_shift.ledger import BudgetStop, DEFAULT_POLICY, Ledger
        from ai_night_shift.organize import Organizer
        data = self.dir / "d2"
        led = Ledger(data)
        for _ in range(4):
            led.intent("haiku", "x", 10, "r0")
        pol = {**DEFAULT_POLICY, "profiles": ["haiku"], "max_calls_total_by_profile": {"haiku": 4}}
        o = Organizer(Inbox(data), Backlog(data), led, pol, self.ad(), profile="haiku", run_id="r1")
        with self.assertRaises(BudgetStop):
            o.call("organize", "p", {})
        pol2 = {**pol, "max_calls_total_by_profile": {}, "max_run_seconds": 0}
        o2 = Organizer(Inbox(data), Backlog(data), led, pol2, self.ad(), profile="haiku", run_id="r2")
        o2.t0 -= 5
        with self.assertRaises(BudgetStop):
            o2.call("organize", "p", {})


if __name__ == "__main__":
    unittest.main()
