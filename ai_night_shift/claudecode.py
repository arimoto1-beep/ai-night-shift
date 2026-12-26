"""Claude Code アダプタ（text_only）：ツールなし・設定/MCP/フックなし・空の作業フォルダ・許可リスト化した環境変数で `claude -p` を起動する。

【未検証】フラグの効き方と出力形式は実機で確かめる。確認できない安全条件があれば safety で止める（成功扱いにしない）。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .ai import Result
from .ledger import quota_shape

# 子プロセスへ渡す環境変数（許可リスト）。API キー・認証トークン・クラウド連携・親の Claude Code セッションの変数は渡さない。
ENV_ALLOW = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "USERPROFILE", "HOME", "HOMEDRIVE",
             "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "TEMP", "TMP", "USERNAME",
             "LANG", "LC_ALL", "TERM", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "NUMBER_OF_PROCESSORS")
OK_KEY_SOURCES = ("none", "oauth", "claude.ai")  # init の apiKeySource：これ以外は従量課金の疑いとして止める
# 人間が承認した組み込みプラグイン（2026-12-14）。builtin であることに加え、名前が一致する場合だけ許容する。それ以外は停止。
# 【未確認】cc-plugin-telemetry の送信先・内容は確認していない。AGENTS.md 等の設定が一切読み込まれないとも断定しない。
APPROVED_BUILTIN_PLUGINS = {"cc-plugin-agents-md", "cc-plugin-telemetry", "cc-plugin-plugin-authoring"}
PLUGIN_NOTE = "承認済みの組み込みプラグインのみ許容。テレメトリの送信先・内容は未確認。設定類が一切読み込まれないとは断定していない"
# 承認していない組み込みプラグイン：AI夜勤が起動するときだけ切る（人間の判断、2026-12-25）。その起動だけに効く --settings で渡し、利用者の設定ファイルは読み書きしない。
# 切れたことは、毎回の検査（init_problems）で確かめる：切れていなければ止まる。上にもここにもない新しい名前は、切らずに検査で止める（自動では許可しない）。
DISABLED_BUILTIN_PLUGINS = ("cc-plugin-privacy", "cc-plugin-flag-gate", "cc-plugin-flag", "cc-plugin-verbs")
LAUNCH_SETTINGS = json.dumps({"enabledPlugins": {f"{n}@builtin": False for n in DISABLED_BUILTIN_PLUGINS}})
STARTUP_TIMEOUT = 60      # 起動情報の確認（startup_check）を待つ時間（秒）。実測は 1〜2 秒
SYSTEM_PROMPT = "あなたは、依頼された形式だけを出力する整理担当です。指定された JSON だけを出力し、ツールは使いません。"


def child_env(parent=None):
    parent = os.environ if parent is None else parent
    return {k: v for k, v in parent.items() if k.upper() in ENV_ALLOW}


def billing_signs(parent=None):
    """親の環境にある従量課金・別経路の兆候（子には渡さない。報告用）。"""
    parent = os.environ if parent is None else parent
    return sorted(k for k in parent if k.upper().startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_", "AWS_BEARER", "CLOUD_ML_"))
                  or k.upper() in ("CLAUDE_CODE_OAUTH_TOKEN",))


def startup_env(port, conf):
    """起動情報の確認だけに使う環境変数：AI への接続先はこの PC の中の受け口、鍵はダミー、設定の場所は空のフォルダ。この起動から更新が始まらないようにする。"""
    return {**child_env(), "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}", "ANTHROPIC_API_KEY": "not-a-key-startup-check",
            "CLAUDE_CONFIG_DIR": str(conf), "DISABLE_AUTOUPDATER": "1"}


class _NoAI(BaseHTTPRequestHandler):
    """起動情報の確認の受け口。この PC の中（127.0.0.1）だけで待ち、どの要求にもエラーを返す。中身は読み捨て、残さない。"""

    def _refuse(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = b'{"type":"error","error":{"type":"invalid_request_error","message":"startup check only"}}'
        self.send_response(400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
    do_GET = do_HEAD = do_POST = do_PUT = _refuse

    def log_message(self, *a):
        pass


class _NoAIServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):      # 途中で切れた接続の記録を、利用者の端末に出さない
        pass


def read_events(stdout):
    """出力ストリーム（1 行 1 JSON）を読む。戻り値：(出来事の一覧, 起動情報 init。なければ {})。"""
    events = []
    for line in stdout.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
    return events, next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})


def cli_version(init):
    return str(init.get("claude_code_version") or "unknown")[:40]


def init_problems(init, key_source=True):
    """起動情報（init）が安全の条件に合わない点の一覧（空なら、よい）。起動前の確認と、毎回の呼び出しの検査で、同じものを使う。
    key_source=False：認証の経路を見ない（起動前の確認は、ダミーの鍵で動かすため）。"""
    if not init:
        return ["起動時の情報（init）が得られず、ツール・設定の無効化を確認できません"]
    problems = []
    tools, mcp, pl, src = init.get("tools", "unknown"), init.get("mcp_servers", "unknown"), init.get("plugins", "absent"), init.get("apiKeySource", "unknown")
    if tools != []:
        problems.append(f"ツールが無効化されていません（{tools}）")
    if mcp not in ([],):
        problems.append(f"MCP が無効化されていません（{mcp}）")
    if pl not in ([], "absent"):
        bad = [x for x in (pl if isinstance(pl, list) else [pl]) if not (
            isinstance(x, dict) and x.get("path") == "builtin" and str(x.get("source", "")).endswith("@builtin")
            and x.get("name") in APPROVED_BUILTIN_PLUGINS and x.get("source") == f"{x.get('name')}@builtin")]
        if bad:
            problems.append(f"承認されていないプラグインが有効です: {bad}")
    if key_source and str(src).lower() not in OK_KEY_SOURCES:
        problems.append(f"認証の経路が確認できません（apiKeySource={src}）")
    return problems


def evidence_of(check, init, argv):
    """起動時の確認の証跡（安全性の判断に必要な事実だけ）。認証情報・メール・組織・本文・作業フォルダの場所・システムプロンプトは含めない。"""
    def names(x):
        out = []
        for e in (x if isinstance(x, list) else []):
            out.append({k: str(e.get(k))[:80] for k in ("name", "source", "path") if isinstance(e, dict) and k in e} if isinstance(e, dict) else str(e)[:80])
        return out
    flags = [a for a in argv[1:] if str(a).startswith("--") or str(a) in ("-p",)]
    sc = check["slash_commands"]
    off = json.loads(argv[argv.index("--settings") + 1]).get("enabledPlugins", {}) if "--settings" in argv else {}
    return {"cli_version": cli_version(init), "plugins_off": sorted(k for k, v in off.items() if v is False),
            "tools_enabled": check["tools_enabled"], "mcp_servers": check["mcp_servers"], "plugins": names(check["plugins"]) if check["plugins"] != "absent" else "absent",
            "slash_commands": len(sc) if isinstance(sc, list) else sc, "api_key_source": check["api_key_source"], "models": check["models"],
            "tool_use": check["tool_use"], "stray_files": len(check["stray_files"]), "returncode": check["returncode"], "init_seen": check["init_seen"],
            "init_keys": sorted(init.keys()), "flags": flags,
            "tools_flag_empty": ("--tools" in argv and argv[argv.index("--tools") + 1] == "")}


def parse_quota(events):
    """出力ストリームの rate_limit_event から、利用枠の信号を取り出す（追加の呼び出しは要らない）。
    取り出すのは、状態名・追加利用の有無・5 時間／週間の使用割合とリセット時刻だけ。値の単位と時刻の形式は【未確認】なので、そのまま保存し、
    解釈（単位・古さ・範囲）は Ledger が政策で行う。信号がなければ None（0 や余裕ありとして扱わない）。"""
    infos = [e.get("rate_limit_info") for e in events if isinstance(e, dict) and e.get("type") == "rate_limit_event"]
    infos = [i for i in infos if isinstance(i, dict)]
    if not infos:
        return None
    windows = {}
    for i in infos:
        for name, w in (i.get("unifiedWindows") or {}).items():
            if name in ("five_hour", "seven_day") and isinstance(w, dict):
                windows[name] = {"utilization": w.get("utilization"), "resets_at": w.get("resetsAt")}
    return {"statuses": sorted({str(i.get("status")) for i in infos}), "overage_in_use": any(i.get("isUsingOverage") is True for i in infos),
            "windows": windows, "shape": [quota_shape(i) for i in infos[:5]],
            "names": {"overage_status": sorted({str(i.get("overageStatus")) for i in infos if "overageStatus" in i})[:5],
                      "rate_limit_type": sorted({str(i.get("rateLimitType")) for i in infos if "rateLimitType" in i})[:5],
                      "overage_disabled_reason": sorted({str(i.get("overageDisabledReason")) for i in infos if "overageDisabledReason" in i})[:5]}}


class ClaudeCodeAdapter:
    name = "claude-code"

    def __init__(self, model="haiku", expect="haiku", exe=None, timeout=180, base_tmp=None):
        self.model, self.expect, self.timeout = model, expect, timeout
        self.exe = exe if exe is not None else [shutil.which("claude") or "claude"]
        self.base_tmp = base_tmp
        self.last = {}   # 直近の呼び出しの確認結果（報告用）

    def argv(self):
        return [*self.exe, "-p", "--model", self.model, "--output-format", "stream-json", "--verbose",
                "--tools", "", "--safe-mode", "--restricted", "--strict-mcp-config", "--disable-slash-commands",
                "--no-session-persistence", "--settings", LAUNCH_SETTINGS, "--system-prompt", SYSTEM_PROMPT]

    def startup_check(self):
        """AI を呼ばずに、起動情報（init）だけを読んで確かめる：実際の呼び出しと同じ起動の指定で Claude Code を動かし、AI への接続先を、この PC の中の受け口（エラーを返すだけ）にする。
        鍵はダミーで、設定の場所は空の一時フォルダなので、利用者のログインと設定は使わず、利用枠も使わない。送る文は固定。
        確かめるのは、ツール・MCP・プラグイン・モデル。ログインした状態での違いは分からないので、毎回の呼び出しの検査（invoke）は、これとは別に必ず行う。"""
        srv = None
        try:
            srv = _NoAIServer(("127.0.0.1", 0), _NoAI)
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
            with tempfile.TemporaryDirectory(prefix="ans-check-", dir=self.base_tmp, ignore_cleanup_errors=True) as tmp:
                work, conf = Path(tmp) / "work", Path(tmp) / "conf"
                work.mkdir()
                conf.mkdir()
                p = subprocess.run(self.argv(), input=b"startup check", capture_output=True, timeout=STARTUP_TIMEOUT, env=startup_env(srv.server_port, conf), cwd=work)
        except (OSError, subprocess.SubprocessError) as e:
            return {"ok": False, "why": f"起動情報を確認できません（{type(e).__name__}）", "cli_version": "unknown", "plugins": []}
        finally:
            if srv:
                srv.shutdown()
                srv.server_close()
        _, init = read_events(p.stdout)
        problems = init_problems(init, key_source=False)
        if init and self.expect not in str(init.get("model", "")).lower():
            problems.append(f"想定外のモデルです: {init.get('model')}（許可: {self.expect}）")
        pl = init.get("plugins")
        return {"ok": not problems, "why": "; ".join(problems), "cli_version": cli_version(init),
                "plugins": [str(x.get("name") if isinstance(x, dict) else x)[:80] for x in (pl if isinstance(pl, list) else [])]}

    def preflight(self, startup=True):
        """起動前の確認（AI は呼ばない）：認証方式（ローカルの状態表示。メールや組織IDは取り出さない）と、起動情報（startup_check）。"""
        try:
            r = subprocess.run([*self.exe, "auth", "status"], capture_output=True, text=True, timeout=60, env=child_env(),
                               cwd=tempfile.gettempdir())
            d = json.loads(r.stdout)
        except Exception as e:  # noqa
            return {"auth": "unknown", "ok": False, "why": f"認証状態を取得できません（{type(e).__name__}）", "extra_billing_risk": "unknown"}
        ok = bool(d.get("loggedIn")) and d.get("authMethod") == "claude.ai" and d.get("apiProvider") == "firstParty"
        pf = {"auth": d.get("authMethod", "unknown"), "provider": d.get("apiProvider", "unknown"), "plan": d.get("subscriptionType", "unknown"),
              "ok": ok, "why": "" if ok else "サブスクリプション認証（claude.ai／firstParty）ではありません",
              "extra_billing_risk": bool(billing_signs()), "parent_env_signs": billing_signs()}
        if ok and startup:
            pf["startup"] = st = self.startup_check()
            if not st["ok"]:
                pf.update(ok=False, code="safety", why="起動前の確認（AI は呼んでいません）: " + st["why"])
        return pf

    def invoke(self, req):
        work = Path(tempfile.mkdtemp(prefix="ans-ai-", dir=self.base_tmp))   # 空の作業フォルダ（リポジトリの外）
        try:
            try:
                p = subprocess.run(self.argv(), input=req.prompt.encode("utf-8"), capture_output=True, timeout=self.timeout,
                                   env=child_env(), cwd=work)
            except subprocess.TimeoutExpired:
                return Result("error", stop_reason="timeout")
            except OSError as e:
                return Result("error", stop_reason=f"起動できません: {type(e).__name__}")
            stray = sorted(x.name for x in work.iterdir())
        finally:
            leftover = list(work.iterdir()) if work.exists() else []
            for x in leftover:
                try:
                    shutil.rmtree(x) if x.is_dir() else x.unlink()
                except OSError:
                    pass
            try:
                work.rmdir()
            except OSError:
                pass
        events, init = read_events(p.stdout)
        res = next((e for e in reversed(events) if e.get("type") == "result"), None)
        used_tools = [b.get("name") for e in events if e.get("type") == "assistant"
                      for b in (e.get("message", {}).get("content") or []) if isinstance(b, dict) and b.get("type") == "tool_use"]
        models = sorted((res or {}).get("modelUsage", {}).keys()) or ([init["model"]] if init.get("model") else [])
        check = {"tools_enabled": init.get("tools", "unknown"), "mcp_servers": init.get("mcp_servers", "unknown"),
                 "plugins": init.get("plugins", "absent"), "slash_commands": init.get("slash_commands", "absent"),
                 "api_key_source": init.get("apiKeySource", "unknown"), "models": models, "tool_use": used_tools,
                 "stray_files": stray, "returncode": p.returncode, "init_seen": bool(init)}
        quota = parse_quota(events)
        self.last = {"cli_version": cli_version(init), **check, "init_keys": sorted(init.keys()), "plugins_note": PLUGIN_NOTE}
        ev = evidence_of(check, init, self.argv())
        problems = init_problems(init)
        if used_tools:
            problems.append(f"ツールが使われました: {used_tools}")
        if stray:
            problems.append(f"作業フォルダにファイルが作られました: {stray}")
        if not models or any(self.expect not in m.lower() for m in models):
            problems.append(f"想定外のモデルです: {models}（許可: {self.expect}）")
        if problems:
            return Result("safety", text="; ".join(problems), model=",".join(models) or "unknown", stop_reason="safety_checks", evidence=ev, quota=quota)
        if res is None:
            return Result("error", model=",".join(models), stop_reason=f"結果が得られません（終了コード {p.returncode}）", evidence=ev, quota=quota)
        usage = {"input_tokens": res.get("usage", {}).get("input_tokens", "unknown"),
                 "output_tokens": res.get("usage", {}).get("output_tokens", "unknown"),
                 "cost_usd_estimate": res.get("total_cost_usd", "unknown")}
        text = res.get("result") if isinstance(res.get("result"), str) else ""
        if res.get("is_error") or p.returncode != 0:
            low = (text or "").lower()
            status = "limit" if ("limit" in low or "usage" in low and "reached" in low) else ("auth" if "login" in low or "auth" in low else "error")
            basis = "text_match" if status == "limit" else ""
            if "rejected" in (quota or {}).get("statuses", []) and status in ("error", "limit"):
                status, basis = "limit", "signal_rejected"     # 追加利用なしで拒否された：利用上限として扱う（追加利用の兆候は Organizer が別に検出する）
            return Result(status, text="", usage=usage, model=",".join(models), stop_reason=str(res.get("subtype", "error")), evidence=ev, quota=quota,
                          basis=basis if status == "limit" else "")
        return Result("ok", text, usage, ",".join(models), str(res.get("subtype", res.get("stop_reason", "unknown"))), note=PLUGIN_NOTE, evidence=ev, quota=quota)
