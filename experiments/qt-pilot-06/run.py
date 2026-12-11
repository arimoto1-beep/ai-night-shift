"""予備実験 QT-P06 の実行・記録・集計（検証方法の比較）。

  python -B run.py preflight             モデルを呼ばずに Docker・CLI・認証方式を確認する
  python -B run.py stage0                段階0: QT-P03〜QT-P05 の生ログの分析（モデル呼び出し0）
  python -B run.py dry-run               模擬モデルで段階1を通す（モデル呼び出し0）
  python -B run.py live --allow-usage-credits-for-qt-p06 --approved
                                         人間の承認後に限り Haiku を呼ぶ。段階1（題材40件 × V0・V1・V2 × 2回）
  python -B run.py summarize 結果フォルダ  採点と集計

QT-P05（タグ research/qt-pilot-05）の run.py を複製し、呼び出し・上限・記録・effort の証跡の部分をそのまま使った
（QT-P06 計画書 §7・§8、2026-12-11 承認）。effort は全件 medium。上限は300回・API換算1.5 USD・処理時間3時間。
呼ぶ順: 1回目を全題材で行ってから2回目を行う。各回の題材の順は乱数（種を固定）で決め、題材ごとに方式の順を入れ替える。
標準入力の事前確認は、実行環境（固定イメージ・CLI の版）が QT-P05 と同じため繰り返さない（承認済み）。
指示の受け渡し、停止規則、5時間の利用枠の扱い、追加利用中の rejected の扱いは QT-P05 と同じ。
"""

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import corpus
import evaluate
import methods

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "results"
JST = timezone(timedelta(hours=9))

MODEL = "claude-haiku-5-5"
EFFORT = "medium"           # QT-P01〜QT-P05 と同じ（承認 2026-12-11。全役割 medium の CT を基本方式として維持）
CLI_IMAGE = "sha256:02ddedacf8dc79f1402df822f09699fc3be6d18bd93e0140b4d18b39fa57806b"
AUTH_VOLUME = "ai-lab-claude-auth"
EXPECTED_CLI_VERSION = "2.1.302"
MAX_OUTPUT_TOKENS = 32000
CALL_TIMEOUT = 300          # 秒
CAPS = {"calls": 300, "usd": 1.5, "seconds": 3 * 3600}  # 人間の承認 2026-12-11（QT-P06）。秒は待機を除く処理時間
RESERVE_USD = 0.05          # 1呼び出しの留保
CLI_BUDGET_USD = "0.10"
PROMPT_CHAR_LIMIT = 200_000
OLD_PROMPT_CHAR_LIMIT = 24_000
PROMPT_TOKEN_STOP = 100_000      # 入力10万トークン超は価格帯が変わるため全体を止める
MAX_INVALID_CALLS = 4       # 無効な呼び出しがこれを超えたら全体を止める
WINDOW_PAUSE_AT = 0.8       # 5時間の利用枠の消費率がこれ以上なら新規呼び出しを止めて回復を待つ
WINDOW_MARGIN = 120         # 回復時刻の後に置く余裕（秒）
WINDOW_UNKNOWN_WAIT = 1800  # 回復時刻が分からないときの待機（秒）
MAX_TOTAL_WAIT = 12 * 3600  # 待機の合計の上限。超えたら全体を止める
LIMIT_TEXT = re.compile(r"rate.?limit|usage limit|hit your limit|too many requests|overage|usage credits|"
                        r"authentication|oauth|unauthorized|not logged in|please run /login", re.I)
PRICE = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.20}  # USD/100万トークン（1h書込を仮定）
BILLING_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
               "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
PINNED = ("corpus.py", "methods.py", "run.py", "evaluate.py", "truth.json")
REPS = 2
SEED = 20261211             # 呼ぶ順の乱数の種（計画書 §4）
DEBUG_LINE = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z \[[A-Z]+\] ")
DEBUG_KEEP = re.compile(r"effort|output_config|\[API REQUEST\]|API error|Error in API request|per_turn", re.I)
EFFORT_REJECTED = "rejected output_config.effort"
SECRET = re.compile(r"sk-ant-[A-Za-z0-9_-]+")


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

