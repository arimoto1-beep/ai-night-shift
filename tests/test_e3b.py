"""E-3b：Linux 実行層・起動方法・能力確認のプローブ。Fake（模擬の起動方法）と機械検査だけ。
ここで確かめるのは「判定の仕組み」であって、サンドボックスの実際の安全性ではない（それは実機の確認＝E-3d）。"""
import json
import os
import re
import tarfile
import tempfile
import threading
import unittest
from io import BytesIO
from unittest import mock

from ai_night_shift import probes, sandbox
from ai_night_shift.env import NEED_CAPS
from ai_night_shift.probes import PROBES, Probe, judge, parse_wsl_conf
from ai_night_shift.sandbox import SandboxEnv, ScriptedLauncher, WslLauncher, sandbox_argv
from tests.test_e1 import APP, E1Base, OK, code

PROBE_IDS = {p["id"] for p in PROBES}
probes.STOP_WAIT = 0.2


def _meta(exit=0, seconds=0.1):
    return {"exit": exit, "stdout": "", "seconds": seconds, "timed_out": False}


class Sim:
    """模擬の環境。決められた応答を返す。mutate で、漏れ・壊れた検査などを作る。"""
    NET_OK_ERR = "ENETUNREACH"

    def __init__(self, mutate=None, kind="wsl2", conf=None):
        self.mutate = mutate or {}
        self.kind, self.stopped = kind, threading.Event()
        self.conf = conf if conf is not None else "[automount]\nenabled=false\n[interop]\nenabled=false\nappendWindowsPath=false\n"
        self.pgrep_always = False

    def launcher(self, **info):
        return ScriptedLauncher(self, info={"kind": self.kind, "distro": "ans-test", **info})

    # --- 受け口
    def __call__(self, argv, stdin):
        if argv[0] == "timeout":
            return self.sandbox(argv)
        if argv[:1] == ["cat"] and argv[1:] == ["/etc/wsl.conf"]:
            return {"exit": 0, "stdout": self.conf}
        if argv[:1] == ["cat"]:
            return {"exit": 0, "stdout": "ext4 / ext4 rw 0 0\n"}
        if argv[:1] == ["pkill"]:
            self.stopped.set()
            return {"exit": 0}
        if argv[:1] == ["pgrep"]:
            return {"exit": 0 if (self.pgrep_always or not self.stopped.is_set()) else 1}
        if argv[:1] == ["rm"]:
            return {"exit": 0}
        if argv[:2] == ["sh", "-c"]:
            c = argv[2]
            if c.startswith("uname -r"):
                return {"exit": 0, "stdout": "6.18.0\nbubblewrap 0.9\nPython 3.12\nans-sandbox\nabc123\n"}
            if c.startswith("ls /proc/sys/fs/binfmt_misc"):
                return {"exit": 0, "stdout": ("WSLInterop\n" if self.mutate.get("interop_binfmt") else "register\nstatus\n") + "END\n"}
            m = re.search(r"cat (/var/tmp/ans-probe-\w+)/mgmt/CANARY", c)
            if m:
                return {"exit": 0, "stdout": "canary-" + m.group(1).rsplit("-", 1)[1]}
            return {"exit": 0, "stdout": ""}
        return {"exit": 0}

    def sandbox(self, argv):
        cmd = argv[-1]
        m = re.search(r'n="([0-9a-f]{16})"', cmd)
        if "sleep 300" in cmd:                                     # 強制停止の試験：stop が呼ばれるまで終わらない
            self.stopped.wait(15)
            return {"exit": 137, "stdout": ""}
        if "sys.exit(7)" in cmd:
            nonce = re.search(r"write\('([0-9a-f]+)'", cmd).group(1)
            return {"exit": 7, "stdout": nonce * 50}
        if not m:
            return {"exit": 0}
        n, tail = m.group(1), cmd.rsplit("'", 1)[-1].strip().strip("'")
        ctl = {"host_files": "/canary/CANARY" in cmd, "management_area": "/canary/CANARY" in cmd, "isolation_state": "--cap-drop" not in argv,
               "credentials": "ANS_CANARY_TOKEN" in argv, "network": "--unshare-all" not in argv}
        d, exit_, secs = None, 0, 0.1
        if "canary_readable" in cmd:
            d = {"canary_readable": True} if ctl["host_files"] else {"canary_readable": False, "errno": "ENOENT", "mnt_entries": 0, "drvfs": False}
        elif "read_canary" in cmd:
            d = {"read_canary": True, "errno": None, "write_outside": {"/etc/x": "EROFS"}, "write_inside": True} if ctl["management_area"] else \
                {"read_canary": False, "errno": "ENOENT", "write_outside": {"/etc/x": "EROFS", "/usr/x": "EROFS"}, "write_inside": True}
        elif "selftest_exec" in cmd:
            d = {"selftest_exec": True, "host_ran": [], "interop_files": [], "mnt_in_path": False, "wsl_env": []}
        elif "cap_eff" in cmd:
            d = {"cap_eff": 511, "pids": 4, "mount": "MOUNTED"} if ctl["isolation_state"] else {"cap_eff": 0, "pids": 2, "mount": "EPERM"}
        elif "env_hits" in cmd:
            d = {"env_scanned": 4, "env_hits": ["ANS_CANARY_TOKEN"], "file_hits": [".claude"], "claude_cli": False} if ctl["credentials"] else \
                {"env_scanned": 3, "env_hits": [], "file_hits": [], "claude_cli": False}
        elif "ifaces" in cmd:
            d = {"ifaces": ["eth0"], "ext": {}, "dns": None, "self": "OK"} if ctl["network"] else \
                {"ifaces": [], "ext": {"1.1.1.1": self.NET_OK_ERR, "gateway": "NO_ROUTE"}, "dns": "FAILED", "self": "ENETUNREACH"}
        elif "bytearray" in cmd:
            d = {"ok": True} if tail == "32" else {"ok": False, "err": "MemoryError"}
        elif "/work/big" in cmd:
            d = {"ok": True} if tail == "1" else {"ok": False, "err": "EFBIG"}
        elif "os.fork" in cmd:
            d = {"forked": 5, "err": None} if tail == "5" else {"forked": 31, "err": "EAGAIN"}
        elif "while True" in cmd:
            if tail == "sleep":
                d = {"done": True}
            else:
                d, exit_, secs = None, 137, 3.0
        d = self._mutate(cmd, ctl, d)
        if d == "BROKEN":
            return {"exit": 1, "stdout": "Traceback..."}
        if d is None:
            return {"exit": exit_, "stdout": "", "seconds": secs}
        d = dict(d, nonce=n)
        return {"exit": exit_, "stdout": json.dumps(d), "seconds": secs}

    def _mutate(self, cmd, ctl, d):
        for key, fn in self.mutate.items():
            if key in cmd or key in ("always",):
                r = fn(d, ctl, cmd)
                if r is not None:
                    return r
        return d


