"""Ledger（最小）：全 AI 呼び出しを、開始前に「意図」、完了後に「結果」で追記する。予算ゲートの判定もここ。"""
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .fsutil import APPEND_LOCK, APPEND_TIMEOUT, StoreError, append_line, hold, iso, read_events


class BudgetStop(Exception):
    """上限に達した。品質・能力の不足ではない（paused:window / paused:quota）。"""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class QuotaPause(BudgetStop):
    """利用枠・内部上限による停止。枠の回復（until：UTC のエポック秒。不明なら None）で続けられる。人間の操作は要らない。"""

    def __init__(self, reason, scope="", until=None):
        super().__init__(reason)
        self.scope, self.until = scope, until


class ResponseFailure(BudgetStop):
    """AI の応答が得られなかった（利用上限・認証・安全停止・追加利用のどれにも当たらない）。原因は特定できない。内部の上限（BudgetStop）とは区別して記録する。
    BudgetStop を継承するので、既存の停止の扱い（保存して止まる・再開できる）は変わらない。"""

    def __init__(self, status):
        super().__init__(f"AI の応答が得られませんでした（{status}）。原因は特定できていません（利用上限・認証・安全停止の判定には当たりませんでした）")
        self.status = status


class Halt(BudgetStop):
    """人間が原因を確認するまで続ける停止（認証・追加利用・安全検査の失敗・利用枠の信号が確認できない無人運用）。枠が回復しても自動では再開しない。"""

    def __init__(self, reason, code=""):
        super().__init__(reason)
        self.code = code


DEFAULT_POLICY = {
    "profiles": ["fake"],                 # 許可リスト（人間だけが変える：policy.json）
    "max_calls_per_run": 6,
    "max_calls_per_day_unattended": 30,   # 無人運用の 1 日の上限（有人の max_calls_per_day とは別。従来の既定 30 のまま）
    "max_calls_per_day": 100,             # T009：自然な対話で気軽に使えるよう、暫定の初期値を 100 にした（方針ファイルの明示の値は変わらない）
    "max_interpret_per_session": 50,      # T009：1 回の対話（ans talk）での意図の解釈の上限。仕事の実行の上限（max_calls_per_run）とは別。累計・1日の上限・台帳は共有
    "max_input_chars": 20000,             # 1回の呼び出しに送る文字数の上限
    "max_new_items_per_entry": 5,
    "max_user_questions_per_run": 5,
    "max_calls_total_by_profile": {},     # 例：{"haiku": 4}（全期間の合計。試験運用の上限）
    "max_run_seconds": 900,               # 1回の実行の全体の時間
    "max_calls_per_item": 3,              # S4：1つの仕事に使える呼び出し（実行1＋形式の不備のやり直し1＋独立した確認1）
    "exec_mode": "no_exec",               # N-1：実行方式（環境ごとに人間が設定）。現在は no_exec（生成コードを実行しない）だけ
    "max_code_rounds": 2,                 # E-1：コードの仕事で、AI に変更を返させる回数（確認コマンドの結果を見て直す往復を含む）
    "code_run_seconds": 60,               # E-1：確認コマンド1つの実行時間の上限（通信は遮断）
    "max_discoveries_per_run": 3,         # S4：1回の実行で、発見した仕事として追加できる件数
    # ---- S6-1：利用枠の信号。既定はすべて「判定しない」（MVP-2 の動作を変えない）。数値は実 AI での較正（S6-6）の後に人間が決める ----
    "max_calls_per_week": None,           # 直近 7 日の呼び出し回数の上限（内部の安全網。None なら見ない）
    "quota_unit": None,                   # 信号の単位：None（未確認。信号は「不明」として扱う）／"fraction"（0〜1）／"percent"（0〜100）
    "quota_max_age_seconds": 900,         # これより古い信号は「不明」
    "quota_attribution_seconds": 600,     # 直前の観測との間隔がこれ以内の増分だけを、AI夜勤の消費とみなす（人間の利用が混ざりうる上側の見積り）
    "quota_resume_margin_seconds": 120,   # 枠のリセット時刻の後に置く余裕
    "quota_five_hour_stop_at": None,      # 5 時間枠の使用割合がこれ以上なら新規呼び出しを止める（アカウント全体の値）
    "quota_week_ceiling": None,           # 週間枠の使用割合がこれ以上なら止める。普段使い用の枠を残す（アカウント全体の値）
    "quota_own_session_share": None,      # G5：直近 quota_own_session_hours 時間の自身の消費（推定）の上限。無人運用の開始前に必要
    "quota_own_session_hours": 12,
    "quota_signal_margin": 0.02,          # 天井（5 時間・週間）との比較で、信号に足す余裕（割合）。暫定の安全マージンで、観測誤差や次の呼び出しの消費を保証しない。天井が None なら使わない
    "quota_estimate_margin": 0.01,        # AI夜勤自身の消費の推定で、連続した観測の区間ごとに足す補正（割合）。画面と信号の差（1 パーセントポイント）が根拠【暫定】
    "quota_own_week_share": None,         # AI夜勤自身の週間消費（推定。正確な値でも保証された上限でもない）がこれ以上なら止める
    # ---- S6-2：夜勤セッション ----
    "night_windows": [],                  # 稼働してよい時間帯（現地時刻）。例：["23:00-06:30"]。空なら終日（夜間限定にしない）
    "night_retry_seconds": 3600,          # 利用上限で止まり、回復の時刻が不明なときに、次に試すまでの待ち
    "night_max_consecutive_errors": 3,    # 続けてエラーになったら HALT
    "night_max_resumes_per_item": 2,      # 1 つの仕事が、上限で中断された回数（許可後 24 時間）の上限
}

