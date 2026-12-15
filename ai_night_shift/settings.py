"""T008：実 AI を使い始める「同意の記録」と、効いている上限の表示。AI は呼ばない。

同意記録（<data>/consent.json）は、(1) 実 AI のプロファイル（既定 haiku）を許可リストに足し、(2) その累計呼び出し回数に
上限（同意時点の呼び出し数 + 追加回数）を付ける。それ以外は変えない。無人運用・仕事ごとの実行許可とは独立している。
同意の記録は上限を緩めない：方針ファイルにより厳しい上限があればそちらが優先される（小さいほう）。
"""
from pathlib import Path
import json

from .fsutil import StoreError, iso, utc_now, write_json_atomic

SCHEMA = 1
DEFAULT_PROFILE = "haiku"
DEFAULT_ADD = 100      # 暫定の初期値（新しい同意だけ。既存の同意の上限は変えない）：同意時点の累計に足す回数。呼び出し回数は利用枠（サブスクリプション）の安全を意味しない


def path(data):
    return Path(data) / "consent.json"


def read(data):
    """同意の記録。無ければ None。壊れていれば、何も変えずに止める（安全側）。"""
    p = path(data)
    if not p.exists():
        return None
    try:
        c = json.loads(p.read_text(encoding="utf-8-sig"))
        ok = (isinstance(c, dict) and c.get("schema") == SCHEMA and isinstance(c.get("profile"), str) and c["profile"]
              and isinstance(c.get("active"), bool) and isinstance(c.get("cap"), int) and not isinstance(c["cap"], bool)
              and c["cap"] >= 0 and isinstance(c.get("base_calls"), int) and c["base_calls"] >= 0)
    except ValueError:
        ok = False
    if not ok:
        raise StoreError("同意の記録（consent.json）を読めません。何も変更せずに止めます。内容を確認するか、削除して ans start をやり直してください")
    return c


def apply(policy, loaded_keys, data):
    """有効な同意を方針に反映する。方針ファイルが profiles を明示している場合は許可リストを広げない（制限を迂回しない）。
    累計上限は、方針の上限があれば小さいほうを使う。"""
    c = read(data)
    if not c or not c["active"]:
        return policy
    p = c["profile"]
    if "profiles" not in loaded_keys and p not in policy["profiles"]:
        policy["profiles"] = list(policy["profiles"]) + [p]
    caps = dict(policy.get("max_calls_total_by_profile") or {})
    cur = caps.get(p)
    caps[p] = c["cap"] if cur is None else min(cur, c["cap"])
    policy["max_calls_total_by_profile"] = caps
    return policy


def default_profile(data, policy):
    """--profile を省略したときに使う実 AI。同意が有効で、方針の許可リストにもあるときだけ。"""
    c = read(data)
    if c and c["active"] and c["profile"] in policy["profiles"]:
        return c["profile"]
    return None


def grant(data, base_calls, profile=DEFAULT_PROFILE, add=DEFAULT_ADD):
    """新しい同意を記録する。既にあれば上限は変えない（繰り返しの start で上限は増えない）。戻り値：(記録, 何をしたか)"""
    c = read(data)
    if c is None:
        c = {"schema": SCHEMA, "profile": profile, "active": True, "granted_utc": iso(utc_now()), "revoked_utc": None,
             "base_calls": base_calls, "added": add, "cap": base_calls + add, "history": []}
        write_json_atomic(path(data), c)
        return c, "created"
    if c["active"]:
        return c, "unchanged"
    c["active"], c["revoked_utc"] = True, None      # 撤回後の再開。上限は増やさない
    c["history"].append({"at": iso(utc_now()), "what": "resumed"})
    write_json_atomic(path(data), c)
    return c, "resumed"


def revoke(data):
    c = read(data)
    if c is None or not c["active"]:
        return c, False
    c["active"], c["revoked_utc"] = False, iso(utc_now())
    c["history"].append({"at": c["revoked_utc"], "what": "revoked"})
    write_json_atomic(path(data), c)
    return c, True