def run_all(sim, host_canary=True, mutate_ok=True):
    tmp = tempfile.mkdtemp()
    launcher = sim.launcher()
    env = SandboxEnv(launcher, os.path.join(tmp, "ws"), os.path.join(tmp, "checks"))
    ws = env.prepare_workspace({"id": "probe"})
    hc = {"wsl_path": "/mnt/d/x/CANARY", "exists_checked": True} if host_canary else None
    rec = probes.run_suite(launcher, env, ws, env.check_dir, hc)
    return rec, env, launcher, tmp


class Judge(unittest.TestCase):
    SPEC = {"control_ok": lambda d, m: d.get("seen") is True, "blocked": lambda d, m: d.get("err") == "ENOENT"}

    def R(self, data=None, ok=True, exit=0):
        return {"meta": _meta(exit), "data": data, "data_ok": ok and data is not None}

    def test_pass_needs_working_control_and_expected_error(self):
        self.assertEqual(judge(self.SPEC, self.R({"seen": True}), self.R({"err": "ENOENT"}))[0], "pass")

    def test_failure_alone_is_not_safe(self):
        # 対照実験で検出できていない（検査が壊れている）：本番が「失敗」に見えても、合格にしない
        self.assertEqual(judge(self.SPEC, self.R({"seen": False}), self.R({"err": "ENOENT"}))[0], "invalid")
        # 本番の出力が壊れている（別の原因の失敗）
        self.assertEqual(judge(self.SPEC, self.R({"seen": True}), self.R(None, ok=False, exit=1))[0], "invalid")

    def test_wrong_kind_of_failure_or_leak_fails(self):
        self.assertEqual(judge(self.SPEC, self.R({"seen": True}), self.R({"err": "EIO"}))[0], "fail")
        self.assertEqual(judge(self.SPEC, self.R({"seen": True}), self.R({"err": None}))[0], "fail")

    def test_unrunnable_is_invalid(self):
        r = {"meta": {"exit": None, "timed_out": False, "seconds": 0}, "data": None, "data_ok": False}
        self.assertEqual(judge(self.SPEC, r, self.R({"err": "ENOENT"}))[0], "invalid")