QUOTA_WINDOWS = ("five_hour", "seven_day")


def read_policy_file(pkg):
    """方針ファイルを重ねた方針と、ファイルが明示した項目名を返す。"""
    p = Path(os.environ["ANS_POLICY"]) if os.environ.get("ANS_POLICY") else Path(pkg) / "config" / "policy.json"
    pol = dict(DEFAULT_POLICY)
    loaded = {}
    if p.exists():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8-sig"))      # Windows PowerShell の BOM つき UTF-8 も読む
        except ValueError as e:
            raise StoreError(f"方針ファイルを読めません（{p.name}: {e}）。何も変更せずに止めます") from e
        if not isinstance(loaded, dict):
            raise StoreError(f"方針ファイルの形式が正しくありません（{p.name}）。何も変更せずに止めます")
        pol.update(loaded)
    return pol, set(loaded)


def load_policy(pkg, data=None):
    """data を渡したときだけ、実 AI の利用の同意記録（T008）を反映する。無人運用の経路は data を渡さない（同意と独立）。"""
    pol, keys = read_policy_file(pkg)
    if data is not None:
        from . import settings
        settings.apply(pol, keys, data)
    return pol


_SHAPE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")


def quota_shape(obj, depth=0):
    """信号の「構造」だけを取り出す（項目名と型。値は含めない）。観測のためで、判定には使わない。
    項目名は英数字と下線の短いものだけ（識別子らしいものは「<other>」にまとめる）。深さ 4・1 階層 30 項目まで。"""
    if isinstance(obj, dict):
        if depth >= 4:
            return "dict"
        out = {}
        for k in sorted(obj, key=str)[:30]:
            name = k if isinstance(k, str) and _SHAPE_NAME.match(k) else "<other>"
            out[name] = quota_shape(obj[k], depth + 1)
        return out
    if isinstance(obj, bool):
        return "bool"
    if isinstance(obj, int):
        return "int"
    if isinstance(obj, float):
        return "float"
    if isinstance(obj, str):
        return "str"
    if isinstance(obj, list):
        return "list"
    return "null" if obj is None else "other"


def _clean_shape(sh, depth=0):
    """保存済み・受け取った構造を再び検査する（型名と項目名だけを通す）。"""
    if isinstance(sh, dict) and depth < 5:
        return {(k if isinstance(k, str) and _SHAPE_NAME.match(k) else "<other>"): _clean_shape(v, depth + 1)
                for k, v in list(sh.items())[:30]}
    return sh if sh in ("dict", "bool", "int", "float", "str", "list", "null", "other") else "other"