def add_cap(data, n):
    """利用者が明示的に承認した追加分だけ、上限を増やす。"""
    c = read(data)
    if c is None:
        raise StoreError("同意の記録がありません。先に ans start を実行してください")
    if n <= 0:
        raise StoreError("追加する回数は 1 以上にしてください")
    c["cap"] += n
    c["added"] += n
    c["history"].append({"at": iso(utc_now()), "what": f"cap+{n}"})
    write_json_atomic(path(data), c)
    return c


def call_usage(policy, ledger, profile=None, data=None):
    """AI夜勤自身の呼び出し回数の上限と使用量（取得。表示は limits_lines）。"""
    from datetime import timedelta
    c = read(data) if data is not None else None
    prof = profile or (c["profile"] if c else DEFAULT_PROFILE)
    return {"profile": prof, "used": ledger.count_profile(prof), "cap": (policy.get("max_calls_total_by_profile") or {}).get(prof),
            "day_used": ledger.count_calls(since=ledger._now() - timedelta(days=1)), "per_run": policy["max_calls_per_run"],
            "per_day": policy["max_calls_per_day"], "per_item": policy.get("max_calls_per_item", 3), "per_week": policy.get("max_calls_per_week"), "per_dialogue": policy.get("max_interpret_per_session", 50),
            "max_input_chars": policy["max_input_chars"], "max_run_seconds": policy["max_run_seconds"], "exec_mode": policy.get("exec_mode", "no_exec")}


def limits_lines(policy, ledger, data, profile=None):
    """AI夜勤自身の呼び出し回数の上限と使用量（画面用）。契約全体の利用枠は quota_lines。"""
    u = call_usage(policy, ledger, profile, data)
    lines = [f"{u['profile']} の累計呼び出し: {u['used']} 回" + (f" ／ 上限 {u['cap']} 回（残り {max(u['cap'] - u['used'], 0)} 回）" if u["cap"] is not None else " ／ 累計の上限: なし（同意記録・方針ファイルでの設定なし）")]
    lines.append(f"1回の実行の上限 {u['per_run']} 回 ／ 直近1日 {u['day_used']} / {u['per_day']} 回 ／ 1つの仕事 {u['per_item']} 回")
    lines.append(f"対話の意図解釈 1回の対話あたり {u['per_dialogue']} 回")
    lines.append(f"1回の入力 {u['max_input_chars']} 文字 ／ 1回の実行 {u['max_run_seconds']} 秒 ／ 直近7日の回数の上限: " + (f"{u['per_week']} 回" if u["per_week"] is not None else "未設定"))
    lines.append(f"実行方式: {u['exec_mode']}（no_exec は、AI が作ったコードを実行しません）")
    return lines


def quota_observation(ledger, policy, now=None):
    """契約全体の利用枠の「直近の観測」（取得のみ。台帳の記録を読むだけで、AI も通信も使わない。判定には使わない）。
    観測が無ければ observed=False。値は台帳に記録された生の値で、現在の正確な値ではない。"""
    obs = ledger.observations()
    now = now if now is not None else ledger._now().timestamp()
    unit = policy.get("quota_unit")
    base = {"unit": unit if unit in ("fraction", "percent") else None, "max_age": policy.get("quota_max_age_seconds", 900)}
    if not obs:
        return dict(base, observed=False)
    t, q = obs[-1]
    ws = q.get("windows") or {}

    def win(n):
        w = ws.get(n) or {}
        r = w.get("resets_at")
        return {"raw": w.get("utilization"), "resets_at": r, "reset_passed": r is not None and r <= now}
    return dict(base, observed=True, observed_at=t, age=now - t, stale=(now - t) > base["max_age"], statuses=list(q.get("statuses") or []),
                overage_in_use=q.get("overage_in_use"), windows={n: win(n) for n in ("five_hour", "seven_day")})


def _fmt_time(epoch):
    from datetime import datetime
    return datetime.fromtimestamp(epoch).astimezone().strftime("%Y-%m-%d %H:%M")


def _fmt_age(sec):
    sec = int(max(sec, 0))
    return f"{sec // 3600}時間{sec % 3600 // 60}分" if sec >= 3600 else f"{sec // 60}分{sec % 60}秒"


