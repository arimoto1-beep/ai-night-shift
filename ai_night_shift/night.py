"""S6-2 夜勤セッション：外部スケジューラが何度起動しても安全な 1 回分（tick）。常駐しない。
実行・許可・停止・再開は Runner（MVP-2）をそのまま使い、ここは「始めてよいか」の関門と、停止の分類と記録だけを持つ。
無人（M2）の有効化の記録と夜勤の許可（`--night`）は S6-3。ここでは、無人の指定は試験（Fake）からだけ渡せる。"""
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .fsutil import append_event, iso, read_events, read_json, utc_now, write_json_atomic
from .ledger import BudgetStop, Halt, QuotaPause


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
                      confirmed=False, note="", now=None):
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
           "ceilings": {k: ceilings[k] for k in CEILING_KEYS}, "first_call_allowed": bool(first_call_allowed),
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
        n = sum(1 for e in read_events(runner.box.data)
                if e.get("event") == "run_interrupted" and e.get("item") == it["id"] and e.get("category") == "budget" and e["ts"] >= since)
        if n >= cap:
            it["state"] = "held"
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
    if grant is not None and grant.used() and not ledger.quota_known(policy):
        # J8(a)：初回の呼び出しの後に、利用枠の信号を確認できなければ HALT
        return halt("first_call_no_signal", "初回の呼び出しの後も、利用枠の信号を確認できませんでした")
    if isinstance(st, QuotaPause):
        retry = st.until or (now().timestamp() + policy.get("night_retry_seconds", 3600))
        write_json_atomic(_state_path(data), {**load_state(data), "not_before": retry, "reason": st.reason})
        return end("pause", st.scope or "quota", st.reason, retry)
    if isinstance(st, BudgetStop):
        return end("pause", "budget", st.reason)
    if (data / "STOP").exists():
        return end("stopped", "stop", "停止の依頼で止まりました")
    st0 = load_state(data)
    if st0.pop("not_before", None) is not None:
        write_json_atomic(_state_path(data), st0)
    return end("done", "", "")