# 状態名の許可リスト：**観測で確認した値だけ**を入れる（これ以外は「unknown」として保存する）。意味が確認できていない名前は、判定には使わない。
# 確認済み：status の allowed_warning（S6-5 段階 A の実 AI の観測）。
# overageStatus・rateLimitType・overageDisabledReason は、実際の値をまだ確認していないため空（すべて unknown）。観測で確かめた名前だけを、人間の承認で足す。
# 未確認の候補（実装には入れない。S6_5_STAGE_A_RESULT.md に記録）：status の allowed・rejected、rateLimitType の five_hour・seven_day など。
KNOWN_NAMES = {
    "status": {"allowed_warning"},
    "overage_status": set(),
    "rate_limit_type": set(),
    "overage_disabled_reason": set(),
}
NAME_KEYS = tuple(KNOWN_NAMES)


def safe_name(v, key="status"):
    """許可リストにある状態名だけを通す。それ以外（未知の名前・識別子・長い文字列・None）は「unknown」（不明）。
    通した名前は観測のために保存するだけで、判定に使うのは status の allowed_warning・rejected だけ。"""
    return v if isinstance(v, str) and v in KNOWN_NAMES.get(key, ()) else "unknown"


def clean_quota(q):
    """信号から、判定に要る値だけを取り出す（数値・真偽・短い状態名のみ。アカウント情報は持たない）。"""
    if not isinstance(q, dict):
        return None
    out = {"statuses": sorted({safe_name(x, "status") for x in (q.get("statuses") or [])})[:5],
           "overage_in_use": q.get("overage_in_use") is True, "windows": {}}
    if isinstance(q.get("names"), dict):      # 観測用：状態名（判定には使わない）
        out["names"] = {k: sorted({safe_name(x, k) for x in v})[:5] for k, v in q["names"].items()
                        if k in NAME_KEYS and k != "status" and isinstance(v, (list, tuple))}
    for name in QUOTA_WINDOWS:
        w = (q.get("windows") or {}).get(name)
        if isinstance(w, dict):
            u, r = w.get("utilization"), w.get("resets_at")
            out["windows"][name] = {"utilization": float(u) if isinstance(u, (int, float)) and not isinstance(u, bool) else None,
                                    "resets_at": float(r) if isinstance(r, (int, float)) and not isinstance(r, bool) and 1e9 < r < 1e10 else None}
    if isinstance(q.get("shape"), list):      # 観測用（P1）。判定には使わない
        out["shape"] = [_clean_shape(x) for x in q["shape"][:5]]
    return out