def quota_lines(o):
    """利用枠の観測の画面表示。単位が未確認なら生の値を示し、割合への換算は暫定と明示する。"""
    if not o["observed"]:
        return ["利用枠（契約全体）: 観測がありません（実 AI を呼ぶと、その応答から記録されます）"]
    unit = {"fraction": "0〜1 の割合（設定。暫定）", "percent": "0〜100 のパーセント（設定。暫定）"}.get(o["unit"], "未確認（quota_unit 未設定）")
    lines = [f"利用枠（アカウント全体の値）: 直近の観測 {_fmt_time(o['observed_at'])}（{_fmt_age(o['age'])}前）"
             + ("【古い観測です。現在の値ではありません】" if o["stale"] else "【現在の正確な値ではありません】"),
             f"  単位: {unit}"]
    for name, label in (("five_hour", "5 時間枠"), ("seven_day", "週間枠")):
        w = o["windows"][name]
        raw = w["raw"]
        if raw is None:
            val = "観測なし"
        elif o["unit"] is None:
            val = f"生の値 {raw}" + (f"（0〜1 の割合と仮定した暫定換算: 約 {raw * 100:.0f}%）" if isinstance(raw, (int, float)) and 0 <= raw <= 1 else "（単位が未確認のため換算しません）")
        else:
            val = f"生の値 {raw}（暫定換算: 約 {raw * (100 if o['unit'] == 'fraction' else 1):.0f}%）"
        rs = "" if w["resets_at"] is None else f" ／ リセット予定 {_fmt_time(w['resets_at'])}" + ("（過ぎています。この値は無効の可能性があります）" if w["reset_passed"] else "")
        lines.append(f"  {label}: {val}{rs}")
    ov = {True: "あり（超過利用の観測）", False: "なし（観測上）"}.get(o["overage_in_use"] if isinstance(o["overage_in_use"], bool) else None, "観測なし")
    lines.append(f"  状態名: {', '.join(o['statuses']) or '観測なし'} ／ 超過利用: {ov}")
    return lines


NOTE = ("※呼び出し回数の上限は、契約の利用枠や追加料金を保証するものではありません。利用枠の観測値は、方針で単位と上限を設定したときだけ実行の判定に使われます"
        "（既定では判定に使いません）。不明・古い値を「余裕あり」とは扱いません。無人運用では、枠が不明なときは止まります")


def status_lines(policy, loaded_keys, ledger, data):
    c = read(data)
    out = []
    if c is None:
        out.append("実 AI の利用の同意: なし（ans start で、上限を確認して同意できます）")
    elif c["active"]:
        out.append(f"実 AI の利用の同意: あり（{c['profile']}。同意時点の累計 {c['base_calls']} 回 ＋ 追加 {c['added']} 回 ＝ 上限 {c['cap']} 回）")
    else:
        out.append(f"実 AI の利用の同意: 撤回済み（{c['revoked_utc']}）。--profile を省略した実行はできません")
    out.append("許可されているプロファイル: " + ", ".join(policy["profiles"]) + ("（方針ファイルの設定）" if "profiles" in loaded_keys else "（既定＋同意）"))
    if c and c["active"] and "profiles" in loaded_keys and c["profile"] not in policy["profiles"]:
        out.append(f"  ※方針ファイルの許可リストに {c['profile']} が無いため、同意があっても使えません（方針ファイルが優先されます）")
    if c is not None and not c["active"] and "profiles" in loaded_keys and any(p != "fake" for p in policy["profiles"]):
        out.append("  ※同意の撤回後も、方針ファイルの許可リストにあるプロファイルは、--profile を明示すれば従来どおり使えます（同意とは別の手動の設定です）")
    out.append("【AI夜勤自身の呼び出し回数の上限（AI夜勤の安全網。契約の利用枠とは別）】")
    out.extend(limits_lines(policy, ledger, data, c["profile"] if c else None))
    out.append("【契約全体の利用枠（直近の観測の表示のみ。実行の判定には、ここの値を使っていません）】")
    out.extend(quota_lines(quota_observation(ledger, policy)))
    out.append("無人運用: この同意とは独立です（別の有効化の記録が要ります。ans night --status）。同意しても無人では動きません")
    out.append(NOTE)
    return out