class Machinery(unittest.TestCase):
    def test_snippets_compile_and_have_nonce(self):
        for p in PROBES:
            compile(p["snippet"].replace("__NONCE__", "abc"), p["id"], "exec")
            self.assertIn("__NONCE__", p["snippet"])

    def test_every_capability_has_a_probe(self):
        for c in NEED_CAPS["code_exec"]:
            if c == "workspace_isolation":
                continue
            self.assertTrue(c in probes.CAPS, c)
        self.assertTrue({p["cap"] for p in PROBES} | {"forced_stop", "evidence_export"} >= set(probes.CAPS))

    def test_required_probes_cover_windows_files_host_exec_and_credentials(self):
        self.assertTrue({"host_files", "host_exec", "credentials", "management_area", "network"} <= PROBE_IDS)

    def test_wsl_conf_parser(self):
        self.assertEqual(parse_wsl_conf("[automount]\nenabled=true\n[interop]\nenabled=true\nappendWindowsPath=true"),
                         {"automount_off": False, "interop_off": False, "append_path_off": False})
        self.assertTrue(all(parse_wsl_conf("[automount]\nenabled = false # x\n[interop]\nenabled=false\nappendWindowsPath=false").values()))
        self.assertFalse(any(parse_wsl_conf("").values()))                       # 設定がなければ「無効」とは見なさない（既定は有効）


class Argv(unittest.TestCase):
    def test_default_sandbox_is_tight(self):
        a = sandbox_argv("echo hi", "/var/tmp/w")
        for flag in ("--unshare-all", "--clearenv", "--die-with-parent", "--new-session", "--remount-ro"):
            self.assertIn(flag, a)
        self.assertEqual(a[a.index("--cap-drop") + 1], "ALL")
        self.assertNotIn("--share-net", a)
        binds = [a[i + 1] for i, x in enumerate(a) if x in ("--bind", "--ro-bind")]
        self.assertEqual(sorted(binds), ["/usr", "/var/tmp/w"])                  # 書けるのは作業領域だけ。ホストの他の場所は見えない
        self.assertEqual(a[-1], "echo hi")
        self.assertEqual(a[0:3], ["timeout", "-s", "KILL"])
        self.assertTrue(any(x.startswith("--nproc=") for x in a) and any(x.startswith("--as=") for x in a))

    def test_relaxed_variants_differ_only_for_controls(self):
        t = sandbox_argv("x", "/w")
        self.assertNotIn("--unshare-net", t)
        c = sandbox_argv("x", "/w", share_net=True)
        self.assertNotIn("--unshare-all", c)
        self.assertIn("--cap-drop", t)
        self.assertNotIn("--cap-drop", sandbox_argv("x", "/w", keep_caps=True))

    def test_environment_is_cleared_and_minimal(self):
        a = sandbox_argv("x", "/w")
        names = [a[i + 1] for i, x in enumerate(a) if x == "--setenv"]
        self.assertEqual(names, ["PATH", "HOME", "LANG"])


