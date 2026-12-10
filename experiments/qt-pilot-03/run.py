"""予備実験 QT-P03 の実行・記録・集計。

  python -B run.py preflight             モデルを呼ばずに Docker・CLI・認証方式を確認する
  python -B run.py dry-run               模擬モデルで10実行を通す（モデル呼び出し0）
  python -B run.py stdin-check --allow-usage-credits-for-qt-p03 --approved
                                         標準入力での受け渡しの最小限の試験（Haiku 2回）
  python -B run.py live --allow-usage-credits-for-qt-p03 --approved
                                         人間の承認後に限り Haiku を呼ぶ。A・C0・CT・CP・CTP × 2回
  python -B run.py summarize 結果フォルダ  採点と集計（中間成果物・情報量の評価を含む）

QT-P02（タグ research/qt-pilot-02）の run.py を複製し、次を変更した（計画書 §6・§7、2026-12-10 承認）。
  指示を標準入力で渡す（docker run -i、claude -p に引数で渡さない）。1回の指示の上限は200,000字。
  従来の24,000字の制限を超えた指示の件数を記録する。
  5時間の利用枠の消費率が80%以上になったら新規呼び出しを一時停止し、回復後に再開する。待機時間と処理時間を分けて記録する。
  段階は1つ。上限は500回・API換算2 USD・処理時間3時間。
"""

import argparse
import hashlib
import json
import os
import re
import secrets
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
EFFORT = "medium"
CLI_IMAGE = "sha256:02ddedacf8dc79f1402df822f09699fc3be6d18bd93e0140b4d18b39fa57806b"
AUTH_VOLUME = "ai-lab-claude-auth"
EXPECTED_CLI_VERSION = "2.1.302"
MAX_OUTPUT_TOKENS = 32000
CALL_TIMEOUT = 300          # 秒
CAPS = {"calls": 500, "usd": 2.0, "seconds": 3 * 3600}  # 人間の承認 2026-12-10。秒は待機を除く処理時間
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
ORDER = ("A", "C0", "CT", "CP", "CTP")
REPS = 2


def schedule():
    """反復1は A→C0→CT→CP→CTP、反復2はその逆順（計画書 §7）。"""
    return [(1, m) for m in ORDER] + [(2, m) for m in reversed(ORDER)]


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