def docker_base(name=None, stdin=False):
    cmd = ["docker", "run", "--rm"]
    if stdin:
        cmd.append("-i")  # 指示を標準入力で渡す（承認 2026-12-10）
    if name:
        cmd += ["--name", name]
    return cmd + ["--user", "1000:1000", "--read-only", "--network", "bridge", "--cap-drop", "ALL",
                  "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:rw,nosuid,size=256m",
                  "--tmpfs", "/home/lab/.cache:rw,nosuid,size=128m",
                  "--mount", f"type=volume,source={AUTH_VOLUME},target=/home/lab/.claude",
                  "--env", f"CLAUDE_CODE_MAX_OUTPUT_TOKENS={MAX_OUTPUT_TOKENS}",
                  "--env", "CLAUDE_CODE_MAX_RETRIES=0", "--env", "DISABLE_AUTO_COMPACT=1",
                  CLI_IMAGE, "claude"]


def cli_args(effort=EFFORT):
    """指示は標準入力から読ませる。effort と debug ログ以外の引数は QT-P04 と同じ。
    debug ログは標準エラーに出し、live_backend で effort と API リクエストの行だけを残す。"""
    return ["-p", "--model", MODEL, "--effort", effort, "--debug-file", "/dev/stderr",
            "--output-format", "stream-json", "--verbose",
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
    windows = {}
    for info in limits:
        for name, w in (info.get("unifiedWindows") or {}).items():
            if isinstance(w, dict) and isinstance(w.get("utilization"), (int, float)):
                windows[name] = {"utilization": w["utilization"], "resets_at": w.get("resetsAt")}
    return {
        "rate_limit_statuses": sorted({str(i.get("status")) for i in limits}),
        "overage_in_use": any(i.get("isUsingOverage") is True for i in limits),
        "overage_status": sorted({str(i.get("overageStatus")) for i in limits if "overageStatus" in i}),
        "max_window_utilization": max((w["utilization"] for w in windows.values()), default=None),
        "windows": windows,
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
        "per_turn_effort_active": init.get("per_turn_effort_active"),
        "per_turn_effort_changed": any(e.get("type") == "system" and e.get("subtype") == "per_turn_effort_changed"
                                       for e in events),
        "models": sorted(usage),
        "tool_uses": tool_uses,
        "tokens": tokens,
        "thinking_tokens": details.get("thinking_tokens"),
        "api_usd": round(sum(tokens[k] * PRICE[k] for k in PRICE) / 1_000_000, 8) if usage else None,
        "cli_reported_usd": (result or {}).get("total_cost_usd"),
        "num_turns": (result or {}).get("num_turns"),
    }


def split_stderr(err):
    """標準エラーを debug ログとそれ以外に分ける。debug ログは effort と API リクエストの行だけを返す。"""
    debug, other = [], []
    for line in err.splitlines():
        (debug if DEBUG_LINE.match(line) else other).append(line)
    kept = [SECRET.sub("[REDACTED]", line) for line in debug if DEBUG_KEEP.search(line)]
    evidence = {"debug_lines": len(debug),
                "api_requests": sum("[API REQUEST] /v1/messages" in line for line in debug),
                "effort_rejected": any(EFFORT_REJECTED in line for line in debug)}
    return "\n".join(other), kept, evidence


def prompt_tokens(record):
    t = record.get("tokens") or {}
    return t.get("input", 0) + t.get("cache_read", 0) + t.get("cache_write", 0)


# ---------------------------------------------------------------- 呼び出しの記録と上限

class Session:
    """全実行で共有する上限と、呼び出しごとの記録。利用枠の回復待ちは処理時間に含めない。"""

    def __init__(self, out, backend, caps=None, sleep=time.sleep, clock=time.time):
        self.out, self.backend = out, backend
        self.caps = caps or CAPS
        self.sleep, self.clock = sleep, clock
        self.started = time.perf_counter()
        self.calls, self.cost = 0, 0.0
        self.overage_calls, self.overage_cost = 0, 0.0
        self.waited, self.waits, self.pause = 0.0, [], None
        self.run_dir, self.run_calls, self.run_waited = None, [], 0.0
        self.method = None

    def processing_seconds(self):
        return time.perf_counter() - self.started - self.waited

    def begin(self, run_id, method=None):
        self.run_dir = self.out / run_id
        self.run_dir.mkdir(parents=True)
        self.run_calls, self.run_waited = [], 0.0
        self.method = method

    def _wait_for_window(self):
        """前の呼び出しで5時間枠が閾値以上だったら、回復時刻まで新規呼び出しを止める。"""
        if not self.pause:
            return
        info, self.pause = self.pause, None
        resets = info.get("resets_at")
        seconds = (resets - self.clock() + WINDOW_MARGIN) if isinstance(resets, (int, float)) else WINDOW_UNKNOWN_WAIT
        seconds = max(0.0, seconds)
        if self.waited + seconds > MAX_TOTAL_WAIT:
            raise GlobalStop("window_wait_over_limit")
        entry = {"started_jst": now(), "planned_seconds": round(seconds, 1), "utilization": info.get("utilization"),
                 "resets_at": resets, "after_call": self.calls, "run": self.run_dir.name if self.run_dir else None}
        print("pause", json.dumps(entry, ensure_ascii=False), flush=True)
        began = time.perf_counter()
        self.sleep(seconds)
        entry["waited_seconds"] = round(time.perf_counter() - began, 1)
        self.waited += entry["waited_seconds"]
        self.run_waited += entry["waited_seconds"]
        self.waits.append(entry)

    def __call__(self, role, prompt, node, effort=None):
        """呼び出しの effort は全件 medium。"""
        effort = effort or EFFORT
        self._wait_for_window()
        if self.calls >= self.caps["calls"]:
            raise GlobalStop("total_calls")
        if self.cost + RESERVE_USD > self.caps["usd"]:
            raise GlobalStop("cost_reserve")
        if self.caps["seconds"] - self.processing_seconds() < CALL_TIMEOUT:
            raise GlobalStop("total_time")
        if len(prompt) > PROMPT_CHAR_LIMIT:
            raise RunInvalid(f"prompt_too_long:{len(prompt)}")
        self.calls += 1
        call_dir = self.run_dir / f"{len(self.run_calls) + 1:03d}-{role}-{re.sub(r'[^0-9A-Za-z.]', '_', node)}"
        call_dir.mkdir()
        (call_dir / "prompt.txt").write_text(prompt, encoding="utf-8", newline="\n")
        started = time.perf_counter()
        record, text = self.backend(prompt, call_dir, effort)
        record.update(role=role, node=node, effort_requested=effort, prompt_chars=len(prompt), prompt_sha256=sha(prompt),
                      over_old_limit=len(prompt) > OLD_PROMPT_CHAR_LIMIT,
                      wall_seconds=round(time.perf_counter() - started, 3))
        self.run_calls.append(record)
        dump(call_dir / "call.json", record)
        if record.get("api_usd") is not None:
            self.cost += record["api_usd"]
        if record.get("overage_in_use"):
            self.overage_calls += 1
            self.overage_cost += record.get("api_usd") or 0.0
        five = (record.get("windows") or {}).get("five_hour")
        if five and five["utilization"] >= WINDOW_PAUSE_AT:
            self.pause = five
        return text


def live_backend(prompt, call_dir, effort=EFFORT):
    name = f"ai-night-shift-qt-{uuid.uuid4().hex[:12]}"
    command = [*docker_base(name, stdin=True), *cli_args(effort)]
    try:
        proc = subprocess.run(command, input=prompt, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=CALL_TIMEOUT, env=child_env(),
                              check=False)
        out, err, code, timed_out = proc.stdout, proc.stderr, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30, check=False)
        out, err, code, timed_out = (exc.stdout or ""), (exc.stderr or ""), None, True
        out = out.decode("utf-8", "replace") if isinstance(out, bytes) else out
        err = err.decode("utf-8", "replace") if isinstance(err, bytes) else err
    err, kept, evidence = split_stderr(err)
    (call_dir / "stream.jsonl").write_text(out, encoding="utf-8", newline="\n")
    (call_dir / "stderr.txt").write_text(err, encoding="utf-8", newline="\n")
    (call_dir / "debug_effort.txt").write_text("\n".join(kept), encoding="utf-8", newline="\n")
    info = parse_stream(out)
    record = {"returncode": code, "timed_out": timed_out, "raw_sha256": sha(out), "transport": "stdin",
              "effort_argument": effort, **evidence, **info}
    # 追加利用は QT-P06 でも人間が許可した（2026-12-11）。rejected でも追加利用が使用中かつ許可なら記録して続ける。
    # 追加利用なしの rejected と、その他の想定外の状態では全体を止める。
    unexpected = set(info["rate_limit_statuses"]) - {"allowed", "allowed_warning"}
    overage_ok = info["overage_in_use"] and info["overage_status"] == ["allowed"]
    record["rejected_with_overage"] = unexpected == {"rejected"} and overage_ok
    dump(call_dir / "call.json", record)  # 停止判定の前に保存する
    if unexpected and not record["rejected_with_overage"]:
        raise GlobalStop(f"usage_limit:{info['rate_limit_statuses']}")
    failed_text = err + (info["text"] or "" if info["is_error"] or not info["has_result"] else "")
    if (code != 0 or info["is_error"] or not info["has_result"]) and LIMIT_TEXT.search(failed_text):
        raise GlobalStop("usage_limit_or_auth_error")
    if info["tool_uses"] or info["init_mcp_servers"] or info["init_tools"]:
        raise GlobalStop("tool_or_mcp_available")
    if evidence["effort_rejected"]:
        raise GlobalStop("effort_rejected")  # effort が外れた呼び出しは条件を満たさない（QT-P05 と同じ）
    if info["has_result"] and not evidence["debug_lines"]:
        raise GlobalStop("debug_log_missing")  # 拒否の有無を確かめられない
    if info["has_result"] and (info["models"] != [MODEL] or info["init_model"] != MODEL):
        raise GlobalStop(f"model_mismatch:{info['models']}:{info['init_model']}")
    if info["init_version"] not in (None, EXPECTED_CLI_VERSION) or info["permission_mode"] not in (None, "dontAsk"):
        raise GlobalStop("unexpected_cli_or_permission")
    if timed_out or code != 0 or not info["has_result"] or info["is_error"] or info["subtype"] != "success":
        raise RunInvalid("timeout" if timed_out else "cli_error")
    if info["api_usd"] is None or info["api_usd"] > RESERVE_USD:
        raise GlobalStop("usage_missing_or_over_reserve")
    if prompt_tokens(info) > PROMPT_TOKEN_STOP:
        raise GlobalStop("prompt_over_100k_price_tier")
    return record, info["text"]


