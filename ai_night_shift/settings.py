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
DEFAULT_ADD = 10       # 暫定の初期値：同意時点の累計に足す回数。呼び出し回数は利用枠（サブスクリプション）の安全を意味しない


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


def limits_lines(policy, ledger, data, profile=None):
    """効いている上限と使用量（画面用）。枠（契約の利用枠）は、ここでは評価しない。"""
    from datetime import timedelta
    c = read(data)
    lines = []
    prof = profile or (c["profile"] if c else DEFAULT_PROFILE)
    used = ledger.count_profile(prof)
    cap = (policy.get("max_calls_total_by_profile") or {}).get(prof)
    lines.append(f"{prof} の累計呼び出し: {used} 回" + (f" ／ 上限 {cap} 回（残り {max(cap - used, 0)} 回）" if cap is not None else " ／ 累計の上限: なし（同意記録・方針ファイルでの設定なし）"))
    day = ledger.count_calls(since=ledger._now() - timedelta(days=1))
    lines.append(f"1回の実行の上限 {policy['max_calls_per_run']} 回 ／ 直近1日 {day} / {policy['max_calls_per_day']} 回 ／ 1つの仕事 {policy.get('max_calls_per_item', 3)} 回")
    wk = policy.get("max_calls_per_week")
    lines.append(f"1回の入力 {policy['max_input_chars']} 文字 ／ 1回の実行 {policy['max_run_seconds']} 秒 ／ 直近7日の回数の上限: " + (f"{wk} 回" if wk is not None else "未設定"))
    lines.append(f"実行方式: {policy.get('exec_mode', 'no_exec')}（no_exec は、AI が作ったコードを実行しません）")
    return lines


NOTE = "※呼び出し回数の上限は、契約の利用枠や追加料金を保証するものではありません。枠が不明・古い・単位未確認のときは、安全側（止める）で扱います"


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
    out.extend(limits_lines(policy, ledger, data, c["profile"] if c else None))
    out.append("無人運用: この同意とは独立です（別の有効化の記録が要ります。ans night --status）。同意しても無人では動きません")
    out.append(NOTE)
    return out
