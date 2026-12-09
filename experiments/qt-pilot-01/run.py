"""予備実験 QT-P01 の実行・記録・集計。

  python -B run.py preflight             モデルを呼ばずに Docker・CLI・認証方式を確認する
  python -B run.py dry-run               模擬モデルで12実行を通す（モデル呼び出し0）
  python -B run.py live --usage-credits-off --approved
                                         人間の承認後に限り Haiku を呼ぶ
  python -B run.py summarize 結果フォルダ  採点と集計

実行環境は AI実験室の固定 Docker イメージと分離サブスクリプション認証 volume を読み取り専用で再利用する。
生ログは Git 管理外の results/ に保存する。
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import design
from methods import LIMITS, run_method, tree_stats

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "results"
JST = timezone(timedelta(hours=9))

MODEL = "claude-haiku-5-5"
EFFORT = "medium"
CLI_IMAGE = "sha256:02ddedacf8dc79f1402df822f09699fc3be6d18bd93e0140b4d18b39fa57806b"
AUTH_VOLUME = "ai-lab-claude-auth"
EXPECTED_CLI_VERSION = "2.1.302"
MAX_OUTPUT_TOKENS = 32000
CALL_TIMEOUT = 300          # 秒
TOTAL_SECONDS = 3 * 3600    # 実験全体
TOTAL_CALLS = 300
COST_LIMIT_USD = 2.0        # API換算
RESERVE_USD = 0.05          # 1呼び出しの留保
CLI_BUDGET_USD = "0.10"
PROMPT_CHAR_LIMIT = 24000   # Windows のコマンドライン長の制約に対する安全域
MAX_INVALID_RUNS = 2
LIMIT_TEXT = re.compile(r"rate.?limit|usage limit|hit your limit|too many requests|overage|usage credits|"
                        r"authentication|oauth|unauthorized|not logged in|please run /login", re.I)
PRICE = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.20}  # USD/100万トークン（1h書込を仮定）
BILLING_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
               "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
PINNED = ("design.py", "methods.py", "run.py", "tasks.json")
SCHEDULE = [  # (反復, 題材, 方式)。順序効果を抑えるため2回目は逆順。
    (1, "T1", "A"), (1, "T1", "B"), (1, "T1", "C"), (1, "T2", "C"), (1, "T2", "B"), (1, "T2", "A"),
    (2, "T2", "A"), (2, "T2", "B"), (2, "T2", "C"), (2, "T1", "C"), (2, "T1", "B"), (2, "T1", "A"),
]


class GlobalStop(Exception):
    """以降の呼び出しをすべて止める異常。"""


class RunInvalid(Exception):
    """この実行だけを無効にする異常（タイムアウト・CLIエラーなど）。"""


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now():
    return datetime.now(JST).isoformat(timespec="seconds")


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- Claude Code（Docker）

def docker_base(name=None):
    cmd = ["docker", "run", "--rm"]
    if name:
        cmd += ["--name", name]
    return cmd + ["--user", "1000:1000", "--read-only", "--network", "bridge", "--cap-drop", "ALL",
                  "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:rw,nosuid,size=256m",
                  "--tmpfs", "/home/lab/.cache:rw,nosuid,size=128m",
                  "--mount", f"type=volume,source={AUTH_VOLUME},target=/home/lab/.claude",
                  "--env", f"CLAUDE_CODE_MAX_OUTPUT_TOKENS={MAX_OUTPUT_TOKENS}",
                  "--env", "CLAUDE_CODE_MAX_RETRIES=0", "--env", "DISABLE_AUTO_COMPACT=1",
                  CLI_IMAGE, "claude"]


def cli_args(prompt):
    return ["-p", prompt, "--model", MODEL, "--effort", EFFORT, "--output-format", "stream-json", "--verbose",
            "--restricted", "--safe-mode", "--disable-slash-commands", "--strict-mcp-config",
            "--mcp-config", '{"mcpServers":{}}', "--tools", "", "--permission-mode", "dontAsk",
            "--permission-prompts", "none", "--max-turns", "1", "--max-budget-usd", CLI_BUDGET_USD,
            "--session-id", str(uuid.uuid4()), "--no-session-persistence"]


def child_env():
    return {k: v for k, v in os.environ.items() if k not in BILLING_ENV}


def preflight():
    def run(cmd):
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=90, env=child_env(), check=False)
    image = run(["docker", "image", "inspect", CLI_IMAGE, "--format", "{{.Id}}"]).stdout.strip()
    volume = run(["docker", "volume", "inspect", AUTH_VOLUME, "--format", "{{.Name}}"]).stdout.strip()
    if image != CLI_IMAGE or volume != AUTH_VOLUME:
        raise GlobalStop("固定イメージまたは分離認証 volume がありません")
    version = run([*docker_base(), "--version"]).stdout.strip()
    auth = run([*docker_base(), "auth", "status"])
    try:
        method = json.loads(auth.stdout).get("authMethod")
    except json.JSONDecodeError:
        method = None
    present = sorted(k for k in BILLING_ENV if os.environ.get(k))
    info = {"cli_image": image, "auth_volume": volume, "cli_version": version, "auth_method": method,
            "billing_env_present_in_parent": present, "checked_jst": now()}
    if method not in ("claude.ai", "oauth_token") or not version.startswith(EXPECTED_CLI_VERSION):
        raise GlobalStop(f"認証方式またはCLIの版が想定外です: {info}")
    return info


def parse_stream(raw):
    events = []
    for line in raw.splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            events.append(item)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    tool_uses = sum(isinstance(b, dict) and b.get("type") == "tool_use"
                    for e in events if e.get("type") == "assistant"
                    for b in (e.get("message") or {}).get("content") or [])
    usage = (result or {}).get("modelUsage") or {}
    tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for entry in usage.values():
        tokens["input"] += int(entry.get("inputTokens") or 0)
        tokens["output"] += int(entry.get("outputTokens") or 0)
        tokens["cache_read"] += int(entry.get("cacheReadInputTokens") or 0)
        tokens["cache_write"] += int(entry.get("cacheCreationInputTokens") or 0)
    details = ((result or {}).get("usage") or {}).get("output_tokens_details") or {}
    limits = [e.get("rate_limit_info") or {} for e in events if e.get("type") == "rate_limit_event"]
    windows = [w.get("utilization") for info in limits for w in (info.get("unifiedWindows") or {}).values()
               if isinstance(w, dict) and isinstance(w.get("utilization"), (int, float))]
    return {
        "rate_limit_statuses": sorted({str(i.get("status")) for i in limits}),
        "overage_in_use": any(i.get("isUsingOverage") is True for i in limits),
        "overage_status": sorted({str(i.get("overageStatus")) for i in limits if "overageStatus" in i}),
        "max_window_utilization": max(windows) if windows else None,
        "has_result": result is not None,
        "is_error": (result or {}).get("is_error"),
        "subtype": (result or {}).get("subtype"),
        "text": (result or {}).get("result"),
        "init_model": init.get("model"),
        "init_version": init.get("claude_code_version"),
        "permission_mode": init.get("permissionMode"),
        "init_tools": init.get("tools"),
        "init_mcp_servers": len(init.get("mcp_servers") or []),
        "init_plugins": [p.get("name") for p in init.get("plugins") or [] if isinstance(p, dict)],
        "init_skills": len(init.get("skills") or []),
        "models": sorted(usage),
        "tool_uses": tool_uses,
        "tokens": tokens,
        "thinking_tokens": details.get("thinking_tokens"),
        "api_usd": round(sum(tokens[k] * PRICE[k] for k in PRICE) / 1_000_000, 8) if usage else None,
        "cli_reported_usd": (result or {}).get("total_cost_usd"),
        "num_turns": (result or {}).get("num_turns"),
    }


# ---------------------------------------------------------------- 呼び出しの記録と上限

class Session:
    """全実行で共有する上限と、呼び出しごとの記録。"""

    def __init__(self, out, backend):
        self.out, self.backend = out, backend
        self.started = time.perf_counter()
        self.calls, self.cost = 0, 0.0
        self.overage_calls, self.overage_cost = 0, 0.0
        self.run_dir, self.run_calls = None, []

    def begin(self, run_id):
        self.run_dir = self.out / run_id
        self.run_dir.mkdir(parents=True)
        self.run_calls = []

    def __call__(self, role, prompt, node):
        if self.calls >= TOTAL_CALLS:
            raise GlobalStop("total_calls")
        if self.cost + RESERVE_USD > COST_LIMIT_USD:
            raise GlobalStop("cost_reserve")
        if TOTAL_SECONDS - (time.perf_counter() - self.started) < CALL_TIMEOUT:
            raise GlobalStop("total_time")
        if len(prompt) > PROMPT_CHAR_LIMIT:
            raise RunInvalid(f"prompt_too_long:{len(prompt)}")
        self.calls += 1
        call_dir = self.run_dir / f"{len(self.run_calls) + 1:03d}-{role}-{re.sub(r'[^0-9A-Za-z.]', '_', node)}"
        call_dir.mkdir()
        (call_dir / "prompt.txt").write_text(prompt, encoding="utf-8", newline="\n")
        started = time.perf_counter()
        record, text = self.backend(prompt, call_dir)
        record.update(role=role, node=node, prompt_chars=len(prompt), prompt_sha256=sha(prompt),
                      wall_seconds=round(time.perf_counter() - started, 3))
        self.run_calls.append(record)
        dump(call_dir / "call.json", record)
        if record.get("api_usd") is not None:
            self.cost += record["api_usd"]
        if record.get("overage_in_use"):
            self.overage_calls += 1
            self.overage_cost += record.get("api_usd") or 0.0
        return text


def live_backend(prompt, call_dir):
    name = f"ai-night-shift-qt-{uuid.uuid4().hex[:12]}"
    try:
        proc = subprocess.run([*docker_base(name), *cli_args(prompt)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=CALL_TIMEOUT, env=child_env(),
                              stdin=subprocess.DEVNULL, check=False)
        out, err, code, timed_out = proc.stdout, proc.stderr, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30, check=False)
        out, err, code, timed_out = (exc.stdout or ""), (exc.stderr or ""), None, True
        out = out.decode("utf-8", "replace") if isinstance(out, bytes) else out
        err = err.decode("utf-8", "replace") if isinstance(err, bytes) else err
    (call_dir / "stream.jsonl").write_text(out, encoding="utf-8", newline="\n")
    (call_dir / "stderr.txt").write_text(err, encoding="utf-8", newline="\n")
    info = parse_stream(out)
    record = {"returncode": code, "timed_out": timed_out, "raw_sha256": sha(out), **info}
    dump(call_dir / "call.json", record)  # 停止判定の前に保存する
    # 追加利用は QT-P01 に限り人間が許可した（2026-12-09）。検出しても止めず、記録だけする。
    if set(info["rate_limit_statuses"]) - {"allowed", "allowed_warning"}:
        raise GlobalStop(f"usage_limit:{info['rate_limit_statuses']}")
    failed_text = err + (info["text"] or "" if info["is_error"] or not info["has_result"] else "")
    if (code != 0 or info["is_error"] or not info["has_result"]) and LIMIT_TEXT.search(failed_text):
        raise GlobalStop("usage_limit_or_auth_error")
    if info["tool_uses"] or info["init_mcp_servers"]:
        raise GlobalStop("tool_or_mcp_available")
    if info["has_result"] and (info["models"] != [MODEL] or info["init_model"] != MODEL):
        raise GlobalStop(f"model_mismatch:{info['models']}:{info['init_model']}")
    if info["init_version"] not in (None, EXPECTED_CLI_VERSION) or info["permission_mode"] not in (None, "dontAsk"):
        raise GlobalStop("unexpected_cli_or_permission")
    if timed_out or code != 0 or not info["has_result"] or info["is_error"] or info["subtype"] != "success":
        raise RunInvalid("timeout" if timed_out else "cli_error")
    if info["api_usd"] is None or info["api_usd"] > RESERVE_USD:
        raise GlobalStop("usage_missing_or_over_reserve")
    prompt_tokens = info["tokens"]["input"] + info["tokens"]["cache_read"] + info["tokens"]["cache_write"]
    if prompt_tokens > 100_000:
        raise GlobalStop("prompt_over_100k_price_tier")
    return record, info["text"]


# ---------------------------------------------------------------- 模擬モデル（通し試験用）

def mock_backend_for(task_id):
    """役割に応じた決まった応答を返す。C の検証不合格・再試行・強制分割・深さ2を一度ずつ通す。"""
    final = json.dumps(design.answer(task_id) if task_id == "T1"
                       else {"schedule": [{"session": k, "day": d, "slot": s, "room": r}
                                          for k, (d, s, r) in design.T2_REFERENCE.items()]}, ensure_ascii=False)
    fails = {}

    def backend(prompt, call_dir):
        role, node = call_dir.name.split("-", 2)[1:]
        node = node.replace("_", ".")
        reqs = re.findall(r"^- (R\d+): ", prompt.split("## 要件", 1)[-1].split("=====", 1)[0], re.M)
        data = sorted(set(re.findall(r"^### (D\d+) ", prompt, re.M)))
        half = max(1, len(reqs) // 2)
        children = lambda p: [
            {"id": f"{p}1", "goal": "前半", "requirement_ids": reqs[:half], "data_ids": data, "depends_on": [], "output": "途中結果"},
            {"id": f"{p}2", "goal": "後半", "requirement_ids": reqs[half:], "data_ids": data, "depends_on": [f"{p}1"], "output": "途中結果"}]
        if role in ("direct", "integrate") and node == "N" or role == "execute" and node == "N":
            text = final
        elif role.startswith("plan"):
            text = json.dumps({"steps": children("W")}, ensure_ascii=False)
        elif role.startswith("decide"):
            split = node == "N" or "decision は \"split\"" in prompt
            text = json.dumps({"observations": {"parts": True, "stages": True, "volume": split},
                               "decision": "split" if split else "execute", "reason": "模擬",
                               "children": children("C") if split else []}, ensure_ascii=False)
        elif role == "verify":
            fails[node] = fails.get(node, 0) + 1
            bad = node == "N.C2" and fails[node] <= 2
            text = json.dumps({"pass": not bad, "problems": [{"requirement_id": "R1", "detail": "模擬の指摘"}] if bad else []})
        else:
            text = json.dumps({"result": f"模擬の成果物 {node}", "notes": ""}, ensure_ascii=False)
        (call_dir / "response.txt").write_text(text, encoding="utf-8", newline="\n")
        return {"mock": True, "api_usd": 0.0, "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}}, text

    return backend


# ---------------------------------------------------------------- 実行

def locked_revision():
    """事前登録の固定: 対象ファイルが HEAD と一致し、未コミットの変更がないこと。"""
    status = subprocess.run(["git", "status", "--porcelain", "--", str(HERE), str(ROOT / "docs/research")],
                            capture_output=True, text=True, cwd=ROOT, check=True).stdout
    if status.strip():
        raise GlobalStop("実験条件が未コミットです。承認済みの版をコミットしてから実行してください。")
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=True).stdout.strip()
    return head, {name: sha((HERE / name).read_text(encoding="utf-8")) for name in PINNED}


def execute(mode, billing=None):
    stamp = datetime.now(JST).strftime("%Y%m%d-%H%M%S")
    out = RESULTS / ("qt-pilot-01" if mode == "live" else "qt-pilot-01-dry") / stamp
    out.mkdir(parents=True)
    progress = {"mode": mode, "started_jst": now(), "runs": [], "stop": None, "invalid_runs": 0,
                "limits": {"per_run_calls": LIMITS, "total_calls": TOTAL_CALLS, "cost_limit_usd": COST_LIMIT_USD,
                           "reserve_usd": RESERVE_USD, "call_timeout": CALL_TIMEOUT, "total_seconds": TOTAL_SECONDS,
                           "max_output_tokens": MAX_OUTPUT_TOKENS, "model": MODEL, "effort": EFFORT}}
    if mode == "live":
        progress["billing_permission"] = billing
        progress["revision"], progress["pinned_sha256"] = locked_revision()
        progress["environment"] = preflight()
    dump(out / "progress.json", progress)
    session = Session(out, live_backend if mode == "live" else None)
    for rep, task_id, method in SCHEDULE:
        run_id = f"r{rep}-{task_id}-{method}"
        if session.calls + LIMITS[method] > TOTAL_CALLS:
            progress["stop"] = "total_calls_before_run"
            break
        if mode != "live":
            session.backend = mock_backend_for(task_id)
        session.begin(run_id)
        started = time.perf_counter()
        status = "completed"
        try:
            result = run_method(method, design.public(task_id), session)
        except RunInvalid as exc:
            result, status = {"final_text": None, "trace": None, "failure": str(exc), "calls": None}, "invalid"
            progress["invalid_runs"] += 1
        except GlobalStop as exc:
            result, status = {"final_text": None, "trace": None, "failure": str(exc), "calls": None}, "stopped"
            progress["stop"] = str(exc)
        record = {"run_id": run_id, "rep": rep, "task": task_id, "method": method, "status": status,
                  "wall_seconds": round(time.perf_counter() - started, 3), **result,
                  "call_records": session.run_calls}
        dump(session.run_dir / "run.json", record)
        progress["runs"].append({"run_id": run_id, "status": status, "failure": result.get("failure"),
                                 "calls": len(session.run_calls), "cumulative_calls": session.calls,
                                 "cumulative_api_usd": round(session.cost, 6),
                                 "cumulative_overage_calls": session.overage_calls,
                                 "cumulative_overage_api_usd": round(session.overage_cost, 6)})
        dump(out / "progress.json", progress)
        print(run_id, status, result.get("failure"), len(session.run_calls), f"USD {session.cost:.4f}", flush=True)
        if progress["stop"] or progress["invalid_runs"] > MAX_INVALID_RUNS:
            progress["stop"] = progress["stop"] or "too_many_invalid_runs"
            break
    progress.update(finished_jst=now(), elapsed_seconds=round(time.perf_counter() - session.started, 3),
                    total_calls=session.calls, total_api_usd=round(session.cost, 6),
                    overage_calls=session.overage_calls, overage_api_usd=round(session.overage_cost, 6),
                    actual_extra_charge="未確認（CLIの記録からは算出できない。本人が Settings→Usage で確認する）")
    dump(out / "progress.json", progress)
    return out


# ---------------------------------------------------------------- 採点と集計

def summarize(out):
    rows = []
    for path in sorted(Path(out).glob("*/run.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        calls = run["call_records"]
        tokens = {k: sum(c.get("tokens", {}).get(k, 0) for c in calls) for k in PRICE}
        graded = design.grade(run["task"], run["final_text"]) if run["status"] == "completed" else None
        rows.append({
            "run_id": run["run_id"], "task": run["task"], "method": run["method"], "status": run["status"],
            "failure": run.get("failure"), "calls": len(calls), "wall_seconds": run["wall_seconds"],
            "tokens": tokens, "thinking_tokens": sum(c.get("thinking_tokens") or 0 for c in calls),
            "api_usd": round(sum(c.get("api_usd") or 0 for c in calls), 6),
            "max_prompt_chars": max((c["prompt_chars"] for c in calls), default=0),
            "roles": {r: sum(c["role"] == r for c in calls) for r in sorted({c["role"] for c in calls})},
            "tree": tree_stats(run.get("trace")), "grade": graded})
    groups = {}
    for row in rows:
        groups.setdefault(f"{row['task']}-{row['method']}", []).append(row)
    table = []
    for key, items in sorted(groups.items()):
        valid = [r for r in items if r["grade"] is not None]
        mean = lambda f: round(sum(f(r) for r in valid) / len(valid), 3) if valid else None
        table.append({"group": key, "runs": len(items), "valid": len(valid),
                      "all_correct": sum(r["grade"]["all_correct"] for r in valid),
                      "requirement_rate": mean(lambda r: r["grade"]["requirement_rate"]),
                      "calls": mean(lambda r: r["calls"]), "max_depth": max((r["tree"]["max_depth"] for r in valid), default=None),
                      "output_tokens": mean(lambda r: r["tokens"]["output"]),
                      "prompt_tokens": mean(lambda r: r["tokens"]["input"] + r["tokens"]["cache_read"] + r["tokens"]["cache_write"]),
                      "api_usd": mean(lambda r: r["api_usd"]), "wall_seconds": mean(lambda r: r["wall_seconds"])})
    human = Path(out) / "human_time.json"
    summary = {"runs": rows, "groups": table,
               "human_time": json.loads(human.read_text(encoding="utf-8")) if human.exists() else None}
    dump(Path(out) / "summary.json", summary)
    cols = ["group", "runs", "valid", "all_correct", "requirement_rate", "calls", "max_depth",
            "prompt_tokens", "output_tokens", "api_usd", "wall_seconds"]
    print("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols))
    for row in table:
        print("| " + " | ".join(str(row[c]) for c in cols) + " |")
    return summary


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("preflight")
    sub.add_parser("dry-run")
    live = sub.add_parser("live")
    billing = live.add_mutually_exclusive_group()
    billing.add_argument("--usage-credits-off", action="store_true",
                         help="本人が Settings→Usage で Usage credits の無効を確認した")
    billing.add_argument("--allow-usage-credits-for-qt-p01", action="store_true",
                         help="人間が QT-P01 に限り追加利用を許可した")
    live.add_argument("--approved", action="store_true", help="人間が実験条件と上限を承認した")
    summ = sub.add_parser("summarize")
    summ.add_argument("folder")
    args = parser.parse_args()
    if args.mode == "preflight":
        print(json.dumps(preflight(), ensure_ascii=False, indent=1))
    elif args.mode == "dry-run":
        summarize(execute("dry"))
    elif args.mode == "live":
        if not args.approved or not (args.usage_credits_off or args.allow_usage_credits_for_qt_p01):
            sys.exit("実機実行には --approved と、--usage-credits-off または --allow-usage-credits-for-qt-p01 が必要です。")
        billing = "usage_credits_off" if args.usage_credits_off else "usage_credits_allowed_for_qt_p01"
        summarize(execute("live", billing))
    else:
        summarize(args.folder)


if __name__ == "__main__":
    main()