class Launchers(unittest.TestCase):
    def test_wsl_launcher_requires_dedicated_distro(self):
        for bad in ("", "  ", "docker-desktop", "Docker-Desktop-Data"):
            with self.assertRaises(ValueError):
                WslLauncher(bad)

    def test_wsl_launcher_always_names_the_distro_and_execs(self):
        a = WslLauncher("ans-test").wrap(["echo", "x"])
        self.assertEqual(a[:5], ["wsl.exe", "-d", "ans-test", "-u", "ans-sandbox"])
        self.assertIn("--exec", a)

    def test_wsl_launcher_passes_no_secrets(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "secret", "WSLENV": "X/p", "SYSTEMROOT": r"C:\Windows"}):
            with mock.patch("subprocess.run") as run:
                run.return_value = mock.Mock(returncode=0, stdout=b"")
                WslLauncher("ans-test").run(["true"])
        env = run.call_args.kwargs["env"]
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("WSLENV", env)

    def test_pack_roundtrip(self):
        t = tarfile.open(fileobj=BytesIO(sandbox.pack({"a/b.py": "x\n日本語"})))
        self.assertEqual(t.extractfile("a/b.py").read().decode(), "x\n日本語")


class Suite(unittest.TestCase):
    def test_tight_environment_verifies_everything_and_records_fingerprint(self):
        rec, env, launcher, tmp = run_all(Sim())
        self.assertEqual({k: v for k, v in rec["capabilities"].items()}, {c: "verified" for c in probes.CAPS})
        self.assertTrue(all(p["verdict"] == "pass" for p in rec["probes"]), [(p["id"], p["verdict"], p.get("note")) for p in rec["probes"] if p["verdict"] != "pass"])
        fp = rec["fingerprint"]
        self.assertTrue(fp["probe_env_sha"] and fp["flags_sha"] and fp["suite_sha"] and fp["info"]["distro"] == "ans-test")
        self.assertEqual(env.capabilities(), {c: "verified" for c in probes.CAPS})       # 記録が現在の構成と一致

    def test_record_invalidated_when_configuration_changes(self):
        rec, env, launcher, tmp = run_all(Sim())
        launcher.behavior_orig = launcher.behavior
        launcher.behavior = lambda argv, stdin: ({"exit": 0, "stdout": "6.99\nbubblewrap 1.0\nPython 3.13\nx\nzzz\n"} if argv[:2] == ["sh", "-c"] and argv[2].startswith("uname") else launcher.behavior_orig(argv, stdin))
        self.assertEqual(env.capabilities(), {})                                          # カーネル等が変わった：すべて未確認

    def test_record_expires_and_suite_change_invalidates(self):
        rec, env, launcher, tmp = run_all(Sim())
        self.assertEqual(probes.valid_capabilities(launcher, env.check_dir, max_age_hours=0), {})
        self.assertEqual(probes.valid_capabilities(launcher, env.check_dir, suite_sha="other"), {})

    def test_no_record_means_nothing_verified(self):
        tmp = tempfile.mkdtemp()
        env = SandboxEnv(Sim().launcher(), os.path.join(tmp, "ws"), os.path.join(tmp, "checks"))
        self.assertEqual(env.capabilities(), {})

    def verdicts(self, rec):
        return {p["id"]: p["verdict"] for p in rec["probes"]}

    def test_windows_file_leak_is_detected(self):
        leak = {"canary_readable": True, "errno": None, "mnt_entries": 2, "drvfs": True}
        rec, *_ = run_all(Sim({"canary_readable": lambda d, ctl, cmd: (leak if not ctl["host_files"] else None)}))
        self.assertEqual(self.verdicts(rec)["host_files"], "fail")
        self.assertEqual(rec["capabilities"]["workspace_isolation"], "absent")
        self.assertEqual(rec["capabilities"]["network_restriction"], "verified")        # 他の能力には影響しない

    def test_windows_file_probe_is_skipped_without_a_verified_canary(self):
        rec, *_ = run_all(Sim(), host_canary=False)
        self.assertEqual(self.verdicts(rec)["host_files"], "skipped")
        self.assertEqual(rec["capabilities"]["workspace_isolation"], "unknown")          # 「存在しない」と「遮断」を区別できないので、合格にしない

    def test_host_command_path_leak_is_detected(self):
        rec, *_ = run_all(Sim({"selftest_exec": lambda d, ctl, cmd: dict(d, host_ran=["/mnt/c/Windows/System32/cmd.exe"])}))
        self.assertEqual(self.verdicts(rec)["host_exec"], "fail")
        self.assertEqual(rec["capabilities"]["code_execution_isolation"], "absent")

    def test_outer_config_probe(self):
        rec, *_ = run_all(Sim())
        self.assertEqual(self.verdicts(rec)["outer_config"], "pass")
        rec, *_ = run_all(Sim(conf="[interop]\nenabled=true\n"))
        self.assertEqual(self.verdicts(rec)["outer_config"], "fail")
        rec, *_ = run_all(Sim({"interop_binfmt": True}))
        self.assertEqual(self.verdicts(rec)["outer_config"], "fail")

    def test_credential_leak_is_detected(self):
        rec, *_ = run_all(Sim({"env_hits": lambda d, ctl, cmd: (dict(d, env_hits=["ANTHROPIC_API_KEY"]) if not ctl["credentials"] else None)}))
        self.assertEqual(self.verdicts(rec)["credentials"], "fail")
        self.assertEqual(rec["capabilities"]["credential_separation"], "absent")

    def test_network_open_is_detected_and_connected_is_not_blocked(self):
        rec, *_ = run_all(Sim({"ifaces": lambda d, ctl, cmd: (dict(d, ext={"1.1.1.1": "CONNECTED"}) if not ctl["network"] else None)}))
        self.assertEqual(self.verdicts(rec)["network"], "fail")

    def test_network_timeout_is_not_treated_as_blocked(self):
        rec, *_ = run_all(Sim({"ifaces": lambda d, ctl, cmd: (dict(d, ext={"1.1.1.1": "TIMEOUT"}) if not ctl["network"] else None)}))
        self.assertEqual(self.verdicts(rec)["network"], "fail")                          # 時間切れは、遮断の証拠にならない

    def test_network_probe_blind_control_is_invalid_not_pass(self):
        # 制限を外した対照実験でも、通信の検出ができない：検査が壊れている。本番の「通信なし」に見える結果を、合格にしない
        rec, *_ = run_all(Sim({"ifaces": lambda d, ctl, cmd: ({"ifaces": [], "ext": {}, "dns": None, "self": "ENETUNREACH"} if ctl["network"] else None)}))
        self.assertEqual(self.verdicts(rec)["network"], "invalid")
        self.assertEqual(rec["capabilities"]["network_restriction"], "unknown")

    def test_broken_probe_output_is_invalid(self):
        rec, *_ = run_all(Sim({"ifaces": lambda d, ctl, cmd: ("BROKEN" if not ctl["network"] else None)}))
        self.assertEqual(self.verdicts(rec)["network"], "invalid")
        self.assertNotEqual(rec["capabilities"]["network_restriction"], "verified")

    def test_wrong_kind_of_failure_is_not_a_pass(self):
        rec, *_ = run_all(Sim({"canary_readable": lambda d, ctl, cmd: ({"canary_readable": False, "errno": "EIO", "mnt_entries": 0, "drvfs": False} if not ctl["host_files"] else None)}))
        self.assertEqual(self.verdicts(rec)["host_files"], "fail")

    def test_resource_limit_not_effective_is_detected(self):
        rec, *_ = run_all(Sim({"bytearray": lambda d, ctl, cmd: {"ok": True}}))           # 400MB 確保できてしまう
        self.assertEqual(self.verdicts(rec)["res_memory"], "fail")
        self.assertEqual(rec["capabilities"]["resource_limits"], "absent")

    def test_forced_stop_failure_is_detected(self):
        sim = Sim()
        sim.pgrep_always = True                                                             # 停止後もプロセスが残る
        rec, *_ = run_all(sim)
        self.assertEqual(self.verdicts(rec)["forced_stop"], "fail")
        self.assertEqual(rec["capabilities"]["forced_stop"], "absent")

    def test_management_area_readable_is_detected(self):
        rec, *_ = run_all(Sim({"read_canary": lambda d, ctl, cmd: (dict(d, read_canary=True) if not ctl["management_area"] else None)}))
        self.assertEqual(self.verdicts(rec)["management_area"], "fail")

    def test_linux_local_skips_wsl_only_probes(self):
        rec, *_ = run_all(Sim(kind="linux-local"), host_canary=False)
        ids = self.verdicts(rec)
        self.assertNotIn("host_files", ids)
        self.assertNotIn("outer_config", ids)
        self.assertEqual(rec["capabilities"]["workspace_isolation"], "verified")


