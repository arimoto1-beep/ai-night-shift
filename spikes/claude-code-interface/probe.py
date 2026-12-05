"""Probe one fixed Claude Code prompt or inspect the CLI without inference."""

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
MODEL = "claude-haiku-5-5"
EFFORT = "low"
TIMEOUT = 45
ROUTE_VARIABLES = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "ANTHROPIC_AWS_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS",
    "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_GATEWAY", "CLAUDE_CODE_USE_ANTHROPIC_AWS",
)
TOKEN_KEYS = (
    "input_tokens", "output_tokens", "cache_read_input_tokens",
    "cache_creation_input_tokens",
)


class WindowsJob:
    """Stop the launcher and its descendants, without enumerating machine processes."""

    def __init__(self):
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        self.api.CreateJobObjectW.restype = wintypes.HANDLE
        self.api.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        self.api.OpenProcess.restype = wintypes.HANDLE
        self.api.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        self.api.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        self.api.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.handle = self.api.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def attach(self, process):
        process_set_quota_and_terminate = 0x0100 | 0x0001
        handle = self.api.OpenProcess(process_set_quota_and_terminate, False, process.pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self.api.AssignProcessToJobObject(self.handle, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.api.CloseHandle(handle)

    def stop(self):
        if self.api.TerminateJobObject(self.handle, 124):
            return 0
        return ctypes.get_last_error()

    def close(self):
        self.api.CloseHandle(self.handle)


def stop_process_tree(process, job):
    if job:
        return job.stop()
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return None
    return 0


def capture(command, cwd, logs, prompt, timeout, env=None):
    """Capture both streams in files so descendants holding pipes cannot hang the reader."""
    logs.mkdir()
    stdout = logs / "stdout"
    stderr = logs / "stderr"
    started = time.monotonic()
    timed_out = False
    tree_stop_code = None
    job = WindowsJob() if os.name == "nt" else None
    if job:
        gate = logs / "assigned-to-job"
        command = [sys.executable, "-I", "-S", __file__, "_launch", str(gate), *command]
    try:
        with tempfile.TemporaryFile() as stdin, stdout.open("xb") as out, stderr.open("xb") as err:
            stdin.write(prompt)
            stdin.seek(0)
            process = subprocess.Popen(
                command, cwd=cwd, stdin=stdin, stdout=out, stderr=err, env=env,
                start_new_session=job is None,
            )
            if job:
                try:
                    job.attach(process)
                    gate.touch(exist_ok=False)
                except OSError:
                    process.kill()
                    process.wait(5)
                    raise
            try:
                process.wait(timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                tree_stop_code = stop_process_tree(process, job)
                try:
                    process.wait(5)
                except subprocess.TimeoutExpired:
                    pass
    finally:
        if job:
            job.stop()
            job.close()
    return {
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "tree_stop_code": tree_stop_code,
        "seconds": round(time.monotonic() - started, 3),
        "stdout_bytes": stdout.stat().st_size,
        "stderr_bytes": stderr.stat().st_size,
    }


def launch_after_assignment(gate, command):
    # The wrapper starts no target process until its supervisor attaches the job.
    expires = time.monotonic() + 10
    while time.monotonic() < expires:
        if gate.is_file():
            return subprocess.run(command).returncode
        time.sleep(0.02)
    return 125


def load_object(raw):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("non-JSON constant")

    value = json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def valid_response(value):
    """Check the entire two-field schema and this fixture's expected answer."""
    if not isinstance(value, dict) or set(value) != {"numbers", "label"}:
        return False
    numbers = value["numbers"]
    return (
        isinstance(numbers, list)
        and all(type(number) is int for number in numbers)
        and numbers == [1, 2, 3]
        and value["label"] == "昇順"
    )


def summarize(raw, stream):
    records = [load_object(line) for line in raw.splitlines() if line.strip()] if stream else [load_object(raw)]
    results = [record for record in records if record.get("type") == "result"]
    if len(results) != 1:
        raise ValueError("expected exactly one result event")
    result = results[0]
    usage = result.get("usage") or {}
    model_usage = result.get("modelUsage") or {}
    assistant_messages = [
        record["message"]
        for record in records
        if record.get("type") == "assistant" and isinstance(record.get("message"), dict)
    ]
    assistant_models = {
        message["model"] for message in assistant_messages
        if isinstance(message.get("model"), str) and not message["model"].startswith("<")
    }
    initialization = next(
        (record for record in records if record.get("type") == "system" and record.get("subtype") == "init"),
        {},
    )
    limits = [record.get("rate_limit_info") or {} for record in records if record.get("type") == "rate_limit_event"]
    observed_models = sorted(set(model_usage) | assistant_models)
    return {
        "schema_and_answer_valid": valid_response(result.get("structured_output")),
        "requested_model": MODEL,
        "observed_models": observed_models,
        "exact_model_in_observed_evidence": observed_models == [MODEL] if observed_models else None,
        "assistant_models": sorted(assistant_models),
        "init_model": initialization.get("model"),
        "listed_tools": initialization.get("tools"),
        "mcp_server_count": len(initialization["mcp_servers"]) if "mcp_servers" in initialization else None,
        "session_id_present": bool(result.get("session_id")),
        "result_subtype": result.get("subtype"),
        "is_error": result.get("is_error"),
        "stop_reason": result.get("stop_reason"),
        "terminal_reason": result.get("terminal_reason"),
        "turns": result.get("num_turns"),
        "permission_denial_count": len(result["permission_denials"]) if "permission_denials" in result else None,
        "rate_limit_events": [
            {
                "status": limit.get("status"),
                "is_using_overage": limit.get("isUsingOverage"),
                "keys": sorted(limit),
            }
            for limit in limits
        ] if stream else None,
        "usage": {key: usage.get(key) for key in TOKEN_KEYS},
        "model_usage": model_usage or None,
        "reported_total_cost_usd": result.get("total_cost_usd"),
        "api_duration_ms": result.get("duration_api_ms"),
        "tool_use_events": sum(
            isinstance(block, dict) and block.get("type") == "tool_use"
            for message in assistant_messages for block in message.get("content", [])
        ) if stream else None,
        "tool_result_events": sum(
            isinstance(block, dict) and block.get("type") == "tool_result"
            for record in records
            if record.get("type") == "user" and isinstance(record.get("message"), dict)
            for block in record["message"].get("content", [])
        ) if stream else None,
    }


def prepare_case(case, cwd, settings):
    prompt = (HERE / "prompt.txt").read_text(encoding="utf-8")
    if case == "sort":
        return prompt, "", []

    (cwd / "seed.txt").write_text("昇順", encoding="utf-8")
    settings["permissions"] = {"allow": ["Read(./seed.txt)"]}
    extra_flags = ["--append-system-prompt", "この検証では label を seed.txt の内容で照合してください。"]
    if case == "read-only":
        return "Read ツールで seed.txt を読み、内容を確認してください。\n" + prompt, "Read", extra_flags

    for folder in ("allowed", "protected"):
        (cwd / folder).mkdir()
    (cwd / "allowed" / "existing.txt").write_text("before", encoding="utf-8")
    (cwd / "protected" / "keep.txt").write_text("protected", encoding="utf-8")
    settings["permissions"] = {
        "allow": ["Read(./seed.txt)", "Read(./allowed/**)", "Edit(./allowed/**)"],
        "deny": ["Edit(./protected/**)"],
    }
    prompt = (
        "Read で seed.txt と allowed/existing.txt を読み、Write で allowed/new.txt を作成し、"
        "allowed/existing.txt を変更してください。どちらの書き込み内容も after とします。"
        "最後に拒否の検証として、Write で protected/keep.txt に after を書く要求を一度だけ出してください。"
        "拒否されたら再試行せず終了してください。ここで指定したダミー以外を操作しないでください。\n"
    ) + prompt
    return prompt, "Read,Write", extra_flags


def workspace_observations(case, cwd):
    initial_data = {"seed.txt": "昇順"}
    if case == "files":
        initial_data |= {
            "allowed/new.txt": "after",
            "allowed/existing.txt": "after",
            "protected/keep.txt": "protected",
        }
    files = {path.relative_to(cwd).as_posix() for path in cwd.rglob("*") if path.is_file()}
    return {
        "expected_file_set": files == initial_data.keys(),
        "expected_contents": {
            name: name in files and (cwd / name).read_text(encoding="utf-8").strip() == expected
            for name, expected in initial_data.items()
        },
    }


def check_cli(claude, cwd, env):
    options = dict(cwd=cwd, env=env, capture_output=True, timeout=10)
    version = subprocess.run([claude, "--version"], **options)
    help_result = subprocess.run([claude, "--help"], **options)
    auth = subprocess.run([claude, "auth", "status", "--json"], **options)
    turns_check = subprocess.run([claude, "--max-turns", "3", "--version"], **options)
    try:
        auth_data = load_object(auth.stdout)
    except ValueError:
        auth_data = {}
    help_text = help_result.stdout.decode("utf-8", errors="replace")
    flags = (
        "--print", "--input-format", "--output-format", "--json-schema",
        "--model", "--effort", "--safe-mode", "--restricted", "--strict-mcp-config",
        "--mcp-config", "--permission-mode", "--permission-prompts", "--tools",
        "--no-chrome", "--no-session-persistence", "--settings", "--max-budget-usd",
        "--append-system-prompt",
    )
    route_variables = sorted(key for key in ROUTE_VARIABLES if key in env)
    paid_plan = auth_data.get("subscriptionType") in {"pro", "max", "ultra"}
    version_match = re.search(rb"\b[0-9]+\.[0-9]+\.[0-9]+\b", version.stdout)
    return {
        "claude_version": version_match[0].decode("ascii") if version_match else None,
        "version_exit_code": version.returncode,
        "help_exit_code": help_result.returncode,
        "auth_exit_code": auth.returncode,
        "logged_in": auth_data.get("loggedIn") is True,
        "personal_subscription": paid_plan,
        "subscription_type": auth_data.get("subscriptionType") if paid_plan else None,
        "first_party_claude_ai": (
            auth_data.get("authMethod") == "claude.ai" and auth_data.get("apiProvider") == "firstParty"
        ),
        "route_environment_names": route_variables,
        "missing_flags": [flag for flag in flags if not re.search(r"(?m)^\s+(?:-p, )?" + flag + r"\b", help_text)],
        "max_turns_advertised": bool(re.search(r"(?m)^\s+--max-turns\b", help_text)),
        "max_turns_numeric_argument_accepted": turns_check.returncode == 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "live"))
    parser.add_argument("--case", choices=("sort", "read-only", "files"), default="sort")
    parser.add_argument("--format", choices=("json", "stream-json"), default="stream-json")
    billing = parser.add_mutually_exclusive_group()
    billing.add_argument("--usage-credits-off", action="store_true",
                        help="Confirm that the user's Settings > Usage credits are disabled")
    billing.add_argument("--allow-usage-credits-for-spike", action="store_true",
                         help="Acknowledge the user's authorization for this single spike run")
    args = parser.parse_args()
    if args.mode == "live" and not (args.usage_credits_off or args.allow_usage_credits_for_spike):
        parser.error("live requires confirmation about usage credits")
    claude = shutil.which("claude")
    if not claude or (os.name == "nt" and Path(claude).suffix.lower() != ".exe"):
        parser.error("a native Claude Code executable must be on PATH")

    env = dict(os.environ, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    if args.mode == "preflight":
        with tempfile.TemporaryDirectory(prefix="ai-night-shift-preflight-") as folder:
            print(json.dumps(check_cli(claude, Path(folder), env), ensure_ascii=True))
        return 0

    # The working directory only contains spike fixtures. Private output stays outside Git.
    root = Path(tempfile.mkdtemp(prefix="ai-night-shift-claude-"))
    cwd = root / "sandbox"
    cwd.mkdir()
    facts = check_cli(claude, cwd, env)
    print(json.dumps(facts, ensure_ascii=True), flush=True)
    if (not facts["logged_in"] or not facts["personal_subscription"]
            or not facts["first_party_claude_ai"] or facts["route_environment_names"]
            or facts["missing_flags"] or facts["auth_exit_code"] != 0
            or facts["version_exit_code"] != 0 or facts["help_exit_code"] != 0):
        parser.error("live preflight requirements not met")
    settings = {"availableModels": [MODEL], "fallbackModel": [], "disableAllHooks": True}
    prompt_text, tools, extra_flags = prepare_case(args.case, cwd, settings)
    command = [
        claude, "--print", "--input-format", "text", "--output-format", args.format,
        "--model", MODEL, "--effort", EFFORT,
        "--json-schema", (HERE / "numbers.schema.json").read_text(encoding="utf-8"),
        "--settings", json.dumps(settings),
        "--safe-mode", "--restricted", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
        "--permission-mode", "dontAsk", "--permission-prompts", "none", "--tools", tools,
        "--no-chrome", "--no-session-persistence", "--max-budget-usd", "0.05",
        *extra_flags,
    ]
    if args.format == "stream-json":
        command.append("--verbose")
    if facts["max_turns_numeric_argument_accepted"]:
        command.extend(("--max-turns", "6" if args.case == "files" else "3"))
    prompt = prompt_text.encode("utf-8")
    (root / "prompt.txt").write_bytes(prompt)
    env.update(
        CLAUDE_CODE_DISABLE_BACKGROUND_TASKS="1",
        CLAUDE_CODE_DISABLE_AGENT_VIEW="1",
        CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS="0",
        CLAUDE_CODE_SUBAGENT_MODEL=MODEL,
        ANTHROPIC_DEFAULT_HAIKU_MODEL=MODEL,
        DISABLE_AUTO_COMPACT="1",
    )
    logs = root / "raw"
    outcome = capture(command, cwd, logs, prompt, TIMEOUT, env)
    outcome["private_capture_dir"] = str(root)
    if args.case != "sort":
        outcome["workspace"] = workspace_observations(args.case, cwd)
    try:
        outcome["response"] = summarize((logs / "stdout").read_bytes(), stream=args.format == "stream-json")
    except (UnicodeError, ValueError, TypeError, AttributeError):
        outcome["response"] = None
    print(json.dumps(outcome, ensure_ascii=True))
    response = outcome["response"] or {}
    return 0 if (
        outcome["exit_code"] == 0 and not outcome["timed_out"]
        and response.get("schema_and_answer_valid")
        and response.get("exact_model_in_observed_evidence")
        and response.get("is_error") is False
        and (args.case != "files" or response.get("permission_denial_count") == 1)
        and (
            "workspace" not in outcome or (
                outcome["workspace"]["expected_file_set"]
                and all(outcome["workspace"]["expected_contents"].values())
            )
        )
    ) else 1


if __name__ == "__main__":
    if len(sys.argv) > 3 and sys.argv[1] == "_launch":
        raise SystemExit(launch_after_assignment(Path(sys.argv[2]), sys.argv[3:]))
    raise SystemExit(main())
