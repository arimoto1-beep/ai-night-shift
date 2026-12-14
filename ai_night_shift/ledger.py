"""Ledger（最小）：全 AI 呼び出しを、開始前に「意図」、完了後に「結果」で追記する。予算ゲートの判定もここ。"""
import json
import os
import uuid
from datetime import timedelta
from pathlib import Path

from .fsutil import iso, read_events, utc_now


class BudgetStop(Exception):
    """上限に達した。品質・能力の不足ではない（paused:window / paused:quota）。"""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


DEFAULT_POLICY = {
    "profiles": ["fake"],                 # 許可リスト（人間だけが変える：policy.json）
    "max_calls_per_run": 6,
    "max_calls_per_day": 30,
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
}


def load_policy(pkg):
    p = Path(os.environ["ANS_POLICY"]) if os.environ.get("ANS_POLICY") else Path(pkg) / "config" / "policy.json"
    pol = dict(DEFAULT_POLICY)
    if p.exists():
        pol.update(json.loads(p.read_text(encoding="utf-8")))
    return pol


class Ledger:
    def __init__(self, data):
        self.path = Path(data) / "ledger" / "ledger.jsonl"

    def _append(self, rec):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)

    def intent(self, profile, purpose, input_chars, run_id):
        cid = uuid.uuid4().hex[:12]
        self._append({"ts": iso(utc_now()), "type": "intent", "call_id": cid, "run": run_id, "profile": profile,
                      "purpose": purpose, "input_chars": input_chars})
        return cid

    def result(self, cid, status, usage, model, stop_reason="unknown", note="", evidence=None):
        rec = {"ts": iso(utc_now()), "type": "result", "call_id": cid, "status": status,
               "usage": usage, "model": model or "unknown", "stop_reason": stop_reason, "note": note}
        if evidence:
            rec["evidence"] = evidence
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

    def gate(self, policy, run_id, input_chars, profile=None):
        cap = policy.get("max_calls_total_by_profile", {}).get(profile)
        if cap is not None and self.count_profile(profile) >= cap:
            raise BudgetStop(f"{profile} の合計呼び出し回数の上限（{cap} 回）に達しました")
        if input_chars > policy["max_input_chars"]:
            raise BudgetStop(f"1回の入力が上限を超えます（{input_chars} > {policy['max_input_chars']} 文字）")
        if self.count_calls(run=run_id) >= policy["max_calls_per_run"]:
            raise BudgetStop("今回の実行の呼び出し回数の上限に達しました")
        if self.count_calls(since=utc_now() - timedelta(days=1)) >= policy["max_calls_per_day"]:
            raise BudgetStop("1日の呼び出し回数の上限に達しました")

    def summary(self):
        recs = self.records()
        calls = [r for r in recs if r["type"] == "intent"]
        results = {r["call_id"]: r for r in recs if r["type"] == "result"}
        unfinished = [c for c in calls if c["call_id"] not in results]
        return {"calls": len(calls), "unfinished": len(unfinished),
                "by_profile": {p: sum(1 for c in calls if c["profile"] == p) for p in {c["profile"] for c in calls}}}