# ---------------------------------------------------------------- 模擬モデル（通し試験用）

def mock_backend(prompt, call_dir, effort=EFFORT):
    """決まった応答を返す。V0 は P18 を含む成果物を不合格にし、V1・V2 は合格にする（集計の通し試験用）。"""
    output = prompt.split(corpus.OUTPUT_MARK, 1)[1]
    structured = "===== 確認項目 =====" in prompt
    bad = "P18" in output and not structured
    value = {"pass": not bad, "problems": [{"requirement_id": "R4", "cause": "内容", "detail": "P18 の値が誤り"}] if bad else []}
    if structured:
        value["checks"] = [{"item": 1, "ok": True, "note": "模擬"}]
    text = json.dumps(value, ensure_ascii=False)
    (call_dir / "response.txt").write_text(text, encoding="utf-8", newline="\n")
    thinking = len(prompt) // (200 if structured else 100)
    record = {"mock": True, "api_usd": 0.0, "text": text, "thinking_tokens": thinking,
              "tokens": {"input": len(prompt) // 2, "output": thinking + len(text), "cache_read": 0, "cache_write": 0},
              "effort_argument": effort, "debug_lines": 1, "api_requests": 1, "effort_rejected": False,
              "per_turn_effort_active": True, "per_turn_effort_changed": False}
    return record, text


# ---------------------------------------------------------------- 実行

def locked_revision():
    """事前登録の固定: 対象ファイルが HEAD と一致し、未コミットの変更がないこと。"""
    status = subprocess.run(["git", "status", "--porcelain", "--", str(HERE), str(ROOT / "docs/research")],
                            capture_output=True, text=True, cwd=ROOT, check=True).stdout
    if status.strip():
        raise GlobalStop("実験条件が未コミットです。承認済みの版をコミットしてから実行してください。")
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=True).stdout.strip()
    return head, {name: sha((HERE / name).read_text(encoding="utf-8")) for name in PINNED}


