"""予備実験 QT-P02 の実行・記録・集計。

  python -B run.py preflight             モデルを呼ばずに Docker・CLI・認証方式を確認する
  python -B run.py dry-run               模擬モデルで段階1・選定・段階2を通す（モデル呼び出し0）
  python -B run.py live --allow-usage-credits-for-qt-p02 --approved
                                         人間の承認後に限り Haiku を呼ぶ。段階1→選定→段階2を続けて行う
  python -B run.py summarize 結果フォルダ  採点と集計（中間成果物の評価を含む）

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
import evaluate
from methods import LIMITS, need_input_stats, run_method, tree_stats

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
STAGE_CAPS = {  # 段階ごとの上限（呼び出し回数、API換算 USD、秒）。人間の承認 2026-12-09
    "screen": {"calls": 40, "usd": 0.5, "seconds": 3600},
    "compare": {"calls": 500, "usd": 3.0, "seconds": 3 * 3600},
}
RESERVE_USD = 0.05          # 1呼び出しの留保
CLI_BUDGET_USD = "0.10"
PROMPT_CHAR_LIMIT = 24000   # Windows のコマンドライン長の制約に対する安全域（QT-P01 と同じ）
COMMAND_LINE_LIMIT = 32000  # Windows の CreateProcess の上限 32767 文字に対する安全域
MAX_INVALID_RUNS = 2        # 段階ごと。これを超えたら全体を止める
LIMIT_TEXT = re.compile(r"rate.?limit|usage limit|hit your limit|too many requests|overage|usage credits|"
                        r"authentication|oauth|unauthorized|not logged in|please run /login", re.I)
PRICE = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.20}  # USD/100万トークン（1h書込を仮定）
BILLING_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
               "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
PINNED = ("design.py", "methods.py", "run.py", "evaluate.py", "tasks.json")
FAMILIES = ("F1", "F2")
SCREEN_LEVELS = ("L2", "L3", "L4")
EXTRA_LEVEL = "L5"
SCREEN_REPS = 3
SELECT_MAX_ALL_CORRECT = 1      # 完全正答が3回中1回以下
SELECT_MIN_REQUIREMENT_RATE = 0.4


def screen_schedule(levels):
    """段階1: A だけを、反復ごとにファミリー・水準を一巡する。"""
    return [(rep, fam, lvl, "A") for rep in range(1, SCREEN_REPS + 1) for fam, lvl in levels]


def compare_schedule(selected):
    """段階2: A・C0・C1 × 各2回。QT-P01 と同様に、2回目は1回目の逆順にする。"""
    fams = [f for f in FAMILIES if selected.get(f)]
    first = []
    for i, fam in enumerate(fams):
        order = ["A", "C0", "C1"] if i % 2 == 0 else ["C1", "C0", "A"]
        first += [(fam, selected[fam], m) for m in order]
    return [(1, *x) for x in first] + [(2, *x) for x in reversed(first)]


def select_level(rows, levels):
    """事前に固定した選定基準。条件を満たす最も小さい水準を返す。3回すべて採点できた水準だけを判定する。"""
    verdicts = {}
    for lvl in levels:
        graded = [r["grade"] for r in rows if r["level"] == lvl and r["grade"] is not None]
        runs = [r for r in rows if r["level"] == lvl]
        if len(runs) < SCREEN_REPS or len(graded) < SCREEN_REPS:
            verdicts[lvl] = {"eligible": False, "reason": "not_all_runs_graded", "graded": len(graded)}
            continue
        correct = sum(g["all_correct"] for g in graded)
        rate = round(sum(g["requirement_rate"] for g in graded) / len(graded), 3)
        ok = correct <= SELECT_MAX_ALL_CORRECT and rate >= SELECT_MIN_REQUIREMENT_RATE
        verdicts[lvl] = {"eligible": ok, "all_correct": correct, "mean_requirement_rate": rate,
                         "reason": "meets" if ok else "ceiling" if correct > SELECT_MAX_ALL_CORRECT else "floor"}
    chosen = next((lvl for lvl in levels if verdicts[lvl]["eligible"]), None)
    return chosen, verdicts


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

    def __init__(self, out, backend, caps=None):
        self.out, self.backend = out, backend
        self.caps = caps or STAGE_CAPS["compare"]
        self.started = time.perf_counter()
        self.calls, self.cost = 0, 0.0
        self.overage_calls, self.overage_cost = 0, 0.0
        self.run_dir, self.run_calls = None, []

    def begin(self, run_id):
        self.run_dir = self.out / run_id
        self.run_dir.mkdir(parents=True)
        self.run_calls = []

    def __call__(self, role, prompt, node):
        if self.calls >= self.caps["calls"]:
            raise GlobalStop("total_calls")
        if self.cost + RESERVE_USD > self.caps["usd"]:
            raise GlobalStop("cost_reserve")
        if self.caps["seconds"] - (time.perf_counter() - self.started) < CALL_TIMEOUT:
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
    command = [*docker_base(name), *cli_args(prompt)]
    if len(subprocess.list2cmdline(command)) > COMMAND_LINE_LIMIT:  # 呼び出す前に判定するため課金されない
        raise RunInvalid("prompt_too_long:command_line")
    try:
        proc = subprocess.run(command, capture_output=True, text=True,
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
    # 追加利用は QT-P02 に限り人間が許可した（2026-12-09）。検出しても止めず、記録だけする。
    # 人間の判断（2026-12-10、QT-P02 に限る）: rejected でも追加利用が使用中かつ許可なら記録して続ける。
    # 追加利用なしの rejected と、その他の想定外の状態では従来どおり全体を止める。
    unexpected = set(info["rate_limit_statuses"]) - {"allowed", "allowed_warning"}
    overage_ok = info["overage_in_use"] and info["overage_status"] == ["allowed"]
    record["rejected_with_overage"] = unexpected == {"rejected"} and overage_ok
    dump(call_dir / "call.json", record)
    if unexpected and not record["rejected_with_overage"]:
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

def mock_final(inst, degrade=False):
    """模擬の最終成果物。degrade=True なら要件の一つだけを誤らせる（段階1の選定を通すため）。"""
    if inst["family"] == "F1":
        value = json.loads(json.dumps(inst["answer"]))
        if degrade:
            value["invalid_sales"] = value["invalid_sales"][1:]
    else:
        value = json.loads(json.dumps(inst["reference"]))
        if degrade:
            fixed = inst["data"]["fixed"]
            row = next(r for r in value["schedule"] if r["session"] in fixed)
            row["day"] = 1 if row["day"] != 1 else 2
    return json.dumps(value, ensure_ascii=False)


def mock_backend_for(inst_id, degrade=False):
    """役割に応じた決まった応答を返す。C の検証不合格・再試行・強制分割・深さ2、C1 の need_input を通す。"""
    inst = design.instances()[inst_id]
    final = mock_final(inst, degrade)
    fails, asked = {}, set()

    def backend(prompt, call_dir):
        role, node = call_dir.name.split("-", 2)[1:]
        node = node.replace("_", ".")
        reqs = re.findall(r"^- (R\d+): ", prompt.split("## 要件", 1)[-1].split("=====", 1)[0], re.M)
        data = sorted(set(re.findall(r"^### (D\d+) ", prompt.split("===== 判断する仕事 =====")[-1], re.M)))
        half = max(1, len(reqs) // 2)
        children = lambda p: [
            {"id": f"{p}1", "goal": "前半", "requirement_ids": reqs[:half], "data_ids": data, "depends_on": [], "output": "途中結果"},
            {"id": f"{p}2", "goal": "後半", "requirement_ids": reqs[half:], "data_ids": data[:-1] if node == "N" else data,
             "depends_on": [f"{p}1"], "output": "途中結果"}]
        if role in ("direct", "integrate", "execute") and node == "N":
            text = final
        elif role.startswith("decide"):
            if '"need_input"' in prompt and node == "N.C2" and node not in asked:
                asked.add(node)
                missing = re.findall(r"^- (D\d+): 入力データ", prompt, re.M)[:1] + ["N.C9"]
                text = json.dumps({"observations": {}, "decision": "need_input", "reason": "模擬",
                                   "missing": [{"source": m, "reason": "模擬"} for m in missing], "children": []})
            else:
                split = node == "N" or "decision は \"split\"" in prompt
                text = json.dumps({"observations": {"parts": True, "stages": True, "volume": split},
                                   "decision": "split" if split else "execute", "reason": "模擬",
                                   "children": children("C") if split else []}, ensure_ascii=False)
        elif role == "verify":
            fails[node] = fails.get(node, 0) + 1
            bad = node == "N.C2" and fails[node] <= 2
            text = json.dumps({"pass": not bad, "problems": [
                {"requirement_id": "R1", "cause": "入力不足", "detail": "模擬の指摘"}] if bad else []}, ensure_ascii=False)
        else:
            text = json.dumps({"result": f"模擬の成果物 {node}", "notes": ""}, ensure_ascii=False)
        (call_dir / "response.txt").write_text(text, encoding="utf-8", newline="\n")
        return {"mock": True, "api_usd": 0.0, "text": text,
                "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}}, text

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


def run_stage(stage, schedule, out, mode, progress, degrade_levels=(), session=None):
    """1段階分の実行。GlobalStop または無効実行の超過で progress["stop"] を設定して戻る。
    L5 の追加は同じ session を渡し、段階1の上限を共有する。"""
    caps = STAGE_CAPS[stage]
    folder = out / stage
    folder.mkdir(exist_ok=True)
    state = progress["stages"].setdefault(stage, {"caps": caps, "runs": [], "invalid_runs": 0, "stop": None})
    session = session or Session(folder, live_backend if mode == "live" else None, caps)
    for rep, fam, lvl, method in schedule:
        inst_id = design.instance_id(fam, lvl, stage)
        run_id = f"r{rep}-{fam}-{lvl}-{method}"
        if session.calls + LIMITS[method] > caps["calls"]:
            state["stop"] = "total_calls_before_run"
            break
        if mode != "live":
            session.backend = mock_backend_for(inst_id, degrade=lvl in degrade_levels)
        session.begin(run_id)
        started = time.perf_counter()
        status, result = "completed", {}
        try:
            run_method(method, design.public(inst_id), session, result)
        except RunInvalid as exc:
            result.update(final_text=None, failure=str(exc), calls=None)
            status = "invalid"
            # 入力長の超過は環境の異常ではなく方式と規模の性質なので、停止規則の無効実行には数えない
            if not str(exc).startswith("prompt_too_long"):
                state["invalid_runs"] += 1
        except GlobalStop as exc:
            result.update(final_text=None, failure=str(exc), calls=None)
            status = "stopped"
            state["stop"] = str(exc)
        record = {"run_id": run_id, "stage": stage, "instance": inst_id, "family": fam, "level": lvl, "rep": rep,
                  "method": method, "status": status, "wall_seconds": round(time.perf_counter() - started, 3),
                  **result, "call_records": session.run_calls}
        dump(session.run_dir / "run.json", record)
        state["runs"].append({"run_id": run_id, "status": status, "failure": result.get("failure"),
                              "calls": len(session.run_calls), "cumulative_calls": session.calls,
                              "cumulative_api_usd": round(session.cost, 6),
                              "cumulative_overage_calls": session.overage_calls,
                              "cumulative_overage_api_usd": round(session.overage_cost, 6)})
        dump(out / "progress.json", progress)
        print(stage, run_id, status, result.get("failure"), len(session.run_calls), f"USD {session.cost:.4f}", flush=True)
        if state["stop"] or state["invalid_runs"] > MAX_INVALID_RUNS:
            state["stop"] = state["stop"] or "too_many_invalid_runs"
            break
    state.update(elapsed_seconds=round(time.perf_counter() - session.started, 3), total_calls=session.calls,
                 total_api_usd=round(session.cost, 6), overage_calls=session.overage_calls,
                 overage_api_usd=round(session.overage_cost, 6))
    if state["stop"]:
        progress["stop"] = f"{stage}:{state['stop']}"
    dump(out / "progress.json", progress)
    return session


def stage_rows(out, stage):
    rows = []
    for path in sorted((Path(out) / stage).glob("*/run.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        graded = design.grade(run["instance"], run["final_text"]) if run["status"] == "completed" else None
        rows.append({"family": run["family"], "level": run["level"], "grade": graded})
    return rows


def resume_compare(out, mode="live", billing=None):
    """段階1で全体停止した結果フォルダから、事前に固定した選定基準で水準を決め、段階2だけを行う。
    人間の判断（2026-12-10）による再開。段階1の題材・記録には手を加えない。"""
    out = Path(out)
    progress = json.loads((out / "progress.json").read_text(encoding="utf-8"))
    if "compare" in progress["stages"]:
        raise SystemExit("この結果フォルダの段階2はすでに実行されています。")
    progress["resume"] = {"previous_stop": progress["stop"], "started_jst": now(), "mode": mode,
                          "reason": "段階1の最後の呼び出しで5時間枠が上限に達し rejected で全体停止。人間が再開を判断"}
    if mode == "live":
        progress["resume"].update(billing_permission=billing)
        progress["resume"]["revision"], progress["resume"]["pinned_sha256"] = locked_revision()
        progress["resume"]["environment"] = preflight()
    progress["stop"] = None
    rows = stage_rows(out, "screen")
    verdicts = {}
    for f in FAMILIES:
        fam_rows = [r for r in rows if r["family"] == f]
        levels = (*SCREEN_LEVELS, EXTRA_LEVEL) if any(r["level"] == EXTRA_LEVEL for r in fam_rows) else SCREEN_LEVELS
        verdicts[f] = select_level(fam_rows, levels)
    selection = {f: verdicts[f][0] for f in FAMILIES}
    progress["selection"] = {"chosen": selection, "verdicts": {f: verdicts[f][1] for f in FAMILIES},
                             "held_families": [f for f in FAMILIES if selection[f] is None],
                             "decided_jst": now(), "decided_at_resume": True}
    dump(out / "progress.json", progress)
    print("selection", json.dumps(progress["selection"], ensure_ascii=False), flush=True)
    if any(selection.values()):
        run_stage("compare", compare_schedule(selection), out, mode, progress)
    progress.update(finished_jst=now())
    dump(out / "progress.json", progress)
    return out


def execute(mode, billing=None):
    stamp = datetime.now(JST).strftime("%Y%m%d-%H%M%S")
    out = RESULTS / ("qt-pilot-02" if mode == "live" else "qt-pilot-02-dry") / stamp
    out.mkdir(parents=True)
    progress = {"mode": mode, "started_jst": now(), "stages": {}, "stop": None, "selection": None,
                "limits": {"per_run_calls": LIMITS, "stage_caps": STAGE_CAPS, "reserve_usd": RESERVE_USD,
                           "call_timeout": CALL_TIMEOUT, "max_invalid_runs_per_stage": MAX_INVALID_RUNS,
                           "max_output_tokens": MAX_OUTPUT_TOKENS, "model": MODEL, "effort": EFFORT}}
    if mode == "live":
        progress["billing_permission"] = billing
        progress["revision"], progress["pinned_sha256"] = locked_revision()
        progress["environment"] = preflight()
    dump(out / "progress.json", progress)
    degrade = ("L3",) if mode != "live" else ()  # 模擬では L3 が選ばれるようにする

    # 段階1: 難易度確認
    levels = [(f, l) for f in FAMILIES for l in SCREEN_LEVELS]
    screen = run_stage("screen", screen_schedule(levels), out, mode, progress, degrade)
    selection = {}
    if not progress["stop"]:
        rows = stage_rows(out, "screen")
        verdicts = {f: select_level([r for r in rows if r["family"] == f], SCREEN_LEVELS)
                    for f in FAMILIES}
        extra = [f for f in FAMILIES if verdicts[f][0] is None]
        if extra:  # 該当がなければ L5 を1回だけ追加で試す
            run_stage("screen", screen_schedule([(f, EXTRA_LEVEL) for f in extra]), out, mode, progress, degrade,
                      session=screen)
            rows = stage_rows(out, "screen")
            for f in extra:
                verdicts[f] = select_level([r for r in rows if r["family"] == f], (*SCREEN_LEVELS, EXTRA_LEVEL))
        if not progress["stop"]:
            selection = {f: verdicts[f][0] for f in FAMILIES}
            progress["selection"] = {"chosen": selection, "verdicts": {f: verdicts[f][1] for f in FAMILIES},
                                     "held_families": [f for f in FAMILIES if selection[f] is None],
                                     "decided_jst": now()}
            dump(out / "progress.json", progress)
            print("selection", json.dumps(progress["selection"], ensure_ascii=False), flush=True)

    # 段階2: 方式比較（選定済みのファミリーだけ。人間の再承認は不要と承認済み）
    if not progress["stop"] and any(selection.values()):
        run_stage("compare", compare_schedule(selection), out, mode, progress)
    progress.update(finished_jst=now(),
                    actual_extra_charge="未確認（CLIの記録からは算出できない。本人が Settings→Usage で確認する）")
    dump(out / "progress.json", progress)
    return out


# ---------------------------------------------------------------- 採点と集計

def summarize(out):
    out = Path(out)
    rows = []
    for path in sorted(out.glob("*/*/run.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        calls = run["call_records"]
        tokens = {k: sum(c.get("tokens", {}).get(k, 0) for c in calls) for k in PRICE}
        graded = design.grade(run["instance"], run["final_text"]) if run["status"] == "completed" else None
        row = {
            "run_id": run["run_id"], "stage": run["stage"], "instance": run["instance"], "family": run["family"],
            "level": run["level"], "rep": run["rep"], "method": run["method"], "status": run["status"],
            "failure": run.get("failure"), "calls": len(calls), "wall_seconds": run["wall_seconds"],
            "tokens": tokens, "thinking_tokens": sum(c.get("thinking_tokens") or 0 for c in calls),
            "api_usd": round(sum(c.get("api_usd") or 0 for c in calls), 6),
            "overage_calls": sum(bool(c.get("overage_in_use")) for c in calls),
            "max_prompt_chars": max((c["prompt_chars"] for c in calls), default=0),
            "roles": {r: sum(c["role"] == r for c in calls) for r in sorted({c["role"] for c in calls})},
            "role_usd": {r: round(sum(c.get("api_usd") or 0 for c in calls if c["role"] == r), 6)
                         for r in sorted({c["role"] for c in calls})},
            "tree": tree_stats(run.get("trace")), "grade": graded}
        if run["method"] != "A" and run.get("trace"):
            row["need_input"] = need_input_stats(run["trace"])
            row["intermediate"] = evaluate.evaluate_run(run, calls)
        rows.append(row)
    groups = {}
    for row in rows:
        key = (f"{row['family']}-{row['level']}-A" if row["stage"] == "screen"
               else f"{row['family']}-{row['level']}-{row['method']}")
        groups.setdefault((row["stage"], key), []).append(row)
    table = []
    for (stage, key), items in sorted(groups.items()):
        valid = [r for r in items if r["grade"] is not None]
        mean = lambda f: round(sum(f(r) for r in valid) / len(valid), 3) if valid else None
        correct = sum(r["grade"]["all_correct"] for r in valid)
        usd = sum(r["api_usd"] for r in valid)
        table.append({"stage": stage, "group": key, "runs": len(items), "valid": len(valid),
                      "all_correct": correct, "requirement_rate": mean(lambda r: r["grade"]["requirement_rate"]),
                      "calls": mean(lambda r: r["calls"]),
                      "max_depth": max((r["tree"]["max_depth"] for r in valid), default=None),
                      "output_tokens": mean(lambda r: r["tokens"]["output"]),
                      "prompt_tokens": mean(lambda r: r["tokens"]["input"] + r["tokens"]["cache_read"] + r["tokens"]["cache_write"]),
                      "api_usd": mean(lambda r: r["api_usd"]), "wall_seconds": mean(lambda r: r["wall_seconds"]),
                      "usd_per_all_correct": round(usd / correct, 6) if correct else None})
    progress = out / "progress.json"
    human = out / "human_time.json"
    summary = {"runs": rows, "groups": table,
               "selection": json.loads(progress.read_text(encoding="utf-8")).get("selection") if progress.exists() else None,
               "human_time": json.loads(human.read_text(encoding="utf-8")) if human.exists() else None}
    dump(out / "summary.json", summary)
    cols = ["stage", "group", "runs", "valid", "all_correct", "requirement_rate", "calls", "max_depth",
            "prompt_tokens", "output_tokens", "api_usd", "wall_seconds", "usd_per_all_correct"]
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
    billing.add_argument("--allow-usage-credits-for-qt-p02", action="store_true",
                         help="人間が QT-P02 に限り追加利用を許可した")
    live.add_argument("--approved", action="store_true", help="人間が実験条件と上限を承認した")
    resume = sub.add_parser("resume-compare", help="段階1で停止した結果フォルダから段階2だけを行う")
    resume.add_argument("folder")
    resume.add_argument("--allow-usage-credits-for-qt-p02", action="store_true")
    resume.add_argument("--approved", action="store_true")
    summ = sub.add_parser("summarize")
    summ.add_argument("folder")
    args = parser.parse_args()
    if args.mode == "preflight":
        print(json.dumps(preflight(), ensure_ascii=False, indent=1))
    elif args.mode == "dry-run":
        summarize(execute("dry"))
    elif args.mode == "live":
        if not args.approved or not (args.usage_credits_off or args.allow_usage_credits_for_qt_p02):
            sys.exit("実機実行には --approved と、--usage-credits-off または --allow-usage-credits-for-qt-p02 が必要です。")
        billing = "usage_credits_off" if args.usage_credits_off else "usage_credits_allowed_for_qt_p02"
        summarize(execute("live", billing))
    elif args.mode == "resume-compare":
        if not args.approved or not args.allow_usage_credits_for_qt_p02:
            sys.exit("段階2の再開には --approved と --allow-usage-credits-for-qt-p02 が必要です。")
        summarize(resume_compare(args.folder, "live", "usage_credits_allowed_for_qt_p02"))
    else:
        summarize(args.folder)


if __name__ == "__main__":
    main()
