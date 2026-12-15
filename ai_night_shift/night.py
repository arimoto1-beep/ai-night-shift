"""S6-2 夜勤セッション：外部スケジューラが何度起動しても安全な 1 回分（tick）。常駐しない。
実行・許可・停止・再開は Runner（MVP-2）をそのまま使い、ここは「始めてよいか」の関門と、停止の分類と記録だけを持つ。
無人（M2）の有効化の記録と夜勤の許可（`--night`）は S6-3。ここでは、無人の指定は試験（Fake）からだけ渡せる。"""
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .fsutil import append_event, iso, read_events, read_json, utc_now, write_json_atomic
from .ledger import BudgetStop, Halt, QuotaPause, ResponseFailure


class FirstCallGrant:
    """J8(a)：利用枠の信号が不明な無人運用で、実際の仕事の最初の 1 回だけを許す。使った記録は呼び出しの前に保存し、再起動で失わない。
    HALT の後の起動では復活しない。復活するのは、信号が確認できる状態に戻ったとき（reset）か、人間が明示したとき（--regrant-first-call）だけ。"""

    def __init__(self, data):
        self.path = Path(data) / "night" / "first_call.json"
        self.data = Path(data)

    def used(self):
        return self.path.exists()

    def take(self):
        if self.used():
            return False
        write_json_atomic(self.path, {"used": iso(utc_now())})
        append_event(self.data, "night_first_call")
        return True

    def reset(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


# ---------------------------------------------------------------- HALT（人間が解除するまで続く停止）
def halt_path(data):
    return Path(data) / "night" / "HALT"


def halt_state(data):
    p = halt_path(data)
    return read_json(p) if p.exists() else None


def set_halt(data, code, reason):
    if halt_path(data).exists():
        return halt_state(data)        # 最初の原因を残す
    rec = {"code": code, "reason": reason, "ts": iso(utc_now())}
    write_json_atomic(halt_path(data), rec)
    append_event(data, "night_halt", code=code)
    return rec


def clear_halt(data, reason, regrant_first_call=False):
    """人間が原因を確認した後の解除。HALT と、夜勤が消さずに保持している STOP を消す。初回呼び出しの許可は、明示しない限り復活しない。"""
    if not str(reason).strip():
        raise ValueError("解除の理由を指定してください")
    h = halt_state(data)
    for p in (halt_path(data), Path(data) / "STOP"):
        try:
            p.unlink()
        except FileNotFoundError:
            pass
    if regrant_first_call:
        FirstCallGrant(data).reset()
    append_event(data, "night_halt_cleared", was=(h or {}).get("code"), regrant=bool(regrant_first_call))
    return h


# ---------------------------------------------------------------- 無人運用の有効化の記録（S6-3。AD-14）
# 作るのは人間の操作だけ（対話の端末で、決まった文言を入力する）。**OS の権限制御の代わりではない**：同じ OS ユーザーのプロセスがファイルを直接書けば、
# 偽造も変更もできる。ここは、誤って無人で動くのを防ぐ「確認の記録」であって、悪意のある変更を構造的に防ぐものではない。
CONFIRM_PHRASE = "無人運用を有効にします"
CEILING_KEYS = ("max_calls_per_week", "quota_own_week_share", "quota_own_session_share", "quota_week_ceiling", "quota_five_hour_stop_at")


def enablement_path(data):
    return Path(data) / "enablement" / "current.json"


def load_enablement(data):
    p = enablement_path(data)
    return read_json(p) if p.exists() else None


def create_enablement(data, policy, *, profile, ceilings, days=30, windows=(), first_call_allowed=False, overage_checked=False,
                      confirmed=False, note="", now=None, session_hours=12):
    """有効化の記録を作る（既存の記録は履歴へ移し、置き換える）。HD-3 の判断が policy に記録されていなければ作らない。
    上限（天井）は全項目を明示する。日々の数値は policy.json に置き、**天井より緩い設定は、実行時に天井へ切り詰める**（緩和は再有効化）。"""
    now = now or utc_now()
    if not confirmed:
        raise ValueError("人間による確認が必要です（対話の端末で、決まった文言を入力してください）")
    hd3 = policy.get("hd3_decision")
    if not (isinstance(hd3, dict) and str(hd3.get("text", "")).strip()):
        raise ValueError("HD-3（利用条件）の人間の判断が、policy.json の hd3_decision に記録されていません。判断が済むまで、無人運用は有効にできません")
    if not overage_checked:
        raise ValueError("アカウント側で追加利用（従量課金）が無効であることを、人間が確認した旨の指定が必要です")
    missing = [k for k in CEILING_KEYS if not isinstance(ceilings.get(k), (int, float)) or isinstance(ceilings.get(k), bool) or ceilings[k] <= 0]
    if missing:
        raise ValueError("上限（天井）が足りません、または 0 以下です: " + ", ".join(missing))
    if not (isinstance(session_hours, (int, float)) and not isinstance(session_hours, bool) and session_hours > 0):
        raise ValueError("集計期間（時間）が不正です")
    if not (isinstance(days, (int, float)) and days > 0):
        raise ValueError("期限（日数）が不正です")
    if policy.get("exec_mode", "no_exec") != "no_exec":
        raise ValueError("無人運用は、実行方式 no_exec でだけ有効にできます")
    old = load_enablement(data)
    if old:
        hist = Path(data) / "enablement" / "history"
        hist.mkdir(parents=True, exist_ok=True)
        shutil.move(str(enablement_path(data)), str(hist / f"{old['id']}.json"))
    rec = {"id": "E" + now.strftime("%Y%m%dT%H%M%S"), "created": iso(now), "by": "human", "expires": now.timestamp() + days * 86400,
           "profile": profile, "auth": "claude.ai", "exec_mode": "no_exec", "windows": list(windows),
           "ceilings": {k: ceilings[k] for k in CEILING_KEYS}, "session_hours": session_hours, "signal_margin": policy.get("quota_signal_margin", 0.02), "first_call_allowed": bool(first_call_allowed),
           "overage_checked": True, "hd3": {k: str(hd3.get(k, ""))[:300] for k in ("date", "text")}, "note": str(note)[:300]}
    write_json_atomic(enablement_path(data), rec)
    append_event(data, "unattended_enabled", id=rec["id"], profile=profile, days=days)
    return rec


def disable_enablement(data, reason):
    if not str(reason).strip():
        raise ValueError("理由を指定してください")
    old = load_enablement(data)
    if old:
        hist = Path(data) / "enablement" / "history"
        hist.mkdir(parents=True, exist_ok=True)
        shutil.move(str(enablement_path(data)), str(hist / f"{old['id']}.json"))
        append_event(data, "unattended_disabled", id=old["id"])
    return old


def check_enablement(rec, policy, profile, preflight=None, now=None):
    """無人で起動してよいか。戻り値：(可否, 理由)。期限切れ・プロファイル・認証の種別・実行方式・時間帯の不一致は、起動しない（HALT ではない）。"""
    now = now or utc_now()
    if not rec:
        return False, "無人運用の有効化の記録がありません（HD-3 の判断の後に ans enable-unattended）"
    if rec["expires"] <= now.timestamp():
        return False, "有効化の期限が切れています。利用条件を再確認して、改めて有効化してください"
    if rec.get("profile") != profile:
        return False, f"有効化したプロファイル（{rec.get('profile')}）と、実行しようとしているもの（{profile}）が違います"
    if policy.get("exec_mode", "no_exec") != rec.get("exec_mode"):
        return False, "実行方式が、有効化したときと違います"
    if preflight is not None and preflight.get("auth") not in (None, rec.get("auth"), "fake"):
        return False, f"認証の種別（{preflight.get('auth')}）が、有効化したとき（{rec.get('auth')}）と違います"
    if rec.get("windows") and not in_window({"night_windows": rec["windows"]}, now.astimezone()):
        return False, "有効化した時間帯の外です"
    return True, ""


def effective_policy(policy, rec):
    """policy と有効化の天井の厳しいほう。戻り値：(政策, 天井へ切り詰めた項目の一覧)。None（判定しない）は、天井より緩い扱い。"""
    out, clamped = dict(policy), []
    for k, c in rec["ceilings"].items():
        v = policy.get(k)
        if v is None or v > c:
            out[k] = c
            clamped.append(k)
    # G5 の集計期間：短くすると、同じ上限でも実質的に緩くなる。有効化したときより短い設定は、有効化の期間へ戻す（延ばすのは自由）
    h, hc = policy.get("quota_own_session_hours", 12), rec.get("session_hours", 12)
    if h < hc:
        out["quota_own_session_hours"] = hc
        clamped.append("quota_own_session_hours")
    # 天井との比較の余裕：小さくすると実質的に上限を緩めることになる。有効化したときより小さい設定は、有効化の値へ戻す（大きくするのは自由）
    m, mc = policy.get("quota_signal_margin", 0.02), rec.get("signal_margin", 0.02)
    if m < mc:
        out["quota_signal_margin"] = mc
        clamped.append("quota_signal_margin")
    return out, clamped


# ---------------------------------------------------------------- 状態・時間帯
def _state_path(data):
    return Path(data) / "night" / "state.json"


def load_state(data):
    p = _state_path(data)
    return read_json(p) if p.exists() else {}


def in_window(policy, local):
    """稼働してよい時間帯か。night_windows が空なら終日（夜間限定にしない）。'23:00-06:30' のように日をまたげる。"""
    ws = policy.get("night_windows") or []
    if not ws:
        return True
    m = local.hour * 60 + local.minute
    for w in ws:
        a, b = w.split("-")
        s = int(a[:2]) * 60 + int(a[3:5])
        e = int(b[:2]) * 60 + int(b[3:5])
        if (s <= m < e) if s <= e else (m >= s or m < e):
            return True
    return False


def until_epoch(hhmm, now_local):
    """今から見て次に来る HH:MM の時刻（エポック秒）。"""
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    t = now_local.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now_local:
        t += timedelta(days=1)
    return t.timestamp()


def _limit_resumes(runner, now_iso):
    """上限で中断された回数が多い仕事は、保留にして次へ進む（許可し直すまで再実行しない）。許可後 24 時間の数で、許可し直すと数え直す。"""
    cap = runner.policy.get("night_max_resumes_per_item", 2)
    cut = iso(datetime.strptime(now_iso, "%Y-%m-%dT%H:%M:%S.%fZ") - timedelta(days=1))
    held = []
    for it in runner.bl.items():
        cur = runner.pm.current(it["id"])
        if not cur or it["state"] in ("held", "cancelled", "merged", "accepted", "in_review", "adopted"):
            continue
        since = max(cut, cur[0]["ts"])
        evs = [e for e in read_events(runner.box.data)
               if e.get("event") == "run_interrupted" and e.get("item") == it["id"] and e.get("category") in ("budget", "unknown") and e["ts"] >= since]
        n = len(evs)
        if n >= cap:
            nb = sum(1 for e in evs if e.get("category") == "budget")
            nu = n - nb       # 原因不明（AI の応答が得られなかった）の中断は、上限とは言わない。保留にする保護は、原因を問わず維持する
            it["state"] = "held"
            if nu:
                it["hold"] = {"kind": "direct_incomplete", "category": "unknown", "confidence": "原因不明の中断を含む",
                              "reason": f"中断が許可後 24 時間で {n} 回に達したため、保留にしました（内部の上限 {nb} 回、AI の応答が得られなかった原因不明の中断 {nu} 回。許可し直すと再実行できます）"}
            else:
                it["hold"] = {"kind": "direct_incomplete", "category": "budget", "confidence": "確定",
                              "reason": f"上限での中断が許可後 24 時間で {n} 回に達したため、保留にしました（許可し直すと再実行できます）"}
            runner.bl.save_item(it)
            held.append(it["id"])
    return held


def run_night(runner, unattended=False, until=None, preflight=None, now=None, enablement=None):
    """夜勤の 1 回分。戻り値は、夜の記録（night/sessions/ にも保存する）。AI を呼ぶのは、許可された仕事の実行とその確認だけ。"""
    now = now or utc_now
    data, policy, ledger = Path(runner.box.data), runner.policy, runner.ledger
    t0 = now()
    rec = {"id": "S" + t0.strftime("%Y%m%dT%H%M%S%f")[:18], "started": iso(t0), "unattended": bool(unattended),
           "stop": None, "log": [], "runs": [], "calls": 0, "quota_first": None, "quota_last": None}

    def end(kind, code="", reason="", until_ts=None):
        rec["stop"] = {"kind": kind, "code": code, "reason": reason, "until": until_ts}
        rec["finished"] = iso(now())
        obs = ledger.observations()
        rec["quota_last"] = obs[-1][1] if obs else None
        write_json_atomic(data / "night" / "sessions" / f"{rec['id']}.json", rec)
        append_event(data, "night_session", id=rec["id"], kind=kind, code=code)
        try:       # CLI を使わずに読める同じ内容のファイル。報告の失敗で、夜勤の記録を失わない
            write_latest(data, build_report(data, policy, now()))
        except Exception:  # noqa
            pass
        return rec

    def halt(code, reason):
        set_halt(data, code, reason)
        return end("halt", code, reason)

    # ---- 入口の関門（AI を呼ばない） ----
    h = halt_state(data)
    if h:
        return end("skipped", "halt", f"HALT 中です（{h['code']}：{h['reason']}）。原因を確認し、ans night --clear-halt \"理由\"")
    if (data / "STOP").exists():
        return end("skipped", "stop", "停止の依頼があります（消さずに保持しています）。続けるには ans night --clear-halt \"理由\"")
    if unattended:
        okay, why = check_enablement(enablement, policy, runner.profile, preflight, t0)
        if not okay:
            return end("skipped", "enablement", why)
        eff, clamped = effective_policy(policy, enablement)
        policy.update(eff)       # 天井より緩い設定は、天井へ切り詰める（緩和には再有効化が要る）
        if clamped:
            rec["log"].append("有効化の上限に合わせて、設定を切り詰めました: " + ", ".join(clamped))
    nb = load_state(data).get("not_before")
    if nb and nb > t0.timestamp():
        return end("skipped", "waiting", "利用枠の回復を待っています", nb)
    if not in_window(policy, t0.astimezone()):
        return end("skipped", "window", "稼働する時間帯の外です")
    deadline = until_epoch(until, t0.astimezone()) if until else None
    if preflight is not None and not preflight.get("ok"):
        return halt("auth", preflight.get("why") or "認証の状態を確認できません")
    cap = policy.get("night_max_consecutive_errors", 3)
    if ledger.error_streak() >= cap:
        return halt("error_streak", f"AI の呼び出しが続けて {cap} 回エラーになりました")

    # ---- 実行 ----
    held = _limit_resumes(runner, iso(t0))
    if held:
        rec["log"].append("上限での中断が続いたため保留にしました: " + ", ".join(held))
    runner.unattended = bool(unattended)
    grant = FirstCallGrant(data) if (unattended and enablement.get("first_call_allowed")) else None    # J8：有効化で明示したときだけ。既定は認めない
    runner.first_call = grant
    if deadline:
        policy["max_run_seconds"] = max(1, min(policy.get("max_run_seconds", 900), int(deadline - t0.timestamp())))
    todo, skipped = runner.select()
    rec["log"] += [f"{i}: {why}" for i, why, _ in skipped]
    if not todo:
        return end("idle", "no_work", "実行できる仕事がありません（AI は呼んでいません）")
    before = {r["id"] for r in runner.store.all()}
    intents_before = ledger.count_calls()
    rec["quota_first"] = (ledger.observations() or [(0, None)])[-1][1]
    rec["log"] += runner.run_all(keep_stop=True)
    rec["runs"] = sorted({r["id"] for r in runner.store.all()} - before)
    rec["calls"] = ledger.count_calls() - intents_before

    # ---- 停止の分類（上位モデルへは切り替えない） ----
    st = runner.last_stop
    if isinstance(st, Halt):
        return halt(st.code or "halt", st.reason)
    if ledger.error_streak() >= cap:
        return halt("error_streak", f"AI の呼び出しが続けて {cap} 回エラーになりました")
    if grant is not None and grant.used() and rec["calls"] > 0:
        if not ledger.quota_known(policy):
            # J8(a)：初回の呼び出しの後に、利用枠の信号を確認できなければ HALT
            return halt("first_call_no_signal", "初回の呼び出しの後も、利用枠の信号を確認できませんでした")
    if isinstance(st, QuotaPause):
        retry = st.until or (now().timestamp() + policy.get("night_retry_seconds", 3600))
        write_json_atomic(_state_path(data), {**load_state(data), "not_before": retry, "reason": st.reason})
        return end("pause", st.scope or "quota", st.reason, retry)
    if isinstance(st, ResponseFailure):
        return end("pause", "response_failure", st.reason)      # 原因不明。上限（budget）とは区別する。停止の扱い（一時停止・再開）は同じ
    if isinstance(st, BudgetStop):
        return end("pause", "budget", st.reason)
    if (data / "STOP").exists():
        return end("stopped", "stop", "停止の依頼で止まりました")
    if grant is not None and grant.used() and rec["calls"] > 0 and _rearm_ok(ledger, policy, data, now().timestamp()):
        grant.reset()
    st0 = load_state(data)
    if st0.pop("not_before", None) is not None:
        write_json_atomic(_state_path(data), st0)
    return end("done", "", "")


def _rearm_ok(ledger, policy, data, t):
    """次回の起動のために、初回呼び出しの枠を戻してよいか（毎回の起動で、利用枠が不明な状態から最大 1 回の呼び出しを許す仕組みになる。J8 の拡張）。
    すべてを満たすときだけ：この回に実際の仕事の呼び出しがあった（呼び出し側で確認）／その呼び出しから有効な信号が取れた／
    認証・追加利用・安全停止・エラーの続きがない（そこは上で HALT として返っている）／警告状態でない／利用上限（余裕を含む）に達していない／STOP がない。
    ここまでの経路では、この回は上限などの停止を起こしていない（QuotaPause・BudgetStop・STOP は上で返る）。"""
    if (Path(data) / "STOP").exists() or not ledger.quota_known(policy, t):
        return False
    obs = ledger.observations()
    if not obs or "allowed_warning" in obs[-1][1].get("statuses", []) or obs[-1][1].get("overage_in_use"):
        return False
    try:
        return ledger.quota_check(policy, unattended=False, now=t) == "ok"      # 天井・自身の上限（余裕を含む）に達していないこと
    except BudgetStop:
        return False


# ---------------------------------------------------------------- 朝の報告（S6-4。AI を使わない。既存の記録から作る）
# 値の区別：【実測】記録にある値（CLI の報告・観測）／【推定】差分などから計算した値（正確でも保証でもない）／【不明】確認できない値（0 や余裕ありとは扱わない）
def _local(epoch):
    return datetime.fromtimestamp(epoch).astimezone().strftime("%m/%d %H:%M")


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def build_report(data, policy, now=None, hours=24):
    from .backlog import Backlog
    from .ledger import Ledger
    from .permits import Permits
    from .run import CATEGORY_JA, RunStore
    now = now or utc_now()
    t, since = now.timestamp(), iso(now - timedelta(hours=hours))
    data = Path(data)
    bl, led, pm = Backlog(data), Ledger(data), Permits(data)
    L = [f"■ 夜の記録（直近 {hours:g} 時間。【実測】記録にある値／【CLI報告・概算費用】実際の課金額・利用枠の消費量とは異なる／【推定】計算した値で保証ではない／【不明】確認できない値）"]

    # 停止した理由と、次に実行できる時刻
    sessions = []
    sd = data / "night" / "sessions"
    for p in sorted(sd.glob("S*.json")) if sd.exists() else []:
        r = read_json(p)
        if r.get("started", "") >= since:
            sessions.append(r)
    kinds = {}
    for r in sessions:
        kinds[r["stop"]["kind"]] = kinds.get(r["stop"]["kind"], 0) + 1
    h, st = halt_state(data), load_state(data)
    L.append(f"  夜勤の起動 {len(sessions)} 回" + ("（" + "、".join(f"{k} {v}" for k, v in sorted(kinds.items())) + "）" if kinds else "（記録なし）"))
    if sessions:
        s = sessions[-1]["stop"]
        L.append(f"  最後の起動：{s['kind']}" + (f"（{s['code']}）" if s["code"] else "") + (f" {s['reason']}" if s["reason"] else ""))
    if h:
        L.append(f"  停止の理由：HALT（{h['code']}）{h['reason']}／次に実行できる時刻：HALT を解除するまで、実行しません")
    elif st.get("not_before") and st["not_before"] > t:
        L.append(f"  停止の理由：{st.get('reason') or '利用枠の回復待ち'}／次に実行できる時刻：{_local(st['not_before'])} 以降の起動")
    else:
        L.append("  次に実行できる時刻：制限なし（次の起動で、許可された仕事があれば実行します）")
    if policy.get("night_windows"):
        L.append("  稼働する時間帯：" + "、".join(policy["night_windows"]))

    # 実行した仕事と成果物
    runs = [r for r in RunStore(data).all() if r.get("ts", "") >= since]
    L.append(f"  実行した仕事 {len(runs)} 件")
    label = {"accepted": "実行済み（別の AI の確認あり。人の確認と採用はまだ）", "in_review": "人間のレビュー待ち", "incomplete": "完了できず保留", "blocked": "先に必要な仕事を待ち"}
    for r in runs:
        try:
            title = bl.get_item(r["item"])["title"]
        except Exception:  # noqa
            title = ""
        o = r.get("outcome")
        txt = label.get(o) or ("途中（" + ((r.get("interrupted") or {}).get("reason") or "原因不明") + "）")
        if o == "accepted" and r.get("basis") != "independent_ai":
            txt = "実行済み（AI の自己申告のみ。人の確認と採用はまだ）"
        if o == "incomplete":
            txt += f"：{CATEGORY_JA.get(r.get('category'), '?')}／{r.get('reason', '')[:80]}"
        L.append(f"    {r['item']} {title}：{txt}" + (f" → ans result {r['item']}" if o in ("accepted", "in_review") else ""))

    # AI の呼び出し回数・利用量
    recs = led.records()
    calls = [r for r in recs if r.get("type") == "intent" and r["ts"] >= since]
    res = [r for r in recs if r.get("type") == "result" and r["ts"] >= since]
    by = {}
    for r in res:
        by[r["status"]] = by.get(r["status"], 0) + 1
    unfinished = len(calls) - len(res)
    cost = [_num((r.get("usage") or {}).get("cost_usd_estimate")) for r in res]
    L.append(f"  AI の呼び出し【実測】{len(calls)} 回（" + ("、".join(f"{k} {v}" for k, v in sorted(by.items())) or "結果なし")
             + (f"、結果の記録なし {unfinished}" if unfinished > 0 else "") + "）")
    known = [c for c in cost if c is not None]
    L.append(f"  【CLI報告・概算費用】合計 {sum(known):.4f} ドル（CLI が報告した値の合計）" + (f"（{len(cost) - len(known)} 回分は【不明】）" if len(known) < len(cost) else "")
             + "（クライアント側の概算で、実際の課金額や利用枠の消費量とは異なる。実測値ではない）")
    unk = sum(1 for c in calls if str(c.get("quota_state", "")).startswith("unknown"))
    if unk:
        L.append(f"  利用枠の状態が不明なまま呼び出した回数【実測】{unk} 回")

    # 利用枠
    unit = policy.get("quota_unit")
    obs = led.observations()
    if obs:
        ts, q = obs[-1]
        parts = []
        for name, jp in (("five_hour", "5 時間枠"), ("seven_day", "週間枠")):
            w = (q.get("windows") or {}).get(name) or {}
            u, rs = w.get("utilization"), w.get("resets_at")
            parts.append(f"{jp} " + (f"{u}" if u is not None else "【不明】") + (f"（リセット {_local(rs)}）" if rs else ""))
        age = "古い（" + str(int((t - ts) // 60)) + " 分前）" if t - ts > policy.get("quota_max_age_seconds", 900) else "新しい"
        L.append(f"  アカウント全体の利用枠【実測】（普段使いを含む。{_local(ts)} に観測、{age}）：" + "、".join(parts)
                 + ("" if unit else "　※単位が未確認のため、判定には使っていません【不明】")
                 + ("　※追加利用の兆候あり" if q.get("overage_in_use") else "")
                 + ("　※警告状態（allowed_warning）：無人では新しい呼び出しをしません。再開は人間が判断します" if "allowed_warning" in q.get("statuses", []) else ""))
    else:
        L.append("  アカウント全体の利用枠：【不明】（信号がまだ得られていません）")
    if unit:
        wk = led.own_week(policy, t)
        ss = led.own_week(policy, t, since=t - policy.get("quota_own_session_hours", 12) * 3600)
        hrs = policy.get("quota_own_session_hours", 12)
        L.append(f"  AI夜勤自身の消費：今週 補正前の観測差分【実測の差】{wk['raw']:.3f} → 安全側の補正後【推定】{wk['share']:.3f}"
                 f"（観測の区間 {wk['chains']} 個 × 補正 {wk['margin']:g}）。直近 {hrs} 時間 補正前 {ss['raw']:.3f} → 補正後【推定】{ss['share']:.3f}")
        L.append(f"    ※推定は保証された上限ではありません。人間の利用が混ざる過大評価と、観測の欠けによる過小評価の両方がありうる。増分 0 でも消費ゼロとは判断しません。"
                 f"直前の観測がなく消費を求められない呼び出し {wk['unattributed_calls']} 回【不明】")
    else:
        L.append("  AI夜勤自身の消費：【不明】（利用枠の単位が未確認のため、推定していません）")

    # 保留・見つけた仕事
    held = [i for i in bl.items() if i["state"] == "held"]
    L.append(f"  保留した仕事 {len(held)} 件")
    for i in held:
        hd = i.get("hold") or {}
        why = {"direct_incomplete": "直接実行では完了できませんでした：" + CATEGORY_JA.get(hd.get("category"), "原因を判断できない"),
               "blocked": "先に必要な仕事を待っています：" + ", ".join(i.get("blocked_by", [])),
               "capability": "必要な環境能力が確認されていません"}.get(hd.get("kind"), hd.get("reason") or "")
        L.append(f"    {i['id']} {i['title']}：{why}" + (f"（{hd['reason'][:80]}）" if hd.get("reason") and hd.get("kind") == "direct_incomplete" else ""))
    found = [i for i in bl.items() if i.get("origin") == "ai_discovered" and i.get("created_utc", "") >= since and i["state"] not in ("cancelled", "merged")]
    L.append(f"  AI が見つけた新しい仕事 {len(found)} 件（実行は未許可）")
    for i in found:
        L.append(f"    {i['id']} {i['title']}（{(i.get('discovered_from') or {}).get('item', '?')} の実行中に発見）→ ans item {i['id']}")

    # 人間の判断が必要なこと
    need = []
    if h:
        need.append(f"HALT（{h['code']}）の原因を確認して解除する → ans night --clear-halt \"理由\"")
    en = load_enablement(data)
    if en:
        ok_, why_ = check_enablement(en, policy, en.get("profile"), None, now)
        if not ok_:
            need.append("無人運用の有効化が使えません：" + why_)
    elif sessions and sessions[-1]["stop"].get("code") == "enablement":
        need.append("無人の起動が拒否されました：" + sessions[-1]["stop"]["reason"])
    if found:
        need.append(f"見つけた仕事 {len(found)} 件を、実行するか判断する（許可は ans allow）")
    review = [i for i in bl.items() if i["state"] in ("accepted", "in_review")]
    if review:
        need.append(f"成果物 {len(review)} 件の確認と採用（ans review）。AI の確認は人が確かめたことではありません")
    if held:
        need.append(f"保留 {len(held)} 件の扱い（内容を直す／許可し直す／取り消す）")
    asks = bl.decisions("open")
    if asks:
        need.append(f"お答え待ちの質問 {len(asks)} 件（ans questions）")
    L.append("  ■ あなたの判断が必要なこと" + ("" if need else "：今はありません"))
    L += [f"    ・{x}" for x in need]
    return L


def write_latest(data, lines):
    from .fsutil import write_bytes_atomic
    write_bytes_atomic(Path(data) / "night" / "LATEST.md", ("\n".join(lines) + "\n").encode("utf-8"))