def plan(item_ids, seed=SEED):
    """[(回, 題材, 方式)]。1回目を全題材で行ってから2回目。題材ごとに方式の順を入れ替える。"""
    rng = random.Random(seed)
    out = []
    for rep in range(1, REPS + 1):
        order = list(item_ids)
        rng.shuffle(order)
        for k, item in enumerate(order):
            shift = (k + rep) % len(methods.METHODS)
            for m in methods.METHODS[shift:] + methods.METHODS[:shift]:
                out.append((rep, item, m))
    return out


def execute(mode, billing=None, items=None):
    stamp = datetime.now(JST).strftime("%Y%m%d-%H%M%S")
    out = RESULTS / ("qt-pilot-06" if mode == "live" else "qt-pilot-06-dry") / stamp
    out.mkdir(parents=True)
    items = items or corpus.load_all()
    by_id = {i["id"]: i for i in items}
    schedule = plan(list(by_id))
    progress = {"mode": mode, "started_jst": now(), "stop": None,
                "limits": {"caps": CAPS, "reserve_usd": RESERVE_USD, "call_timeout": CALL_TIMEOUT,
                           "max_invalid_calls": MAX_INVALID_CALLS, "prompt_char_limit": PROMPT_CHAR_LIMIT,
                           "window_pause_at": WINDOW_PAUSE_AT, "max_total_wait": MAX_TOTAL_WAIT,
                           "max_output_tokens": MAX_OUTPUT_TOKENS, "model": MODEL, "effort": EFFORT,
                           "reps": REPS, "seed": SEED, "methods": methods.METHODS, "transport": "stdin",
                           "debug_log": "--debug-file /dev/stderr（effort と API リクエストの行だけ保存）"},
                "corpus": [corpus.public_view(i) for i in items],
                "plan": [f"r{rep}/{item}/{m}" for rep, item, m in schedule]}
    if mode == "live":
        progress["billing_permission"] = billing
        progress["revision"], progress["pinned_sha256"] = locked_revision()
        progress["environment"] = preflight()
    dump(out / "progress.json", progress)
    session = Session(out, live_backend if mode == "live" else mock_backend)
    session.begin("stage1")
    rows, invalid = [], 0
    started = time.perf_counter()
    for rep, item_id, method in schedule:
        item = by_id[item_id]
        prompt = methods.build_prompt(method, item["contract"], item["output"], item["final"])
        row = {"rep": rep, "item": item_id, "method": method, "prompt_sha256": sha(prompt)}
        try:
            row["text"] = session("verify", prompt, f"{item_id}-{method}-r{rep}")
            row["call"] = len(session.run_calls) - 1
        except RunInvalid as exc:
            row["invalid"] = str(exc)
            invalid += 1
        except GlobalStop as exc:
            progress["stop"] = str(exc)
            break
        rows.append(row)
        if len(rows) % 12 == 0:
            print(len(rows), f"USD {session.cost:.4f}", f"wait {session.waited:.0f}s", flush=True)
            dump(out / "stage1" / "stage.json", {"rows": rows, "invalid_calls": invalid, "call_records": session.run_calls})
        if invalid > MAX_INVALID_CALLS:
            progress["stop"] = "too_many_invalid_calls"
            break
    dump(out / "stage1" / "stage.json", {"rows": rows, "invalid_calls": invalid, "call_records": session.run_calls,
                                         "wall_seconds": round(time.perf_counter() - started, 3)})
    progress.update(finished_jst=now(), calls=session.calls, invalid_calls=invalid,
                    total_api_usd=round(session.cost, 6), overage_calls=session.overage_calls,
                    overage_api_usd=round(session.overage_cost, 6),
                    processing_seconds=round(session.processing_seconds(), 1),
                    wait_seconds=round(session.waited, 1), waits=session.waits,
                    actual_extra_charge="未確認（CLIの記録からは算出できない。本人が Settings→Usage で確認する）")
    dump(out / "progress.json", progress)
    return out


