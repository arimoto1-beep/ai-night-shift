"""Claude Code アダプタ（text_only）：ツールなし・設定/MCP/フックなし・空の作業フォルダ・許可リスト化した環境変数で `claude -p` を起動する。

【未検証】フラグの効き方と出力形式は実機で確かめる。確認できない安全条件があれば safety で止める（成功扱いにしない）。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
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
SYSTEM_PROMPT = "あなたは、依頼された形式だけを出力する整理担当です。指定された JSON だけを出力し、ツールは使いません。"


def child_env(parent=None):
    parent = os.environ if parent is None else parent
    return {k: v for k, v in parent.items() if k.upper() in ENV_ALLOW}


def billing_signs(parent=None):
    """親の環境にある従量課金・別経路の兆候（子には渡さない。報告用）。"""
    parent = os.environ if parent is None else parent
    return sorted(k for k in parent if k.upper().startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_", "AWS_BEARER", "CLOUD_ML_"))
                  or k.upper() in ("CLAUDE_CODE_OAUTH_TOKEN",))


def evidence_of(check, init, argv):
    """起動時の確認の証跡（安全性の判断に必要な事実だけ）。認証情報・メール・組織・本文・作業フォルダの場所・システムプロンプトは含めない。"""
    def names(x):
        out = []
        for e in (x if isinstance(x, list) else []):
            out.append({k: str(e.get(k))[:80] for k in ("name", "source", "path") if isinstance(e, dict) and k in e} if isinstance(e, dict) else str(e)[:80])
        return out
    flags = [a for a in argv[1:] if str(a).startswith("--") or str(a) in ("-p",)]
    sc = check["slash_commands"]
    return {"tools_enabled": check["tools_enabled"], "mcp_servers": check["mcp_servers"], "plugins": names(check["plugins"]) if check["plugins"] != "absent" else "absent",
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
                "--no-session-persistence", "--system-prompt", SYSTEM_PROMPT]

    def preflight(self):
        """認証方式の確認（ローカルの状態表示。AI は呼ばない）。メールや組織IDは取り出さない。"""
        try:
            r = subprocess.run([*self.exe, "auth", "status"], capture_output=True, text=True, timeout=60, env=child_env(),
                               cwd=tempfile.gettempdir())
            d = json.loads(r.stdout)
        except Exception as e:  # noqa
            return {"auth": "unknown", "ok": False, "why": f"認証状態を取得できません（{type(e).__name__}）", "extra_billing_risk": "unknown"}
        ok = bool(d.get("loggedIn")) and d.get("authMethod") == "claude.ai" and d.get("apiProvider") == "firstParty"
        return {"auth": d.get("authMethod", "unknown"), "provider": d.get("apiProvider", "unknown"), "plan": d.get("subscriptionType", "unknown"),
                "ok": ok, "why": "" if ok else "サブスクリプション認証（claude.ai／firstParty）ではありません",
                "extra_billing_risk": bool(billing_signs()), "parent_env_signs": billing_signs()}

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
        out = p.stdout.decode("utf-8", errors="replace")
        events = []
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    events.append(json.loads(line))
                except ValueError:
                    pass
        init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
        res = next((e for e in reversed(events) if e.get("type") == "result"), None)
        used_tools = [b.get("name") for e in events if e.get("type") == "assistant"
                      for b in (e.get("message", {}).get("content") or []) if isinstance(b, dict) and b.get("type") == "tool_use"]
        models = sorted((res or {}).get("modelUsage", {}).keys()) or ([init["model"]] if init.get("model") else [])
        check = {"tools_enabled": init.get("tools", "unknown"), "mcp_servers": init.get("mcp_servers", "unknown"),
                 "plugins": init.get("plugins", "absent"), "slash_commands": init.get("slash_commands", "absent"),
                 "api_key_source": init.get("apiKeySource", "unknown"), "models": models, "tool_use": used_tools,
                 "stray_files": stray, "returncode": p.returncode, "init_seen": bool(init)}
        quota = parse_quota(events)
        self.last = {**check, "init_keys": sorted(init.keys()), "plugins_note": PLUGIN_NOTE}
        ev = evidence_of(check, init, self.argv())
        problems = []
        if not init:
            problems.append("起動時の情報（init）が得られず、ツール・設定の無効化を確認できません")
        else:
            if check["tools_enabled"] != []:
                problems.append(f"ツールが無効化されていません（{check['tools_enabled']}）")
            if check["mcp_servers"] not in ([],):
                problems.append(f"MCP が無効化されていません（{check['mcp_servers']}）")
            pl = check["plugins"]
            if pl not in ([], "absent"):
                bad = [x for x in (pl if isinstance(pl, list) else [pl]) if not (
                    isinstance(x, dict) and x.get("path") == "builtin" and str(x.get("source", "")).endswith("@builtin")
                    and x.get("name") in APPROVED_BUILTIN_PLUGINS and x.get("source") == f"{x.get('name')}@builtin")]
                if bad:
                    problems.append(f"承認されていないプラグインが有効です: {bad}")
            if str(check["api_key_source"]).lower() not in OK_KEY_SOURCES:
                problems.append(f"認証の経路が確認できません（apiKeySource={check['api_key_source']}）")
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