class Ledger:
    def __init__(self, data, now=None):
        self.path = Path(data) / "ledger" / "ledger.jsonl"
        self._now = now or (lambda: datetime.now(timezone.utc))      # 試験で時計を差し替える

    def _append(self, rec):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        append_line(self.path.parent.parent, self.path, line)      # 短い追記ロックの中で（同時の追記で行を失わない）

    def reserve(self, policy, run_id, input_chars, profile, purpose, unattended=False, first_call=None, before=None):
        """呼び出しの枠の確保：上限を数えることと、意図を書くことを、1 つの短いロックの中で行う（数えてから書くまでの間に、
        ほかの実行が割り込んで上限を超えないように）。意図の記録が、そのまま確保になる。結果のない意図も、使ったものとして数える。
        before：数える前に呼ぶ（停止の依頼の確認など。止めるときは例外）。戻り値：呼び出しの ID。"""
        with hold(self.path.parent.parent, APPEND_LOCK, timeout=APPEND_TIMEOUT):
            if before:
                before()
            qstate = self.gate(policy, run_id, input_chars, profile, unattended=unattended, first_call=first_call)
            return self.intent(profile, purpose, input_chars, run_id, quota_state=qstate)

    def intent(self, profile, purpose, input_chars, run_id, quota_state=None):
        cid = uuid.uuid4().hex[:12]
        rec = {"ts": iso(self._now()), "type": "intent", "call_id": cid, "run": run_id, "profile": profile,
               "purpose": purpose, "input_chars": input_chars}
        if quota_state:
            rec["quota_state"] = quota_state      # 呼び出しの時点の利用枠の状態（ok／off／unknown:理由）。取れない値は欠測として残す
        self._append(rec)
        return cid

    def result(self, cid, status, usage, model, stop_reason="unknown", note="", evidence=None, quota=None):
        rec = {"ts": iso(self._now()), "type": "result", "call_id": cid, "status": status,
               "usage": usage, "model": model or "unknown", "stop_reason": stop_reason, "note": note}
        if evidence:
            rec["evidence"] = evidence
        q = clean_quota(quota)
        if q:
            rec["quota"] = q
        self._append(rec)

    def records(self):
        if not self.path.exists():
            return []
        out = []
        for l in self.path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(l))
            except ValueError:
                pass
        return out

    def count_calls(self, run=None, since=None):
        n = 0
        for r in self.records():
            if r.get("type") != "intent":
                continue
            if run and r.get("run") != run:
                continue
            if since and r["ts"] < iso(since):
                continue
            n += 1
        return n

    def count_profile(self, profile):
        return sum(1 for r in self.records() if r.get("type") == "intent" and r.get("profile") == profile)

    # ---- 利用枠の信号（S6-1）。事前に問い合わせる手段はないので、直前の呼び出しの信号だけを使う。確認のためだけの呼び出しはしない ----
    @staticmethod
    def _epoch(ts):
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc).timestamp()

    def observations(self):
        """信号のある結果を時刻順に返す：[(エポック秒, 信号)]"""
        out = []
        for r in self.records():
            if r.get("type") == "result" and r.get("quota"):
                try:
                    out.append((self._epoch(r["ts"]), r["quota"]))
                except ValueError:
                    pass
        return out

    @staticmethod
    def _scale(policy):
        return {"fraction": 1.0, "percent": 100.0}.get(policy.get("quota_unit"))

    def window_state(self, policy, name, now=None):
        """('ok', 割合, リセット時刻) か ('unknown', 理由, None)。単位が未確認・古い・範囲外・リセット後は「不明」（0 や余裕ありとして扱わない）。"""
        now = now if now is not None else self._now().timestamp()
        scale = self._scale(policy)
        if scale is None:
            return "unknown", "信号の単位が未確認です", None
        obs = self.observations()
        if not obs:
            return "unknown", "利用枠の信号がまだ得られていません", None
        t, q = obs[-1]
        if now - t > policy.get("quota_max_age_seconds", 900):
            return "unknown", "利用枠の信号が古いです", None
        w = (q.get("windows") or {}).get(name)
        if not w or w.get("utilization") is None:
            return "unknown", f"{name} の信号がありません", None
        if w.get("resets_at") is not None and w["resets_at"] <= now:
            return "unknown", f"{name} の枠がリセットされた後で、信号が無効です", None
        u = w["utilization"] / scale
        if not 0.0 <= u <= 1.0:
            return "unknown", f"{name} の値が範囲外です", None
        return "ok", u, w.get("resets_at")

    def stale_value(self, policy, name, now):
        """古くなった信号の最後の値（割合）。**止める方向にだけ使う**：古い値が天井以上なら、新しい値は分からなくても止める（枠がリセットされるまで）。
        古い値が低くても「余裕あり」とは扱わない。単位が未確認・範囲外・リセット後・信号なしは None。"""
        scale = self._scale(policy)
        obs = self.observations()
        if scale is None or not obs:
            return None
        w = (obs[-1][1].get("windows") or {}).get(name)
        if not w or w.get("utilization") is None or w.get("resets_at") is None or w["resets_at"] <= now:
            return None
        u = w["utilization"] / scale
        return (u, w["resets_at"]) if 0.0 <= u <= 1.0 else None

    def own_week(self, policy, now=None, since=None):
        """AI夜勤自身の、今の週間枠での消費の【推定】（割合）。直前の観測との間隔が短い呼び出しの増分だけを足す。
        戻り値：raw＝補正前の観測差分の合計、share＝raw に、連続した観測の区間ごとに quota_estimate_margin を足した安全側の推定、
        chains＝区間の数、unattributed_calls＝直前の観測がなく増分を求められない呼び出し（消費は不明）。
        増分が 0 でも区間があれば補正を足す（消費ゼロとは判断しない）。人間の利用が混ざれば過大、観測のない間は過小になりうる。保証された上限ではない。
        枠のリセットで新しい週に変わったら数え直す。"""
        scale = self._scale(policy)
        if scale is None:
            return None
        now = now if now is not None else self._now().timestamp()
        mg = policy.get("quota_estimate_margin", 0.01)
        total, unattr, chains, in_chain, prev, cur = 0.0, 0, 0, False, None, None
        for t, q in self.observations():
            w = (q.get("windows") or {}).get("seven_day") or {}
            u, rs = w.get("utilization"), w.get("resets_at")
            if u is None or rs is None or rs <= now - 1:
                prev, in_chain = None, False
                continue
            cur = cur if cur is not None else rs
            if rs != cur and abs(rs - cur) > 60:      # 別の週の窓
                if rs > cur:
                    cur, total, unattr, chains, in_chain = rs, 0.0, 0, 0, False
                else:
                    prev, in_chain = None, False
                    continue
            if prev and prev[2] == rs and t - prev[0] <= policy.get("quota_attribution_seconds", 600):
                if since is None or t >= since:
                    total += max(0.0, (u - prev[1]) / scale)
                    if not in_chain:
                        chains, in_chain = chains + 1, True
            else:
                unattr += 1
                in_chain = False
            prev = (t, u, rs)
        return {"raw": round(total, 6), "share": round(total + mg * chains, 6), "chains": chains, "margin": mg, "unattributed_calls": unattr}

    def error_streak(self):
        """直近の結果が、続けて `error` だった回数（利用上限・認証・安全停止は含めない。成功で 0 に戻る）。"""
        n = 0
        for r in reversed(self.records()):
            if r.get("type") != "result":
                continue
            if r.get("status") != "error":
                break
            n += 1
        return n

    def quota_known(self, policy, now=None):
        """5 時間枠と週間枠の両方の信号が、確認できる状態か（単位・古さ・範囲・リセット後を含む）。"""
        return all(self.window_state(policy, n, now)[0] == "ok" for n in QUOTA_WINDOWS)

    def quota_check(self, policy, unattended=False, now=None, first_call=None):
        """呼び出しの前の利用枠の判定。戻り値は状態の文字列（ok／off／unknown:理由）。止めるべきときは例外。"""
        now = now if now is not None else self._now().timestamp()
        obs = self.observations()
        if obs and now - obs[-1][0] <= policy.get("quota_max_age_seconds", 900) and obs[-1][1].get("overage_in_use"):
            raise Halt("直近の呼び出しで追加利用（従量課金）の兆候がありました。アカウントの設定を確認してください", code="overage")
        margin = policy.get("quota_resume_margin_seconds", 120)
        rules = [("five_hour", policy.get("quota_five_hour_stop_at"), "5 時間枠"), ("seven_day", policy.get("quota_week_ceiling"), "週間枠")]
        states, unknown = [], None
        for name, limit, label in rules:
            kind, a, reset = self.window_state(policy, name, now)
            if kind == "unknown":
                unknown = unknown or a
                sv = self.stale_value(policy, name, now) if limit is not None else None
                if sv and sv[0] + policy.get("quota_signal_margin", 0.02) >= limit:
                    raise QuotaPause(f"{label}の古い信号の値（{sv[0]:.3f}）が上限（{limit}）以上です。新しい値は分かりませんが、止めます（枠のリセットまで）", scope=name,
                                     until=sv[1] + margin)
                continue
            if limit is not None and a + policy.get("quota_signal_margin", 0.02) >= limit:
                raise QuotaPause(f"{label}の使用割合が上限（{limit}）に達しています（信号 {a:.3f} ＋ 余裕 {policy.get('quota_signal_margin', 0.02):g}）", scope=name,
                                 until=(reset + margin) if reset else None)
            states.append(name)
        share = policy.get("quota_own_week_share")
        if share is not None:
            own = self.own_week(policy, now)
            kind, _, reset = self.window_state(policy, "seven_day", now)
            if own and own["share"] >= share:
                raise QuotaPause(f"AI夜勤自身の今週の消費（推定 {own['share']:.3f}）が上限（{share}）に達しています", scope="own_week",
                                 until=(reset + margin) if reset else None)
        ss = policy.get("quota_own_session_share")     # G5：直近の一定時間（既定 12 時間）の、AI夜勤自身の消費（推定）の上限
        if ss is not None:
            own = self.own_week(policy, now, since=now - policy.get("quota_own_session_hours", 12) * 3600)
            if own and own["share"] >= ss:
                raise QuotaPause(f"直近 {policy.get('quota_own_session_hours', 12)} 時間のAI夜勤自身の消費（推定 {own['share']:.3f}）が上限（{ss}）に達しています",
                                 scope="own_session")
        if unattended and obs and "allowed_warning" in obs[-1][1].get("statuses", []):
            # 警告状態（この名前だけを判定に使う。ほかの状態名は意味が未確認なので使わない）：無人では、新しい呼び出し（初回・連続）をしない。
            # 古い信号でも、止める方向には使う（毎時の起動では、起動時の信号は常に古い）。警告の原因の枠は特定できないので、一方の枠がリセットされただけでは解消とみなさず、**すべての枠のリセット**の後に限る。
            # リセット後の信号は「不明」になるので、そのあとは初回の呼び出しの規則に従う。リセットされていない枠がなければ、警告の根拠がないので止めない
            resets = [w.get("resets_at") for w in (obs[-1][1].get("windows") or {}).values() if isinstance(w, dict) and (w.get("resets_at") or 0) > now]
            if resets:
                raise QuotaPause("利用枠が警告状態（allowed_warning）のため、無人では新しい呼び出しをしません", scope="warning", until=max(resets) + margin)
        if unknown:
            # 取れない・古い・単位が未確認の信号は「余裕あり」として扱わない。無人の運用では続けない
            if unattended:
                # J8(a)：信号が不明な状態での、実際の仕事の最初の 1 回だけを許す（呼び出す前に、使った記録を保存する）。確認のためだけの呼び出しはしない
                if first_call is not None and first_call.take():
                    return "unknown:" + unknown + "（初回の呼び出し）"
                raise Halt(f"利用枠の信号を確認できないため、無人では続けません（{unknown}）", code="quota_unknown")
            return "unknown:" + unknown
        if states and first_call is not None:
            first_call.reset()        # 信号が確認できる状態に戻った：次に不明になったときの初回の許可を、改めて 1 回だけ認める
        return "ok" if states else "off"

    def gate(self, policy, run_id, input_chars, profile=None, unattended=False, now=None, first_call=None):
        cap = policy.get("max_calls_total_by_profile", {}).get(profile)
        if cap is not None and self.count_profile(profile) >= cap:
            raise BudgetStop(f"{profile} の合計呼び出し回数の上限（{cap} 回）に達しました")
        if input_chars > policy["max_input_chars"]:
            raise BudgetStop(f"1回の入力が上限を超えます（{input_chars} > {policy['max_input_chars']} 文字）")
        if self.count_calls(run=run_id) >= policy["max_calls_per_run"]:
            raise BudgetStop("今回の実行の呼び出し回数の上限に達しました")
        day = policy["max_calls_per_day"]
        if unattended:      # 無人運用の 1 日の上限は有人とは別（従来どおり 30 回）。方針の明示の値が小さければそちらが優先
            day = min(day, policy.get("max_calls_per_day_unattended", 30))
        if self.count_calls(since=self._now() - timedelta(days=1)) >= day:
            raise BudgetStop("1日の呼び出し回数の上限に達しました")
        wk = policy.get("max_calls_per_week")
        if wk is not None and self.count_calls(since=self._now() - timedelta(days=7)) >= wk:
            raise QuotaPause(f"直近 7 日の呼び出し回数の上限（{wk} 回）に達しました", scope="internal_week")
        return self.quota_check(policy, unattended=unattended, now=now, first_call=first_call)

    def summary(self):
        recs = self.records()
        calls = [r for r in recs if r["type"] == "intent"]
        results = {r["call_id"]: r for r in recs if r["type"] == "result"}
        unfinished = [c for c in calls if c["call_id"] not in results]
        return {"calls": len(calls), "unfinished": len(unfinished),
                "by_profile": {p: sum(1 for c in calls if c["profile"] == p) for p in {c["profile"] for c in calls}}}
