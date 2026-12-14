"""S6-2 夜勤セッション：外部スケジューラが何度起動しても安全な 1 回分（tick）。常駐しない。
実行・許可・停止・再開は Runner（MVP-2）をそのまま使い、ここは「始めてよいか」の関門と、停止の分類と記録だけを持つ。
無人（M2）の有効化の記録と夜勤の許可（`--night`）は S6-3。ここでは、無人の指定は試験（Fake）からだけ渡せる。"""
import json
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


def run_night(runner, unattended=False, until=None, preflight=None, now=None):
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
    grant = FirstCallGrant(data) if unattended else None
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
    if unattended and grant.used() and not ledger.quota_known(policy):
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
