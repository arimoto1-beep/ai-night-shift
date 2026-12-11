"""予備実験 QT-P07 の実行・記録・集計（段階1）。段階0は stage0.py。

  python -B run.py preflight             モデルを呼ばずに Docker・CLI・認証方式を確認する
  python -B run.py dry-run               模擬モデルで段階1を通す（モデル呼び出し0）
  python -B run.py live --allow-usage-credits-for-qt-p07 --approved
                                         人間の承認後に限り Haiku を呼ぶ。CT・CR × 4回（計8実行）
  python -B run.py summarize 結果フォルダ  採点と集計

QT-P05 の run.py（タグ research/qt-pilot-05）を複製し、次を変更した（QT-P07 計画書 §4・§7、2026-12-11 承認）。
  条件を CT・CR にし、各4回、実行順は CT→CR、CR→CT を交互にした。全役割 effort medium。
  QT-P05 の段階1（effort の確認）と段階2（対比較）は行わない（コードは残すが呼ばない）。
  上限は450回・API換算2 USD・処理時間3時間（待機を除く）。追加利用は QT-P07 について許可（2026-12-11）。
  呼び出しの記録、effort の証跡、停止規則、5時間の利用枠の扱い（80%以上なら回復を待って自動で再開）は QT-P05 と同じ。
  集計に、評価項目（計画書 §5）と人間が求めた観点の材料（evaluate.qt_p07）を加えた。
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
import evaluate
from methods import LIMITS, cause_stats, handover_stats, question_stats, run_method, tree_stats

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "results"
JST = timezone(timedelta(hours=9))

MODEL = "claude-haiku-5-5"
EFFORT = "medium"           # 既定の effort（QT-P01〜QT-P04 と同じ）
EFFORTS = {"CT": {}, "CR": {}}  # 条件 → 役割ごとの effort（全役割 medium）
CLI_IMAGE = "sha256:02ddedacf8dc79f1402df822f09699fc3be6d18bd93e0140b4d18b39fa57806b"
AUTH_VOLUME = "ai-lab-claude-auth"
EXPECTED_CLI_VERSION = "2.1.302"
MAX_OUTPUT_TOKENS = 32000
CALL_TIMEOUT = 300          # 秒
APPROVED_CAPS = {"calls": 450, "usd": 2.0, "seconds": 3 * 3600}  # 人間の承認 2026-12-11（QT-P07）。秒は待機を除く処理時間
# 2026-12-11 の中断（results/qt-pilot-07/20261211-202438。CR の common の検査の欠陥）までに使った分。
# 呼び出し52回、API換算0.2302 USD、処理時間は約1,070秒（記録のない打ち切り中の1回を含めて1,100秒と見込む）。
SPENT_BEFORE_RESTART = {"calls": 52, "usd": 0.2302, "seconds": 1100}
CAPS = {k: APPROVED_CAPS[k] - SPENT_BEFORE_RESTART[k] for k in APPROVED_CAPS}  # 再開後の上限は承認の残り
REUSE = {"folder": "20261211-202438", "runs": ("r1-CT",)}  # 中断前に完了した CT（CT のコードは修正で変わらない）
RESERVE_USD = 0.05          # 1呼び出しの留保
CLI_BUDGET_USD = "0.10"
PROMPT_CHAR_LIMIT = 200_000      # 標準入力での受け渡しにした後の安全上の上限（計画書 §6）
OLD_PROMPT_CHAR_LIMIT = 24_000   # QT-P02 までの制限。超えた件数を記録する
PROMPT_TOKEN_STOP = 100_000      # 入力10万トークン超は価格帯が変わるため全体を止める
MAX_INVALID_RUNS = 2        # これを超えたら全体を止める
WINDOW_PAUSE_AT = 0.8       # 5時間の利用枠の消費率がこれ以上なら新規呼び出しを止めて回復を待つ
WINDOW_MARGIN = 120         # 回復時刻の後に置く余裕（秒）
WINDOW_UNKNOWN_WAIT = 1800  # 回復時刻が分からないときの待機（秒）
MAX_TOTAL_WAIT = 12 * 3600  # 待機の合計の上限。超えたら全体を止める
LIMIT_TEXT = re.compile(r"rate.?limit|usage limit|hit your limit|too many requests|overage|usage credits|"
                        r"authentication|oauth|unauthorized|not logged in|please run /login", re.I)
PRICE = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.20}  # USD/100万トークン（1h書込を仮定）
BILLING_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
               "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
PINNED = ("design.py", "methods.py", "run.py", "evaluate.py", "tasks.json")
INSTANCE = design.instance_id(*design.COMPARE_TASK)
ORDER = ("CT", "CR")
REPS = 4
SOURCE = RESULTS / "qt-pilot-04" / "20261210-180012"  # 段階1・2の指示の出典（QT-P04 の CT、Git 管理外）
SOURCE_RUNS = ("r1-CT", "r2-CT", "r3-CT")
STAGE1_SOURCE = ("r1-CT", "003-execute-N.C1")  # 販売の判定。QT-P04 では思考トークン4,780
STAGE1_ORDER = ("low", "medium") * 4
FEEDBACK_MARK = "===== 前回の成果物と検証での指摘 ====="
DEBUG_LINE = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z \[[A-Z]+\] ")
DEBUG_KEEP = re.compile(r"effort|output_config|\[API REQUEST\]|API error|Error in API request|per_turn", re.I)
EFFORT_REJECTED = "rejected output_config.effort"
SECRET = re.compile(r"sk-ant-[A-Za-z0-9_-]+")


def effort_for(method, role):
    return EFFORTS[method].get(role, EFFORT)


def schedule():
    """CT→CR、CR→CT を交互に4回（計画書 §4）。"""
    return [(rep, m) for rep in range(1, REPS + 1) for m in (ORDER if rep % 2 else tuple(reversed(ORDER)))]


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
        """effort を省くと、実行中の条件と役割から決める（段階3）。段階1・2は明示する。"""
        effort = effort or effort_for(self.method or "CT", role)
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
    # 追加利用は QT-P05 でも人間が許可した（2026-12-11）。rejected でも追加利用が使用中かつ許可なら記録して続ける。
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
        raise GlobalStop("effort_rejected")  # effort が外れた呼び出しは条件を満たさない（計画書 §4）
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

def mock_final(inst):
    return json.dumps(inst["answer"], ensure_ascii=False)


def mock_backend_for(inst_id, utilization=None):
    """役割に応じた決まった応答を返す。検証不合格・再試行・強制分割・深さ2と、T の範囲分割、S の表の自動追加を通す。"""
    inst = design.instances()[inst_id]
    final = mock_final(inst)
    fails = {}

    def backend(prompt, call_dir, effort=EFFORT):
        role, node = call_dir.name.split("-", 2)[1:]
        node = node.replace("_", ".")
        body = prompt.split("===== 判断する仕事 =====")[-1]
        reqs = re.findall(r"^- (R\d+): ", body.split("## 要件", 1)[-1].split("=====", 1)[0], re.M)
        data = sorted(set(re.findall(r"^### (D\d+) ", body, re.M)))
        given = re.search(r"「先行作業の成果物」（(.*?)）のうち", prompt)
        given = given[1].split("、") if given else []
        half = max(1, len(reqs) // 2)
        forced = "検証に2回不合格でした" in prompt
        pass_needed = '"input_ids"' in prompt

        responsibility = '"done_when"' in prompt
        if responsibility and "## 要件" not in body:  # CR の子作業: 参考の要件の節から読む
            reqs = re.findall(r"^- (R\d+): ", body.split("## 関係する親の要件", 1)[-1].split("\n## ", 1)[0], re.M) \
                if "## 関係する親の要件" in body else []
            half = max(1, len(reqs) // 2)

        def children(p):
            first = {"id": f"{p}1", "goal": "前半", "requirement_ids": reqs[:half], "data_ids": data,
                     "depends_on": [], "output": "途中結果"}
            second = {"id": f"{p}2", "goal": "後半", "requirement_ids": reqs[half:-1] if responsibility else reqs[half:],
                      "data_ids": data[:-1] if node == "N" else data, "depends_on": [f"{p}1"], "output": "途中結果"}
            if responsibility:
                first["done_when"], second["done_when"] = ["前半の条件"], ["後半の条件"]
            if pass_needed:
                first["input_ids"], second["input_ids"] = [], given
            return [first, second]

        if role in ("direct", "integrate", "execute") and node == "N":
            text = final
        elif role.startswith("decide") and '"q_input"' in prompt:
            yes = {q: {"answer": "yes", "reason": "模擬"} for q in ("q_input", "q_output", "q_simple", "q_capacity")}
            if node == "N":
                yes["q_simple"]["answer"] = "no"
            elif node == "N.C1":
                yes["q_capacity"]["answer"] = "no"
            split = node in ("N", "N.C1") or forced
            value = {"answers": yes, "many_items": node == "N.C1", "input_shortage": "",
                     "children": children("C") if split else []}
            if responsibility:
                value.update(integration=[{"requirement_id": reqs[-1], "reason": "模擬"}] if split and reqs else [],
                             common=[])
            text = json.dumps(value, ensure_ascii=False)
        elif role.startswith("decide"):
            split = node == "N" or forced
            text = json.dumps({"observations": {"parts": True, "stages": True, "volume": split},
                               "decision": "split" if split else "execute", "reason": "模擬",
                               "children": children("C") if split else []}, ensure_ascii=False)
        elif role == "verify":
            fails[node] = fails.get(node, 0) + 1
            bad = node == "N.C2" and fails[node] <= 2
            text = json.dumps({"pass": not bad, "problems": [
                {"requirement_id": "R1", "cause": "内容", "detail": "模擬の指摘"}] if bad else []}, ensure_ascii=False)
        else:
            text = json.dumps({"result": f"模擬の成果物 {node}", "notes": ""}, ensure_ascii=False)
        (call_dir / "response.txt").write_text(text, encoding="utf-8", newline="\n")
        thinking = len(text) // (2 if effort == "low" else 1)
        record = {"mock": True, "api_usd": 0.0, "text": text, "thinking_tokens": thinking,
                  "tokens": {"input": len(prompt) // 2, "output": thinking + len(text), "cache_read": 0,
                             "cache_write": 0},
                  "effort_argument": effort, "debug_lines": 1, "api_requests": 1, "effort_rejected": False,
                  "per_turn_effort_active": True, "per_turn_effort_changed": False}
        if utilization is not None:
            record["windows"] = {"five_hour": {"utilization": utilization(), "resets_at": None}}
        return record, text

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


def run_all(out, mode, progress, session=None):
    """段階3の6実行。GlobalStop または無効実行の超過で progress["stop"] を設定して戻る。"""
    session = session or Session(out, live_backend if mode == "live" else mock_backend_for(INSTANCE))
    invalid = 0
    for rep, method in schedule():
        run_id = f"r{rep}-{method}"
        if run_id in progress.get("reused_runs", []):
            continue
        if session.calls + LIMITS[method] > CAPS["calls"]:
            progress["stop"] = "total_calls_before_run"
            break
        if mode != "live":
            session.backend = mock_backend_for(INSTANCE)
        session.begin(run_id, method)
        started = time.perf_counter()
        status, result = "completed", {}
        try:
            run_method(method, design.public(INSTANCE), session, result)
        except RunInvalid as exc:
            result.update(final_text=None, failure=str(exc), calls=None)
            status = "invalid"
            # 指示の上限超過は環境の異常ではなく方式の性質なので、停止規則の無効実行には数えない
            if not str(exc).startswith("prompt_too_long"):
                invalid += 1
        except GlobalStop as exc:
            result.update(final_text=None, failure=str(exc), calls=None)
            status = "stopped"
            progress["stop"] = str(exc)
        wall = time.perf_counter() - started
        record = {"run_id": run_id, "instance": INSTANCE, "rep": rep, "method": method, "status": status,
                  "wall_seconds": round(wall, 3), "wait_seconds": round(session.run_waited, 1),
                  "processing_seconds": round(wall - session.run_waited, 3),
                  **result, "call_records": session.run_calls}
        dump(session.run_dir / "run.json", record)
        progress["runs"].append({"run_id": run_id, "status": status, "failure": result.get("failure"),
                                 "calls": len(session.run_calls), "cumulative_calls": session.calls,
                                 "cumulative_api_usd": round(session.cost, 6),
                                 "cumulative_overage_calls": session.overage_calls,
                                 "cumulative_overage_api_usd": round(session.overage_cost, 6),
                                 "cumulative_wait_seconds": round(session.waited, 1)})
        dump(out / "progress.json", progress)
        print(run_id, status, result.get("failure"), len(session.run_calls), f"USD {session.cost:.4f}",
              f"wait {session.waited:.0f}s", flush=True)
        if progress["stop"] or invalid > MAX_INVALID_RUNS:
            progress["stop"] = progress["stop"] or "too_many_invalid_runs"
            break
    progress.update(invalid_runs=invalid, total_calls=session.calls, total_api_usd=round(session.cost, 6),
                    overage_calls=session.overage_calls, overage_api_usd=round(session.overage_cost, 6),
                    processing_seconds=round(session.processing_seconds(), 1),
                    wait_seconds=round(session.waited, 1), waits=session.waits)
    dump(out / "progress.json", progress)
    return session


# ---------------------------------------------------------------- 段階1・段階2

def source_prompts(source=SOURCE):
    """QT-P04 の CT 3実行で実行担当に渡した初回の指示（検証の指摘による再実行を除く）。
    記録した prompt_sha256 と一致することを確かめる。"""
    items = []
    for run_id in SOURCE_RUNS:
        for d in sorted((source / run_id).glob("*-execute-*")):
            prompt = (d / "prompt.txt").read_text(encoding="utf-8")
            call = json.loads((d / "call.json").read_text(encoding="utf-8"))
            if sha(prompt) != call["prompt_sha256"]:
                raise GlobalStop(f"source_prompt_changed:{run_id}/{d.name}")
            if FEEDBACK_MARK in prompt:
                continue
            items.append({"source": f"{run_id}/{d.name}", "node": call["node"], "prompt": prompt,
                          "original": {"thinking_tokens": call.get("thinking_tokens"), "api_usd": call.get("api_usd"),
                                       "output_tokens": (call.get("tokens") or {}).get("output"),
                                       "wall_seconds": call.get("wall_seconds"), "text": call.get("text")}})
    return items


def _stage_calls(session, label, plan, progress):
    """plan は (指示の項目, effort) の並び。無効な呼び出しは記録して続け、MAX_INVALID_RUNS を超えたら止める。"""
    session.begin(label)
    started = time.perf_counter()
    rows, invalid = [], 0
    for index, (item, effort) in enumerate(plan):
        row = {"index": index, "source": item["source"], "node": item["node"], "effort": effort}
        try:
            row["text"] = session("execute", item["prompt"], item["node"], effort=effort)
            row["call"] = len(session.run_calls) - 1
        except RunInvalid as exc:
            row["invalid"] = str(exc)
            invalid += 1
        except GlobalStop as exc:
            progress["stop"] = str(exc)
            break
        rows.append(row)
        if invalid > MAX_INVALID_RUNS:
            progress["stop"] = f"{label}_too_many_invalid_calls"
            break
    wall = time.perf_counter() - started
    record = {"stage": label, "rows": rows, "invalid_calls": invalid, "wall_seconds": round(wall, 3),
              "wait_seconds": round(session.run_waited, 1), "call_records": session.run_calls}
    dump(session.run_dir / "stage.json", record)
    print(label, "calls", len(session.run_calls), "invalid", invalid, f"USD {session.cost:.4f}", flush=True)
    return record


def effort_gate(calls):
    """段階1の合格条件（計画書 §6）。思考トークンの差は判定に使わず、記録だけする。"""
    checks = {
        "all_calls_completed": len(calls) == len(STAGE1_ORDER),
        "argument_matches": all(c.get("effort_argument") == c.get("effort_requested") for c in calls),
        "no_effort_rejection": not any(c.get("effort_rejected") for c in calls),
        "one_api_request_each": all(c.get("api_requests") == 1 for c in calls),
        "debug_log_present": all(c.get("debug_lines") for c in calls),
        "per_turn_effort_active": all(c.get("per_turn_effort_active") is True for c in calls),
        "no_per_turn_effort_change": not any(c.get("per_turn_effort_changed") for c in calls),
    }
    return {"passed": all(checks.values()), "checks": checks}


def run_stages(out, mode, progress, session, source_items):
    """段階1→段階2。段階1が不合格なら progress["stop"] を設定して戻る。"""
    by_source = {i["source"]: i for i in source_items}
    first = by_source["/".join(STAGE1_SOURCE)] if mode == "live" else source_items[0]
    stage1 = _stage_calls(session, "stage1-effort", [(first, e) for e in STAGE1_ORDER], progress)
    gate = effort_gate(stage1["call_records"])
    progress["stage1"] = {**gate, "calls": len(stage1["call_records"])}
    dump(out / "progress.json", progress)
    if progress["stop"]:
        return
    if not gate["passed"]:
        progress["stop"] = "stage1_effort_unconfirmed"
        return
    plan = [(item, e) for n, item in enumerate(source_items)
            for e in (("low", "medium") if n % 2 == 0 else ("medium", "low"))]
    stage2 = _stage_calls(session, "stage2-pairs", plan, progress)
    progress["stage2"] = {"prompts": len(source_items), "calls": len(stage2["call_records"]),
                          "invalid_calls": stage2["invalid_calls"]}
    dump(out / "progress.json", progress)


def mock_source_items():
    """模擬実行用の指示（QT-P04 の生ログがない環境でも通し試験ができるようにする）。"""
    import methods
    task = design.public(INSTANCE)
    root = methods._root(task)
    return [{"source": f"mock/{n}", "node": f"N.C{n}", "prompt": methods.execute_prompt(task, dict(root, id=f"N.C{n}")),
             "original": {"thinking_tokens": 100, "api_usd": 0.0, "output_tokens": 200, "wall_seconds": 1.0,
                          "text": "{}"}} for n in range(1, 5)]


def execute(mode, billing=None, source_items=None):
    stamp = datetime.now(JST).strftime("%Y%m%d-%H%M%S")
    out = RESULTS / ("qt-pilot-07" if mode == "live" else "qt-pilot-07-dry") / stamp
    out.mkdir(parents=True)
    progress = {"mode": mode, "started_jst": now(), "instance": INSTANCE, "runs": [], "stop": None,
                "limits": {"per_run_calls": LIMITS, "caps": CAPS, "reserve_usd": RESERVE_USD,
                           "call_timeout": CALL_TIMEOUT, "max_invalid_runs": MAX_INVALID_RUNS,
                           "prompt_char_limit": PROMPT_CHAR_LIMIT, "old_prompt_char_limit": OLD_PROMPT_CHAR_LIMIT,
                           "window_pause_at": WINDOW_PAUSE_AT, "max_total_wait": MAX_TOTAL_WAIT,
                           "max_output_tokens": MAX_OUTPUT_TOKENS, "model": MODEL, "effort": EFFORT,
                           "efforts": EFFORTS, "stage1_source": "/".join(STAGE1_SOURCE),
                           "stage1_order": STAGE1_ORDER, "debug_log": "--debug-file /dev/stderr（effort と API リクエストの行だけ保存）",
                           "transport": "stdin"}}
    if mode == "live":
        progress["billing_permission"] = billing
        progress["revision"], progress["pinned_sha256"] = locked_revision()
        progress["environment"] = preflight()
    if mode == "live":  # 中断前に完了した CT の実行を写して使う（計画書 §14 の記録）
        import shutil
        src = RESULTS / "qt-pilot-07" / REUSE["folder"]
        for run_id in REUSE["runs"]:
            run = json.loads((src / run_id / "run.json").read_text(encoding="utf-8"))
            if run["status"] != "completed" or run["method"] != "CT":
                raise GlobalStop(f"reuse_not_completed_ct:{run_id}")
            shutil.copytree(src / run_id, out / run_id)
        progress.update(reused_runs=list(REUSE["runs"]), reused_from=REUSE["folder"],
                        spent_before_restart=SPENT_BEFORE_RESTART, approved_caps=APPROVED_CAPS)
    dump(out / "progress.json", progress)
    session = Session(out, live_backend if mode == "live" else mock_backend_for(INSTANCE))
    run_all(out, mode, progress, session)  # QT-P07 は段階1・2（effort の確認・対比較）を行わない
    progress.update(finished_jst=now(),
                    actual_extra_charge="未確認（CLIの記録からは算出できない。本人が Settings→Usage で確認する）")
    dump(out / "progress.json", progress)
    return out


# ---------------------------------------------------------------- 採点と集計

def output_split(calls):
    """出力トークンを思考トークンとそれ以外（回答部分）に分ける（計画書 §6）。"""
    output = sum((c.get("tokens") or {}).get("output", 0) for c in calls)
    thinking = sum(c.get("thinking_tokens") or 0 for c in calls)
    return {"output": output, "thinking": thinking, "visible": output - thinking,
            "thinking_missing_calls": sum(c.get("thinking_tokens") is None for c in calls)}


def prompt_stats(calls):
    """呼び出しごとの指示の文字数とトークン数（最大・合計・役割別）と、従来の制限の超過件数。
    入力トークンは、自動で加えた表を含む実際の指示に対する値である。"""
    roles = sorted({c["role"] for c in calls})
    return {"max_chars": max((c["prompt_chars"] for c in calls), default=0),
            "total_chars": sum(c["prompt_chars"] for c in calls),
            "max_tokens": max((prompt_tokens(c) for c in calls), default=0),
            "total_tokens": sum(prompt_tokens(c) for c in calls),
            "over_old_limit": sum(c["prompt_chars"] > OLD_PROMPT_CHAR_LIMIT for c in calls),
            "by_role": {r: {"calls": sum(c["role"] == r for c in calls),
                            "max_chars": max(c["prompt_chars"] for c in calls if c["role"] == r),
                            "total_chars": sum(c["prompt_chars"] for c in calls if c["role"] == r),
                            "total_tokens": sum(prompt_tokens(c) for c in calls if c["role"] == r),
                            "output_tokens": output_split([c for c in calls if c["role"] == r]),
                            "api_usd": round(sum(c.get("api_usd") or 0 for c in calls if c["role"] == r), 6)}
                        for r in roles}}


def effort_evidence(calls):
    """effort の指定値・送信・拒否による再送・思考トークンを分けて数える（承認 2026-12-11）。"""
    by = {}
    for c in calls:
        key = f"{c['role']}:{c.get('effort_requested')}"
        by[key] = by.get(key, 0) + 1
    return {"requested_by_role": dict(sorted(by.items())),
            "argument_mismatch": sum(c.get("effort_argument") != c.get("effort_requested") for c in calls),
            "per_turn_effort_active_true": sum(c.get("per_turn_effort_active") is True for c in calls),
            "per_turn_effort_changed": sum(bool(c.get("per_turn_effort_changed")) for c in calls),
            "effort_rejected": sum(bool(c.get("effort_rejected")) for c in calls),
            "api_requests_not_one": sum(c.get("api_requests") != 1 for c in calls),
            "debug_log_missing": sum(not c.get("debug_lines") for c in calls),
            "thinking_missing": sum(c.get("thinking_tokens") is None for c in calls)}


def _median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def execute_stats(trace, calls):
    """実行したノードの検証の初回合格、再実行、再分割（計画書 §7）。"""
    nodes = [n for n in (trace or {}).get("nodes") or [] if n.get("decision") == "execute"]
    first = [n["verifications"][0]["pass"] for n in nodes if n.get("verifications")]
    ex = [c for c in calls if c["role"] == "execute"]
    return {"executed_nodes": len(nodes), "first_pass": sum(first), "first_verified": len(first),
            "re_executions": sum(n.get("retries", 0) for n in nodes),
            "resplits_after_execute": sum(bool(n.get("resplit")) for n in nodes),
            "accepted_unverified": sum(bool(n.get("accepted_unverified")) for n in nodes),
            "execute_calls": len(ex),
            "execute_thinking_per_call": round(sum(c.get("thinking_tokens") or 0 for c in ex) / len(ex), 1)
            if ex else None,
            "execute_thinking_median": _median([c.get("thinking_tokens") or 0 for c in ex])}


def _call_view(c):
    return {"effort": c.get("effort_requested"), "thinking_tokens": c.get("thinking_tokens"),
            "output_tokens": (c.get("tokens") or {}).get("output"), "api_usd": c.get("api_usd"),
            "wall_seconds": c.get("wall_seconds"), "per_turn_effort_active": c.get("per_turn_effort_active"),
            "per_turn_effort_changed": c.get("per_turn_effort_changed"), "effort_rejected": c.get("effort_rejected"),
            "api_requests": c.get("api_requests")}


def summarize_stage1(out):
    path = out / "stage1-effort" / "stage.json"
    if not path.exists():
        return None
    stage = json.loads(path.read_text(encoding="utf-8"))
    calls = stage["call_records"]
    by_effort = {}
    for e in ("low", "medium"):
        th = [c.get("thinking_tokens") or 0 for c in calls if c.get("effort_requested") == e]
        by_effort[e] = {"calls": len(th), "thinking": th, "median": _median(th)}
    return {"calls": [_call_view(c) for c in calls], "gate": effort_gate(calls), "evidence": effort_evidence(calls),
            "thinking_by_effort": by_effort, "api_usd": round(sum(c.get("api_usd") or 0 for c in calls), 6)}


def summarize_stage2(out, source_items=None):
    path = out / "stage2-pairs" / "stage.json"
    if not path.exists():
        return None
    stage = json.loads(path.read_text(encoding="utf-8"))
    calls = stage["call_records"]
    inst = design.instances()[INSTANCE]
    data = design.load_data(inst)
    originals = {i["source"]: i["original"] for i in (source_items or [])}

    def judge(text):
        e = evaluate.node_eval(inst, {"output": text or "", "req_ids": []}, data)
        return {"counts": e["counts"], "wrong": e["wrong"], "unextractable": e["unextractable"],
                "json_invalid": e.get("json_invalid"), "copied_rows": e.get("copied_rows")}
    pairs = {}
    for row in stage["rows"]:
        entry = pairs.setdefault(row["source"], {"source": row["source"], "node": row["node"]})
        if "call" in row:
            entry[row["effort"]] = {**_call_view(calls[row["call"]]), "eval": judge(row.get("text"))}
        else:
            entry[row["effort"]] = {"invalid": row.get("invalid")}
    for src, entry in pairs.items():
        if src in originals:
            o = originals[src]
            entry["original_medium"] = {"thinking_tokens": o.get("thinking_tokens"), "api_usd": o.get("api_usd"),
                                        "output_tokens": o.get("output_tokens"), "eval": judge(o.get("text"))}
    done = [e for e in pairs.values() if "thinking_tokens" in e.get("low", {}) and "thinking_tokens" in e.get("medium", {})]
    agg = {}
    for eff in ("low", "medium"):
        xs = [e[eff] for e in done]
        agg[eff] = {"thinking_total": sum(x["thinking_tokens"] or 0 for x in xs),
                    "thinking_median": _median([x["thinking_tokens"] or 0 for x in xs]),
                    "output_total": sum(x["output_tokens"] or 0 for x in xs),
                    "api_usd": round(sum(x["api_usd"] or 0 for x in xs), 6),
                    "wall_seconds": round(sum(x["wall_seconds"] or 0 for x in xs), 1),
                    "correct": sum(x["eval"]["counts"]["正"] for x in xs),
                    "wrong": sum(x["eval"]["counts"]["誤"] for x in xs),
                    "nodes_with_wrong": sum(bool(x["eval"]["wrong"]) for x in xs),
                    "unextractable": sum(bool(x["eval"]["unextractable"]) for x in xs),
                    "json_invalid": sum(bool(x["eval"]["json_invalid"]) for x in xs)}
    ratios = [e["low"]["thinking_tokens"] / e["medium"]["thinking_tokens"] for e in done
              if e["medium"]["thinking_tokens"]]
    return {"pairs": list(pairs.values()), "complete_pairs": len(done), "by_effort": agg,
            "thinking_ratio_low_over_medium": {"median": _median(ratios), "min": min(ratios, default=None),
                                               "max": max(ratios, default=None),
                                               "low_below_medium": sum(r < 1 for r in ratios)},
            "evidence": effort_evidence(calls), "invalid_calls": stage["invalid_calls"]}


def summarize(out):
    out = Path(out)
    rows, runs_by_id = [], {}
    for path in sorted(out.glob("*/run.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        runs_by_id[run["run_id"]] = run
        calls = run["call_records"]
        tokens = {k: sum(c.get("tokens", {}).get(k, 0) for c in calls) for k in PRICE}
        graded = design.grade(run["instance"], run["final_text"]) if run["status"] == "completed" else None
        row = {
            "run_id": run["run_id"], "rep": run["rep"], "method": run["method"], "status": run["status"],
            "failure": run.get("failure"), "calls": len(calls), "wall_seconds": run["wall_seconds"],
            "wait_seconds": run.get("wait_seconds", 0), "processing_seconds": run.get("processing_seconds"),
            "tokens": tokens, "thinking_tokens": sum(c.get("thinking_tokens") or 0 for c in calls),
            "output_tokens": output_split(calls),
            "usd_by_token_type": {k: round(tokens[k] * PRICE[k] / 1_000_000, 6) for k in PRICE},
            "api_usd": round(sum(c.get("api_usd") or 0 for c in calls), 6),
            "usage_missing_calls": sum(c.get("api_usd") is None for c in calls),
            "overage_calls": sum(bool(c.get("overage_in_use")) for c in calls),
            "max_five_hour": max(((c.get("windows") or {}).get("five_hour", {}).get("utilization", 0)
                                  for c in calls), default=None),
            "prompts": prompt_stats(calls), "tree": tree_stats(run.get("trace")), "grade": graded,
            "has_final": run.get("final_text") is not None}
        if run["method"] != "A" and run.get("trace"):
            row["questions"] = question_stats(run["trace"])
            row["handover"] = handover_stats(run["trace"])
            row["verify_causes"] = cause_stats(run["trace"])
            row["intermediate"] = evaluate.evaluate_run(run, calls)
            row["execute"] = execute_stats(run["trace"], calls)
        row["effort_evidence"] = effort_evidence(calls)
        rows.append(row)
    table = []
    for method in ORDER:
        items = [r for r in rows if r["method"] == method]
        if not items:
            continue
        valid = [r for r in items if r["grade"] is not None]
        mean = lambda f, xs=items: round(sum(f(r) for r in xs) / len(xs), 3) if xs else None
        table.append({"method": method, "runs": len(items), "final": sum(r["has_final"] for r in items),
                      "all_correct": sum(r["grade"]["all_correct"] for r in valid),
                      "requirement_rate": mean(lambda r: r["grade"]["requirement_rate"], valid),
                      "calls": mean(lambda r: r["calls"]),
                      "nodes": mean(lambda r: r["tree"]["nodes"]),
                      "max_depth": max((r["tree"]["max_depth"] for r in items), default=None),
                      "max_prompt_chars": max(r["prompts"]["max_chars"] for r in items),
                      "total_prompt_tokens": mean(lambda r: r["prompts"]["total_tokens"]),
                      "over_old_limit": sum(r["prompts"]["over_old_limit"] for r in items),
                      "total_prompt_chars": mean(lambda r: r["prompts"]["total_chars"]),
                      "thinking_tokens": mean(lambda r: r["output_tokens"]["thinking"]),
                      "visible_output_tokens": mean(lambda r: r["output_tokens"]["visible"]),
                      "child_output_chars": mean(lambda r: r.get("handover", {}).get("child_output_chars_total", 0)),
                      "copied_rows": mean(lambda r: r.get("intermediate", {}).get("copied_rows", 0)),
                      "data_added_chars": mean(lambda r: r.get("handover", {}).get("data_added_chars", 0)),
                      "api_usd": mean(lambda r: r["api_usd"]),
                      "usd_by_role": {role: mean(lambda r: r["prompts"]["by_role"].get(role, {}).get("api_usd", 0))
                                      for role in ("decide", "decide_repair", "execute", "verify", "integrate")},
                      "thinking_by_role": {role: mean(lambda r: r["prompts"]["by_role"].get(role, {})
                                                      .get("output_tokens", {}).get("thinking", 0))
                                           for role in ("decide", "decide_repair", "execute", "verify", "integrate")},
                      "execute_calls": mean(lambda r: r.get("execute", {}).get("execute_calls", 0)),
                      "re_executions": mean(lambda r: r.get("execute", {}).get("re_executions", 0)),
                      "execute_first_pass": f"{sum(r.get('execute', {}).get('first_pass', 0) for r in items)}/"
                                            f"{sum(r.get('execute', {}).get('first_verified', 0) for r in items)}",
                      "verify_failures": f"{sum(sum(not v['pass'] for n in (runs_by_id[r['run_id']].get('trace') or {}).get('nodes', []) for v in n.get('verifications', [])) for r in items)}/"
                                         f"{sum(sum(1 for n in (runs_by_id[r['run_id']].get('trace') or {}).get('nodes', []) for v in n.get('verifications', [])) for r in items)}",
                      "total_tokens": mean(lambda r: sum(r["tokens"].values())),
                      "processing_seconds": mean(lambda r: r["processing_seconds"] or 0)})
    progress = out / "progress.json"
    human = out / "human_time.json"
    progress_doc = json.loads(progress.read_text(encoding="utf-8")) if progress.exists() else {}
    summary = {"runs": rows, "groups": table,
               "qt_p07": evaluate.qt_p07(runs_by_id, rows),
               "progress": json.loads(progress.read_text(encoding="utf-8")) if progress.exists() else None,
               "human_time": json.loads(human.read_text(encoding="utf-8")) if human.exists() else None}
    dump(out / "summary.json", summary)
    cols = list(table[0]) if table else []
    print("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols))
    for row in table:
        print("| " + " | ".join(str(row[c]) for c in cols) + " |")
    return summary


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("preflight")
    sub.add_parser("dry-run")
    p = sub.add_parser("live")
    p.add_argument("--allow-usage-credits-for-qt-p07", action="store_true",
                   help="人間が QT-P07 について追加利用を許可した（2026-12-11）")
    p.add_argument("--approved", action="store_true", help="人間が実験条件と上限を承認した")
    summ = sub.add_parser("summarize")
    summ.add_argument("folder")
    args = parser.parse_args()
    if args.mode == "preflight":
        print(json.dumps(preflight(), ensure_ascii=False, indent=1))
    elif args.mode == "dry-run":
        summarize(execute("dry"))
    elif args.mode == "live":
        if not args.approved or not args.allow_usage_credits_for_qt_p07:
            sys.exit("実機実行には --approved と --allow-usage-credits-for-qt-p07 が必要です。")
        summarize(execute("live", "usage_credits_allowed_for_qt_p07"))
    else:
        summarize(args.folder)


if __name__ == "__main__":
    main()