# ---------------------------------------------------------------- 段階0（既存ログの分析）

RECOMPUTE = re.compile(r"\d\s*[×xX*＊]\s*\d|\d\s*[−\-+＋]\s*\d[\d,]*\s*[=＝]|[=＝]\s*\d")


def kind_of(node, reqs, output):
    if node == "N":
        return "final"
    if set(reqs) <= {"R1", "R2"}:
        return "judge"
    if reqs == ["R4"] and re.search(r'"(S\d{3}|H\d\d)"', output) and re.search(r"単価|price", output):
        return "price"
    return "aggregate"


def stage0():
    """検証担当の思考と、同じノードの成果物を作った担当（直前の実行・統合）の思考の比を、仕事の種類ごとに集計する。
    不合格の応答のうち、値を計算し直した記述（掛け算・差の式など）を含むものの割合も数える。"""
    by_kind, by_pilot, fails = {}, {}, {"responses": 0, "with_recompute": 0}
    for pilot, base in corpus.SOURCES.items():
        for run_dir in sorted(p for p in base.glob("r*-*") if not p.name.endswith("-A")):
            last = {}
            for d in sorted(p for p in run_dir.iterdir() if p.is_dir()):
                c = json.loads((d / "call.json").read_text(encoding="utf-8"))
                if c["role"] in ("execute", "integrate"):
                    last[c["node"]] = c
                    continue
                if c["role"] != "verify":
                    continue
                prompt = (d / "prompt.txt").read_text(encoding="utf-8")
                contract, output, _ = corpus.split_prompt(prompt)
                kind = kind_of(c["node"], [r for r, _ in methods.requirements(contract)], output)
                v = methods.parse_verdict(c.get("text"))
                if not v["pass"]:
                    fails["responses"] += 1
                    fails["with_recompute"] += any(RECOMPUTE.search(p["detail"]) for p in v["problems"])
                prod = last.get(c["node"])
                if prod and prod.get("thinking_tokens") and c.get("thinking_tokens") is not None:
                    ratio = c["thinking_tokens"] / prod["thinking_tokens"]
                    by_kind.setdefault(kind, []).append(ratio)
                    by_pilot.setdefault(pilot, []).append(ratio)
    summary = lambda xs: {"calls": len(xs), "median": round(evaluate._median(xs), 3),
                          "over_1": sum(x > 1 for x in xs)}
    result = {"thinking_ratio_by_kind": {k: summary(v) for k, v in sorted(by_kind.items())},
              "thinking_ratio_by_pilot": {k: summary(v) for k, v in sorted(by_pilot.items())},
              "failed_responses": fails, "recompute_pattern": RECOMPUTE.pattern}
    dump(HERE / "stage0.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return result


# ---------------------------------------------------------------- 採点と集計

def summarize(out):
    out = Path(out)
    stage = json.loads((out / "stage1" / "stage.json").read_text(encoding="utf-8"))
    progress = json.loads((out / "progress.json").read_text(encoding="utf-8"))
    truth, manual = evaluate.load_truth(), evaluate.load_manual()
    producers = {c["id"]: c["producer"].get("thinking_tokens") for c in progress["corpus"]}
    calls = stage["call_records"]
    rows = []
    for row in stage["rows"]:
        if "call" not in row:
            continue
        c = calls[row["call"]]
        r = evaluate.judge_call(row["item"], row["method"], row["rep"], row["text"], truth, manual)
        r.update(thinking_tokens=c.get("thinking_tokens"), output_tokens=(c.get("tokens") or {}).get("output"),
                 api_usd=c.get("api_usd"), wall_seconds=c.get("wall_seconds"), producer_thinking=producers.get(row["item"]),
                 effort=c.get("effort_requested"), per_turn_effort_active=c.get("per_turn_effort_active"),
                 effort_rejected=c.get("effort_rejected"), api_requests=c.get("api_requests"))
        rows.append(r)
    mech = {}
    if progress["mode"] in ("live", "dry"):
        for item in corpus.load_all():
            m = methods.mech_checks(item["contract"], item["output"])
            mech[item["id"]] = {"label": truth[item["id"]]["label"], "flagged": not m["ok"], **m}
    summary = {
        "by_method": {m: evaluate.method_stats([r for r in rows if r["method"] == m]) for m in methods.METHODS},
        "by_method_and_kind": {m: {k: evaluate.method_stats([r for r in rows if r["method"] == m and r["kind"] == k])
                                   for k in sorted({r["kind"] for r in rows})} for m in methods.METHODS},
        "improvement": evaluate.improvement(rows),
        "disagreements": evaluate.disagreements(rows),
        "wrong_fix_requests": [{k: r[k] for k in ("item", "method", "rep", "causes")} for r in rows
                               if r["outcome"] == "誤った修正の要求"],
        "mechanical": {"items_flagged": sorted(i for i, m in mech.items() if m["flagged"]),
                       "erroneous_flagged": sum(m["flagged"] for m in mech.values() if m["label"] == "誤りあり"),
                       "correct_flagged": sum(m["flagged"] for m in mech.values() if m["label"] == "正しい"),
                       "detail": mech},
        "effort_evidence": {"calls": len(rows), "effort_not_medium": sum(r["effort"] != EFFORT for r in rows),
                            "per_turn_effort_active_true": sum(r["per_turn_effort_active"] is True for r in rows),
                            "effort_rejected": sum(bool(r["effort_rejected"]) for r in rows),
                            "api_requests_not_one": sum(r["api_requests"] != 1 for r in rows)},
        "rows": rows,
        "progress": {k: progress.get(k) for k in ("mode", "started_jst", "finished_jst", "stop", "calls", "invalid_calls",
                                                  "total_api_usd", "overage_calls", "overage_api_usd",
                                                  "processing_seconds", "wait_seconds", "revision")},
    }
    dump(out / "summary.json", summary)
    cols = ("calls", "detected", "missed", "wrong_reason", "false_rejections", "findings_correct_share",
            "thinking_tokens", "api_usd", "wall_seconds", "thinking_over_producer_median")
    print("| method | " + " | ".join(cols) + " |\n|---|" + "---|" * len(cols))
    for m, s in summary["by_method"].items():
        print(f"| {m} | " + " | ".join(str(s[c]) for c in cols) + " |")
    for m, imp in summary["improvement"].items():
        print(m, "improvement:", imp["improvement"], imp["conditions"])
    return summary


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("preflight")
    sub.add_parser("stage0")
    sub.add_parser("dry-run")
    p = sub.add_parser("live")
    p.add_argument("--allow-usage-credits-for-qt-p06", action="store_true",
                   help="人間が QT-P06 について追加利用を許可した（2026-12-11）")
    p.add_argument("--approved", action="store_true", help="人間が実験条件と上限を承認した")
    summ = sub.add_parser("summarize")
    summ.add_argument("folder")
    args = parser.parse_args()
    if args.mode == "preflight":
        print(json.dumps(preflight(), ensure_ascii=False, indent=1))
    elif args.mode == "stage0":
        stage0()
    elif args.mode == "dry-run":
        summarize(execute("dry"))
    elif args.mode == "live":
        if not args.approved or not args.allow_usage_credits_for_qt_p06:
            sys.exit("実機実行には --approved と --allow-usage-credits-for-qt-p06 が必要です。")
        summarize(execute("live", "usage_credits_allowed_for_qt_p06"))
    else:
        summarize(args.folder)


if __name__ == "__main__":
    main()