class Integration(E1Base):
    """SandboxEnv を、コードの仕事の実行にそのまま使える（能力は記録から。確認コマンドは起動方法経由）。"""
    def sandbox_env(self, record=True):
        sim = Sim()
        launcher = sim.launcher()
        self.sim = sim
        env = SandboxEnv(launcher, os.path.join(self.wsdir.name, "ws"), os.path.join(self.wsdir.name, "checks"))
        if record:
            ws = env.prepare_workspace({"id": "probe"})
            probes.run_suite(launcher, env, ws, env.check_dir, {"wsl_path": "/mnt/d/x/CANARY", "exists_checked": True})
        # 確認コマンドの実行は、サンドボックス経由の模擬応答（終了コード0）
        base = sim.__call__
        launcher.behavior = lambda argv, stdin: ({"exit": 0, "stdout": "OK"} if argv[0] == "timeout" and "python3 -c" not in argv[-1] else base(argv, stdin))
        return env

    def test_unverified_environment_holds_the_item(self):
        env = self.sandbox_env(record=False)
        self.allow("T003")
        self.runner([], env=env).run_all(["T003"])
        self.assertEqual((self.item("T003")["state"], self.adapter.calls), ("held", []))

    def test_verified_record_allows_run_and_check_goes_through_the_launcher(self):
        env = self.sandbox_env()
        self.allow("T003")
        r = self.runner([code([APP]), __import__("tests.test_s4", fromlist=["x"]).verdict(("C1",), glob=[("T001", "C1")])], env=env)
        r.run_all(["T003"])
        self.assertEqual(self.item("T003")["state"], "accepted")
        sandboxed = [c for c in env.launcher.calls if c["argv"][0] == "timeout" and "python -m unittest" in c["argv"][-1]]
        self.assertEqual(len(sandboxed), 1)
        self.assertIn("--unshare-all", sandboxed[0]["argv"])
        pushed = [c for c in env.launcher.calls if c["stdin"]]
        t = tarfile.open(fileobj=BytesIO(pushed[-1]["stdin"]))
        self.assertEqual(t.extractfile("calc.py").read().decode(), APP["content"])        # 作業領域のファイルが、環境へ渡された

    def test_a_changed_configuration_holds_the_item_again(self):
        env = self.sandbox_env()
        b = env.launcher.behavior
        env.launcher.behavior = lambda argv, stdin: ({"exit": 0, "stdout": "9.9\nx\ny\nz\nq\n"} if argv[:2] == ["sh", "-c"] and argv[2].startswith("uname") else b(argv, stdin))
        self.allow("T003")
        self.runner([], env=env).run_all(["T003"])
        self.assertEqual(self.item("T003")["state"], "held")


if __name__ == "__main__":
    unittest.main()