def cli_args():
    """指示は標準入力から読ませる。ほかの引数は QT-P02 と同じ。"""
    return ["-p", "--model", MODEL, "--effort", EFFORT, "--output-format", "stream-json", "--verbose",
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
        "models": sorted(usage),
        "tool_uses": tool_uses,
        "tokens": tokens,
        "thinking_tokens": details.get("thinking_tokens"),
        "api_usd": round(sum(tokens[k] * PRICE[k] for k in PRICE) / 1_000_000, 8) if usage else None,
        "cli_reported_usd": (result or {}).get("total_cost_usd"),
        "num_turns": (result or {}).get("num_turns"),
    }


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

    def processing_seconds(self):
        return time.perf_counter() - self.started - self.waited

    def begin(self, run_id):
        self.run_dir = self.out / run_id
        self.run_dir.mkdir(parents=True)
        self.run_calls, self.run_waited = [], 0.0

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

    def __call__(self, role, prompt, node):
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
        record, text = self.backend(prompt, call_dir)
        record.update(role=role, node=node, prompt_chars=len(prompt), prompt_sha256=sha(prompt),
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


def live_backend(prompt, call_dir):
    name = f"ai-night-shift-qt-{uuid.uuid4().hex[:12]}"
    command = [*docker_base(name, stdin=True), *cli_args()]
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
    (call_dir / "stream.jsonl").write_text(out, encoding="utf-8", newline="\n")
    (call_dir / "stderr.txt").write_text(err, encoding="utf-8", newline="\n")
    info = parse_stream(out)
    record = {"returncode": code, "timed_out": timed_out, "raw_sha256": sha(out), "transport": "stdin", **info}
    # 追加利用は QT-P03 でも人間が許可した（2026-12-10）。rejected でも追加利用が使用中かつ許可なら記録して続ける。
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


# ---------------------------------------------------------------- 標準入力の最小限の試験（Haiku 2回）

def stdin_check(billing):
    """(1) 短い指示で実行条件を確かめる。(2) 約40,000字の指示の先頭と末尾の確認用の語を返させる。"""
    stamp = datetime.now(JST).strftime("%Y%m%d-%H%M%S")
    out = RESULTS / "qt-pilot-03-stdin-check" / stamp
    out.mkdir(parents=True)
    report = {"started_jst": now(), "billing_permission": billing}
    report["revision"], report["pinned_sha256"] = locked_revision()
    report["environment"] = preflight()
    session = Session(out, live_backend, {"calls": 2, "usd": 0.05 + RESERVE_USD, "seconds": 900})
    session.begin("check")
    checks = []
    short = ('あなたは試験用のAIです。ツールは使えません。次のJSONオブジェクトだけを返してください。'
             '{"ok": true, "word": "確認"}')
    text = session("check_short", short, "N")
    rec = session.run_calls[-1]
    checks.append({"name": "short", "model": rec["init_model"], "models": rec["models"],
                   "cli_version": rec["init_version"], "permission_mode": rec["permission_mode"],
                   "tools": rec["init_tools"], "mcp_servers": rec["init_mcp_servers"],
                   "plugins": rec["init_plugins"], "skills": rec["init_skills"], "tool_uses": rec["tool_uses"],
                   "response": design.parse_json(text), "prompt_tokens": prompt_tokens(rec),
                   "five_hour": (rec.get("windows") or {}).get("five_hour")})
    head, tail = f"はじめ-{secrets.randbelow(9000) + 1000}", f"おわり-{secrets.randbelow(9000) + 1000}"
    rows = "\n".join(f"記録{n:05d},商品P{n % 20 + 1:02d},数量{n % 9 + 1},備考なし" for n in range(1, 1735))
    long_prompt = (f"あなたは試験用のAIです。ツールは使えません。\n先頭の確認用の語: {head}\n\n===== 参考データ（読み飛ばしてよい） =====\n"
                   f"{rows}\n\n===== 指示 =====\n先頭の確認用の語と、次の末尾の確認用の語を、"
                   f'{{"head": "先頭の語", "tail": "末尾の語"}} の形のJSONオブジェクトだけで返してください。\n末尾の確認用の語: {tail}')
    text = session("check_long", long_prompt, "N")
    rec = session.run_calls[-1]
    value = design.parse_json(text) or {}
    checks.append({"name": "long", "prompt_chars": len(long_prompt), "prompt_tokens": prompt_tokens(rec),
                   "head_ok": value.get("head") == head, "tail_ok": value.get("tail") == tail,
                   "model": rec["init_model"], "tools": rec["init_tools"], "mcp_servers": rec["init_mcp_servers"],
                   "permission_mode": rec["permission_mode"], "five_hour": (rec.get("windows") or {}).get("five_hour")})
    short_ok = (checks[0]["response"] == {"ok": True, "word": "確認"} and checks[0]["model"] == MODEL
                and checks[0]["cli_version"] == EXPECTED_CLI_VERSION and checks[0]["permission_mode"] == "dontAsk"
                and checks[0]["tools"] == [] and checks[0]["mcp_servers"] == 0 and checks[0]["tool_uses"] == 0)
    report.update(checks=checks, passed=short_ok and checks[1]["head_ok"] and checks[1]["tail_ok"]
                  and checks[1]["prompt_chars"] > OLD_PROMPT_CHAR_LIMIT,
                  calls=session.calls, api_usd=round(session.cost, 6), finished_jst=now())
    dump(out / "report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return report


# ---------------------------------------------------------------- 模擬モデル（通し試験用）

def mock_final(inst):
    return json.dumps(inst["answer"], ensure_ascii=False)


def mock_backend_for(inst_id, utilization=None):
    """役割に応じた決まった応答を返す。検証不合格・再試行・強制分割・深さ2と、T の範囲分割、P の選択を通す。"""
    inst = design.instances()[inst_id]
    final = mock_final(inst)
    fails = {}

    def backend(prompt, call_dir):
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

        def children(p):
            first = {"id": f"{p}1", "goal": "前半", "requirement_ids": reqs[:half], "data_ids": data,
                     "depends_on": [], "output": "途中結果"}
            second = {"id": f"{p}2", "goal": "後半", "requirement_ids": reqs[half:],
                      "data_ids": data[:-1] if node == "N" else data, "depends_on": [f"{p}1"], "output": "途中結果"}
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
            text = json.dumps({"answers": yes, "many_items": node == "N.C1", "input_shortage": "",
                               "children": children("C") if split else []}, ensure_ascii=False)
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
        record = {"mock": True, "api_usd": 0.0, "text": text,
                  "tokens": {"input": len(prompt) // 2, "output": 0, "cache_read": 0, "cache_write": 0}}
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
    """10実行。GlobalStop または無効実行の超過で progress["stop"] を設定して戻る。"""
    session = session or Session(out, live_backend if mode == "live" else mock_backend_for(INSTANCE))
    invalid = 0
    for rep, method in schedule():
        run_id = f"r{rep}-{method}"
        if session.calls + LIMITS[method] > CAPS["calls"]:
            progress["stop"] = "total_calls_before_run"
            break
        if mode != "live":
            session.backend = mock_backend_for(INSTANCE)
        session.begin(run_id)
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


def execute(mode, billing=None):
    stamp = datetime.now(JST).strftime("%Y%m%d-%H%M%S")
    out = RESULTS / ("qt-pilot-03" if mode == "live" else "qt-pilot-03-dry") / stamp
    out.mkdir(parents=True)
    progress = {"mode": mode, "started_jst": now(), "instance": INSTANCE, "runs": [], "stop": None,
                "limits": {"per_run_calls": LIMITS, "caps": CAPS, "reserve_usd": RESERVE_USD,
                           "call_timeout": CALL_TIMEOUT, "max_invalid_runs": MAX_INVALID_RUNS,
                           "prompt_char_limit": PROMPT_CHAR_LIMIT, "old_prompt_char_limit": OLD_PROMPT_CHAR_LIMIT,
                           "window_pause_at": WINDOW_PAUSE_AT, "max_total_wait": MAX_TOTAL_WAIT,
                           "max_output_tokens": MAX_OUTPUT_TOKENS, "model": MODEL, "effort": EFFORT,
                           "transport": "stdin"}}
    if mode == "live":
        progress["billing_permission"] = billing
        progress["revision"], progress["pinned_sha256"] = locked_revision()
        progress["environment"] = preflight()
    dump(out / "progress.json", progress)
    run_all(out, mode, progress)
    progress.update(finished_jst=now(),
                    actual_extra_charge="未確認（CLIの記録からは算出できない。本人が Settings→Usage で確認する）")
    dump(out / "progress.json", progress)
    return out


# ---------------------------------------------------------------- 採点と集計

def prompt_stats(calls):
    """呼び出しごとの指示の文字数とトークン数（最大・合計・役割別）と、従来の制限の超過件数。"""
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
                            "api_usd": round(sum(c.get("api_usd") or 0 for c in calls if c["role"] == r), 6)}
                        for r in roles}}


def summarize(out):
    out = Path(out)
    rows = []
    for path in sorted(out.glob("*/run.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        calls = run["call_records"]
        tokens = {k: sum(c.get("tokens", {}).get(k, 0) for c in calls) for k in PRICE}
        graded = design.grade(run["instance"], run["final_text"]) if run["status"] == "completed" else None
        row = {
            "run_id": run["run_id"], "rep": run["rep"], "method": run["method"], "status": run["status"],
            "failure": run.get("failure"), "calls": len(calls), "wall_seconds": run["wall_seconds"],
            "wait_seconds": run.get("wait_seconds", 0), "processing_seconds": run.get("processing_seconds"),
            "tokens": tokens, "thinking_tokens": sum(c.get("thinking_tokens") or 0 for c in calls),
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
                      "api_usd": mean(lambda r: r["api_usd"]),
                      "processing_seconds": mean(lambda r: r["processing_seconds"] or 0)})
    progress = out / "progress.json"
    human = out / "human_time.json"
    summary = {"runs": rows, "groups": table,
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
    for name in ("stdin-check", "live"):
        p = sub.add_parser(name)
        p.add_argument("--allow-usage-credits-for-qt-p03", action="store_true",
                       help="人間が QT-P03 について追加利用を許可した（2026-12-10）")
        p.add_argument("--approved", action="store_true", help="人間が実験条件と上限を承認した")
    summ = sub.add_parser("summarize")
    summ.add_argument("folder")
    args = parser.parse_args()
    if args.mode == "preflight":
        print(json.dumps(preflight(), ensure_ascii=False, indent=1))
    elif args.mode == "dry-run":
        summarize(execute("dry"))
    elif args.mode in ("stdin-check", "live"):
        if not args.approved or not args.allow_usage_credits_for_qt_p03:
            sys.exit("実機実行には --approved と --allow-usage-credits-for-qt-p03 が必要です。")
        billing = "usage_credits_allowed_for_qt_p03"
        if args.mode == "stdin-check":
            sys.exit(0 if stdin_check(billing)["passed"] else 1)
        summarize(execute("live", billing))
    else:
        summarize(args.folder)


if __name__ == "__main__":
    main()
