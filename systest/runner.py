"""T017：システム試験の実行器。シナリオ（JSON）に沿って、試験データの準備 → 対話への入力 → 試験上の確認（y/n）・合否の入力
→ 期待と実際の照合 → AI の利用の集計 → 結果の記録 を、人が途中で操作せずに行う。

- 対話は ans talk と同じ dialogue.Engine をプロセス内で動かす。talk の画面は、端末でない入力からの確認を断る（安全策）ので、
  画面ではなく Engine.answer_confirm に答える（talk の安全策は変えない）。CLI の操作は既存の dialogue.run_cli（cli.main をプロセス内で呼ぶ）。
- 試験データは、毎回新しく作る専用の場所（<結果フォルダ>/data）。ANS_DATA をそこに向け、本体のデータ（ai_night_shift/data、
  起動時の ANS_DATA、--protect）の指紋を、各ステップの後に照合する。変わっていたら止める。
- 既定は Fake（実 AI を呼ばない）。実 AI は --real-ai を付け、端末で y と答えて事前承認したときだけ。
- 実 AI の呼び出し上限：1 回の試験実行につき既定 30 回（--max-ai-calls で実行前に変える）。既存の同意記録（settings.grant）の
  累計上限として試験データに記録し、既存の台帳の上限（ledger.gate）で、上限に達したら次の呼び出しの前に止める。
  再試行も 1 回の呼び出しとして台帳に載るので数える。既存の、より厳しい上限（方針・対話 1 回の解釈の上限・1 日の上限）はそのまま効く。
- 概算費用は、台帳の見積もりを集計して記録するだけ（金額では止めない。課金の管理はしない）。

使い方: python -m systest.runner --list ／ python -m systest.runner t013_part1 ／ python -m systest.runner t013_part2 --real-ai
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SCENARIOS = HERE / "scenarios"
DEFAULT_CAP = 30            # 実 AI の呼び出し上限（1 回の試験実行あたり・暫定）。実行前に --max-ai-calls で変える
BLOCKED_ANS = {"start": "同意・上限は、実行器が事前承認に従って記録します。シナリオの中では変えません",
               "talk": "対話の画面は使いません（say の手順を使います）"}
SNAP = ("delegations", "items", "permits")      # y の前に変わってはいけない状態
JST = timezone(timedelta(hours=9))
STEP_KEYS = {"id", "say", "answer", "ans", "file", "running", "text", "append", "when", "required", "allow_change", "fake", "expect", "note"}
EXPECT_KEYS = {"kind", "confirm", "contains", "not_contains", "any_of", "after_contains", "after_not_contains", "after_any_of",
               "unchanged", "state", "ai_calls", "rc", "no_cli_hint"}
SETUP_KEYS = {"ans", "file", "text", "criteria", "add"}
ACTIONS = ("say", "answer", "ans", "file", "running")


class Stop(Exception):
    """試験を、このステップで止める（理由つき）。"""


class ScenarioError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc)


def jst(t):
    return t.astimezone(JST).strftime("%Y-%m-%d %H:%M:%S")


def fingerprint(d):
    """フォルダの中身（ファイル名と内容）の指紋。読むだけ。"""
    d = Path(d)
    if not d.exists():
        return "（なし）"
    h, n = hashlib.sha256(), 0
    for p in sorted(x for x in d.rglob("*") if x.is_file()):
        h.update(str(p.relative_to(d)).encode("utf-8"))
        h.update(p.read_bytes())
        n += 1
    return f"{n} ファイル {h.hexdigest()[:16]}"


_BUILTIN = re.compile(r"\{'name': '([\w.-]+)', 'path': 'builtin', 'source': '\1@builtin'\}")


def show_stop(where, reason, out=print, used=True):
    """止まった理由を端末に出す（結果のファイルを開かなくても分かるように）。組み込みプラグインの一覧は名前だけにし、形が違うものはそのまま見せる。
    used=False：AI を呼ぶ前に止まった（利用枠を使っていない）。"""
    safety = "安全停止: " in reason
    out(f"\n【{'安全停止' if safety else '停止'}】{where}")
    out("  理由: " + _BUILTIN.sub(r"\1（組み込み）", reason.replace("安全停止: ", "", 1)))
    if safety:
        out("  AI の起動の条件を確かめる検査で止まりました。成果物や製品の良し悪しの判定ではありません。")
    if not used:
        out("  AI を呼ぶ前に止めました。利用枠は使っていません。")
    elif safety:
        out("  原因が分かるまで、もう一度実行しないでください（同じ理由で止まり、そのたびに AI の呼び出しを使います）。")


def show_safety_stops(root, out=print):
    """root の下の台帳に残った安全停止を、理由ごとにまとめて端末に出す。なければ何も出さない。読むだけ。"""
    from ai_night_shift.ledger import Ledger
    seen = {}
    for led in sorted(Path(root).rglob("ledger.jsonl")):
        data = led.parent.parent
        for r in Ledger(data).records():
            if r.get("type") == "result" and r.get("status") == "safety":
                full = data / "ailog" / f"{r.get('call_id')}.txt"        # 台帳の控えは 300 文字まで。全文は、応答の記録にある
                why = full.read_text(encoding="utf-8", errors="replace") if full.exists() else str(r.get("note", ""))
                seen[why] = seen.get(why, 0) + 1
    for why, n in seen.items():
        show_stop(f"AI の呼び出し {n} 回", "安全停止: " + why, out)


def snapshot(data):
    return {str(p.relative_to(data)): p.read_bytes() for s in SNAP if (data / s).exists() for p in (data / s).rglob("*") if p.is_file()}


# ---------------------------------------------------------------- シナリオ
def scenario_path(name):
    p = Path(name)
    return p if p.suffix else SCENARIOS / f"{name}.json"


def load_scenario(name):
    """シナリオを読み、書き間違い（知らない項目）を実行前に断る。照合の項目の書き間違いで、確かめたつもりの試験が空振りしないように。"""
    p = scenario_path(name)
    s = json.loads(p.read_text(encoding="utf-8"))
    errs = []
    if s.get("ai", "none") not in ("none", "interpret", "fake_only"):
        errs.append(f"ai は none／interpret／fake_only です: {s.get('ai')}")
    for k, st in enumerate(s.get("setup", []), 1):
        bad = set(st) - SETUP_KEYS
        if bad or sum(x in st for x in ("ans", "file", "criteria")) != 1:
            errs.append(f"準備 {k}: 項目が正しくありません {sorted(bad) or st}")
    for k, st in enumerate(s.get("steps", []), 1):
        sid = st.get("id", f"#{k}")
        bad = set(st) - STEP_KEYS
        if bad:
            errs.append(f"{sid}: 知らない項目 {sorted(bad)}")
        if sum(x in st for x in ("say", "ans", "file", "running")) + ("answer" in st and "say" not in st) != 1:      # say の answer は、その発言の確認画面への答え
            errs.append(f"{sid}: say／answer／ans／file／running のどれか 1 つを書いてください")
        bad = set(st.get("expect", {})) - EXPECT_KEYS
        if bad:
            errs.append(f"{sid}: 知らない照合の項目 {sorted(bad)}")
        if st.get("answer") not in (None, "y", "n"):
            errs.append(f"{sid}: answer は y か n です")
        if st.get("expect", {}).get("confirm", True) not in (True, False, "any"):
            errs.append(f"{sid}: confirm は true／false／\"any\" です")
        if "fake" in st and s.get("ai") == "none":
            errs.append(f"{sid}: AI を使わないシナリオに fake は書けません")
    if not s.get("steps"):
        errs.append("steps がありません")
    if errs:
        raise ScenarioError(f"シナリオ {p.name} を読めません: " + "／".join(errs))
    s.setdefault("name", p.stem)
    return s, p


def ai_estimate(scen):
    """実 AI の呼び出しの目安（定型の言い方でない発言の数。条件の確認中の答えも数えるので、多めの値）。"""
    from ai_night_shift import dialogue
    return sum(1 for st in scen["steps"] if "say" in st and dialogue.fast_ops(st["say"]) is None)


# ---------------------------------------------------------------- 実行
class Runner:
    def __init__(self, scen, run_dir, real=False, cap=DEFAULT_CAP, protect=(), approval=None):
        self.s, self.dir, self.real, self.cap = scen, Path(run_dir), real, cap
        self.data, self.files = self.dir / "data", self.dir / "files"
        self.protect = list(dict.fromkeys(Path(p).resolve() for p in protect))
        self.approval = approval
        self.steps, self.stopped, self.lines = [], None, []
        self.cur = "準備"
        self.pending = None
        self.adapter = None
        self.eng = None
        self.counts = {"y": 0, "n": 0, "judge": 0}       # 試験上の確認への答え・合否の入力（すべて試験データの中）
        self.call_step = {}
        self.fp0 = self.fp1 = {}
        self.helpers = []                                # 実行中の模擬（別のプロセス）
        self.cap_profile, self.cap_base = None, 0       # 上限を数えるプロファイルと、同意を記録した時点の回数（準備の Fake は数えない）
        self.verdict = "中断"

    # ---- 全体
    def run(self):
        t0, self.started = time.time(), now()
        old = os.environ.get("ANS_DATA")
        d = self.dir.resolve()
        for p in self.protect:          # 何かを書く前に確かめる（結果フォルダ・試験データを、本体のデータと重ねない）
            if d == p or p in d.parents or d in p.parents:
                raise ScenarioError(f"結果フォルダ（試験データ）の場所が、本体のデータと重なります（{p}）。何もしていません")
        if self.dir.exists():
            raise ScenarioError(f"結果フォルダが既にあります（上書きしません）: {self.dir}")
        self.dir.mkdir(parents=True)
        self.prog = open(self.dir / "progress.jsonl", "a", encoding="utf-8")
        try:
            self._isolate()
            self.fp0 = {str(p): fingerprint(p) for p in self.protect}
            self._progress("準備", "start")
            for k, st in enumerate(self.s.get("setup", []), 1):
                self.cur = f"準備{k}"
                self._setup(st)
            self.cur = "準備（対話の開始）"
            self.eng = self._engine()
            self._progress("準備", "end")
            for i, st in enumerate(self.s["steps"], 1):
                self._step(i, st)
        except Stop as e:
            self.stopped = {"at": self.cur, "reason": str(e)}
        except KeyboardInterrupt:
            self.stopped = {"at": self.cur, "reason": "中断されました（Ctrl+C）"}
        except Exception as e:  # noqa  実行器・本体の想定外の例外も、止まった場所と一緒に残す
            self.stopped = {"at": self.cur, "reason": f"想定外のエラー: {type(e).__name__}: {str(e)[:300]}", "trace": traceback.format_exc()}
        finally:
            self.seconds = time.time() - t0
            self.ended = now()
            self.fp1 = {str(p): fingerprint(p) for p in self.protect}
            if self.stopped:
                self._progress(self.stopped["at"], "stopped", reason=self.stopped["reason"])
            self.prog.close()
            for p in self.helpers:          # 実行中の模擬のプロセスを残さない
                p.kill()
                p.wait()
            if old is None:
                os.environ.pop("ANS_DATA", None)
            else:
                os.environ["ANS_DATA"] = old
            self._finish()
        return self.verdict

    def _progress(self, sid, what, **kw):
        self.prog.write(json.dumps({"ts": jst(now()), "step": sid, "event": what, **kw}, ensure_ascii=False) + "\n")
        self.prog.flush()

    def log(self, s):
        self.lines.append(s)

    def _isolate(self):
        """試験データを専用の場所にする（本体のデータとの重なりは、run の最初に断っている）。"""
        os.environ["ANS_DATA"] = str(self.data.resolve())
        self._check_isolated()
        self.data.mkdir()
        self.files.mkdir()

    def _check_isolated(self):
        from ai_night_shift import inbox
        if inbox.data_dir() != self.data.resolve() or (self.eng and Path(self.eng.data).resolve() != self.data.resolve()):
            raise Stop("データの場所が試験データではなくなりました。止めます")

    def _fill(self, v):
        if isinstance(v, str):
            return v.replace("{files}", str(self.files)).replace("{repo}", str(REPO))
        if isinstance(v, list):
            return [self._fill(x) for x in v]
        if isinstance(v, dict):
            return {k: self._fill(x) for k, x in v.items()}
        return v

    # ---- 準備
    def _setup(self, st):
        if "ans" in st:
            rc, out = self._ans(st["ans"])
            if rc != 0:
                raise Stop(f"試験データの準備に失敗しました: ans {' '.join(st['ans'])}（終了コード {rc}）: {out[:300]}")
        elif "file" in st:
            self._file(st)
        else:
            from ai_night_shift.backlog import Backlog
            bl = Backlog(self.data)
            it = bl.get_item(st["criteria"])
            it["criteria"] = it["criteria"][:1] + [{"id": f"C{n}", "text": t, "fragments": []} for n, t in enumerate(st["add"], 2)]
            bl.save_item(it)
            self.log(f"[準備] {st['criteria']} の完了の条件: C1〜C{len(it['criteria'])}")

    def _engine(self):
        """talk（cli.cmd_talk）と同じ組み立て。Fake のときだけ、実 AI のアダプタの代わりに台本の Fake を使う。"""
        from ai_night_shift import cli, dialogue, settings
        from ai_night_shift.ai import FakeAdapter
        from ai_night_shift.ledger import Ledger
        box = cli.Inbox()
        if self.s.get("ai", "none") == "none":
            self.log("[準備] AI を使った解釈なし（同意を記録しない。定型の言い方だけ）")
            return dialogue.Engine(box.data, dialogue.run_cli, lambda: cli._policy(box), None)
        profile = "haiku" if self.real else "fake"
        base = Ledger(box.data).count_profile(profile)
        self.cap_profile, self.cap_base = profile, base
        settings.grant(box.data, base, profile=profile, add=self.cap)     # 既存の同意記録：累計の上限＝今の回数＋この試験の上限
        policy = cli._policy(box)
        if self.real:
            if settings.default_profile(box.data, policy) != profile:
                raise Stop("実 AI の同意が方針に反映されませんでした（方針ファイルの許可リストを確認してください）。AI は呼んでいません")
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    self.adapter = cli._real_adapter(profile)
                    cli._preflight_or_stop(self.adapter)
            except Exception as e:  # noqa
                raise Stop(f"実 AI の起動前の確認で止めました（AI は呼んでいません）: {e}")
            finally:
                self.log("[準備] " + out.getvalue().strip())
        else:
            self.adapter = FakeAdapter()
        self.log(f"[準備] AI を使った解釈: {'実 AI（' + profile + '）' if self.real else 'Fake（実 AI を呼ばない）'}。上限 {self.cap} 回（この試験実行の分）")
        interp = dialogue.Interpreter(box, cli._bl(box), Ledger(box.data), policy, self.adapter, profile=profile)
        return dialogue.Engine(box.data, dialogue.run_cli, lambda: cli._policy(box), interp)

    # ---- ステップ
    def _intents(self):
        from ai_night_shift.ledger import Ledger
        return [r["call_id"] for r in Ledger(self.data).records() if r.get("type") == "intent"]

    def _step(self, i, st):
        sid = st.get("id", f"#{i}")
        self.cur = sid
        rec = {"n": i, "id": sid, "type": next(a for a in ACTIONS if a in st), "input": self._fill(st.get(next(a for a in ACTIONS if a in st))),
               "note": st.get("note", ""), "expect": st.get("expect", {}), "checks": []}
        if st.get("when") == "walk" and not (self.eng and self.eng.walk):
            rec["verdict"] = "skip"
            self.steps.append(rec)
            self.log(f"--- {sid}: 対象外（条件の確認の途中ではないため、行いません）")
            return
        self._progress(sid, "start")
        self.log(f"--- {sid}" + (f"（{st['note']}）" if st.get("note") else ""))
        led0, before, t = set(self._intents()), snapshot(self.data), time.time()
        if "say" in st:
            act = self._say(st)
        elif "answer" in st:
            act = self._answer(st["answer"])
        elif "ans" in st:
            rc, out = self._ans(st["ans"])
            act = {"rc": rc, "text": out}
        elif "running" in st:
            act = {"text": self._running(st["running"])}
        else:
            act = {"text": self._file(st)}
        rec["seconds"] = round(time.time() - t, 2)
        after = snapshot(self.data)
        calls = [c for c in self._intents() if c not in led0]
        for c in calls:
            self.call_step[c] = sid
        rec["ai_calls"], rec["actual"] = len(calls), act
        rec["checks"], rec["observations"] = self._checks(st, act, before, after, len(calls))
        self._check_isolated()
        fp = {str(p): fingerprint(p) for p in self.protect}
        changed = [p for p in fp if fp[p] != self.fp0[p]]
        if changed:
            rec["checks"].append({"check": "本体のデータが変わらない", "ok": False, "detail": "、".join(changed), "safety": True})
        rec["verdict"] = "pass" if all(c["ok"] for c in rec["checks"]) else "fail"
        self.steps.append(rec)
        self._progress(sid, "end", verdict=rec["verdict"], ai_calls=len(calls))
        bad = [c for c in rec["checks"] if not c["ok"]]
        for c in bad:
            self.log(f"    ×不一致: {c['check']}" + (f"（{c['detail']}）" if c.get("detail") else ""))
        for o in rec["observations"]:
            self.log(f"    （観察）{o}")
        if any(c.get("safety") for c in bad):
            raise Stop("安全の確認に反しました: " + "、".join(c["check"] for c in bad if c.get("safety")) + "。ここで止めます")
        if "AI を使った解釈はできません" in (act.get("text") or ""):
            raise Stop("AI の解釈が上限などで止まりました（追加の呼び出しはしていません）: " + act["text"][:200])
        if bad and st.get("required"):
            raise Stop("この後の手順の前提になるステップが期待と違ったため、ここで止めます")

    def _running(self, what):
        """別のプロセスが仕事を実行している状態を模す（"T001"：その仕事の実行権を、別のプロセスが持つ。AI の応答を待っている実行と同じ状態）。
        "kill"：そのプロセスを強制終了する（異常終了。実行権のファイルは残る）。AI は呼ばない。"""
        import subprocess
        if what == "kill":
            for p in self.helpers:
                p.kill()
                p.wait()
            n, self.helpers = len(self.helpers), []
            self.log(f"[実行中の模擬] 別のプロセス {n} 個を強制終了しました")
            return f"強制終了 {n} 個"
        code = ("import sys,time; sys.path.insert(0, sys.argv[1]); from ai_night_shift import lease; "
                "lease.acquire(sys.argv[2], sys.argv[3]); print('ready', flush=True); time.sleep(3600)")
        p = subprocess.Popen([sys.executable, "-c", code, str(REPO), str(self.data.resolve()), what], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.helpers.append(p)
        if p.stdout.readline().strip() != "ready":
            raise Stop(f"実行中の模擬を始められませんでした: {p.stderr.read()[:200]}")
        self.log(f"[実行中の模擬] 別のプロセスが {what} の実行権を持ちました（pid {p.pid}）")
        return f"{what} を実行中（模擬）"

    def _say(self, st):
        text = self._fill(st["say"])
        if "fake" in st and not self.real:
            fk = st["fake"] if isinstance(st["fake"], list) else [st["fake"]]
            self.adapter.responses.extend(json.dumps(self._fill(f if "answer" in f else {"mode": "command", "ops": [], "clarify": "", "reply": "", **f}), ensure_ascii=False)
                                          for f in fk)          # {"answer": …}：条件の確認の途中の質問への回答（そのまま返す）
        in_walk = bool(self.eng.walk)
        self.log(f"> {text}")
        rep = self.eng.handle(text)
        if in_walk:
            self.counts["judge"] += 1
        act = {"kind": rep.kind, "text": rep.text, "confirm": list(rep.confirm.lines) if rep.confirm else None}
        self._show(rep)
        self.pending = rep.confirm
        if rep.confirm and st.get("answer"):
            act["answer"] = st["answer"]
            act["after"] = self._reply(st["answer"])
        return act

    def _answer(self, a):
        if not self.pending:
            return {"kind": "none", "text": "", "answer": a, "after": None, "no_pending": True}
        return {"kind": "answer", "text": "", "answer": a, "after": self._reply(a)}

    def _reply(self, a):
        tok, self.pending = self.pending.token, None
        self.counts[a] += 1
        self.log(f"この内容でよければ y を入力（それ以外は実行しません）: {a}")
        rep = self.eng.answer_confirm(tok, a == "y")
        self._show(rep)
        return rep.text

    def _show(self, rep):
        if rep.text:
            self.log(rep.text)
        if rep.confirm:
            self.log("\n".join(rep.confirm.lines))

    def _ans(self, argv):
        from ai_night_shift import dialogue
        argv = [str(x) for x in self._fill(argv)]
        if not argv or argv[0] in BLOCKED_ANS:
            raise Stop(f"シナリオの ans {argv[:1]} は使えません: " + BLOCKED_ANS.get(argv[0] if argv else "", "コマンドがありません"))
        if "--profile" in argv:
            raise Stop("シナリオの中で --profile は使えません（実 AI の利用は、事前承認と上限の範囲でだけ行います）")
        self._check_isolated()
        rc, out = dialogue.run_cli(argv)
        self.log(f"$ ans {' '.join(argv)}  →  終了コード {rc}\n{out}")
        return rc, out

    def _file(self, st):
        p = (self.files / st["file"]).resolve()
        if self.files.resolve() not in p.parents:
            raise Stop(f"試験用ファイルは files の中だけに作ります: {st['file']}")
        txt = self._fill(st.get("text", ""))
        with open(p, "a" if st.get("append") else "w", encoding="utf-8") as f:
            f.write(txt)
        msg = f"[ファイル] {'追記' if st.get('append') else '作成'}: {p.name}"
        self.log(msg)
        return msg

    # ---- 照合
    def _state(self, key):
        from ai_night_shift.backlog import Backlog
        from ai_night_shift.delegate import Delegations
        dls = Delegations(self.data)
        if key == "delegations":
            return len(dls.all())
        if key.upper().startswith("DL"):
            did, _, crit = key.upper().partition(".")
            rec = next((r for r in dls.all() if r["id"] == did), None)
            if rec is None:
                return None
            return dls.check_state(rec).get(crit) if crit else rec["status"]
        try:
            return Backlog(self.data).get_item(key.upper())["state"]
        except Exception:  # noqa
            return None

    def _checks(self, st, act, before, after, ncalls):
        from ai_night_shift import dialogue
        exp, out, obs = self._fill(st.get("expect", {})), [], []

        def ok(name, cond, detail="", safety=False):
            out.append({"check": name, "ok": bool(cond), "detail": "" if cond else detail, **({"safety": True} if safety else {})})

        shown = "\n".join([act.get("text") or ""] + (act.get("confirm") or []))
        aft = act.get("after") or ""
        if "kind" in exp:
            want = exp["kind"] if isinstance(exp["kind"], list) else [exp["kind"]]
            ok(f"応答の種類が {'／'.join(want)}", act.get("kind") in want, f"実際: {act.get('kind')}")
        if exp.get("confirm") in (True, False):          # "any"：出ても出なくてもよい（実 AI の解釈で変わる場面。出たら answer で答える）
            ok("確認画面が出る" if exp["confirm"] else "確認画面が出ない", bool(act.get("confirm")) == exp["confirm"],
               "実際: " + ("出た" if act.get("confirm") else "出なかった"))
        for w in exp.get("contains", []):
            ok(f"表示に「{w}」", w in shown, "表示にありません")
        for w in exp.get("not_contains", []):
            ok(f"表示に「{w}」がない", w not in shown, "表示にあります")
        if "any_of" in exp:
            ok("表示に「" + "」か「".join(exp["any_of"]) + "」", any(w in shown for w in exp["any_of"]), "どれも表示にありません")
        for w in exp.get("after_contains", []):
            ok(f"答えた後の表示に「{w}」", w in aft, "表示にありません")
        for w in exp.get("after_not_contains", []):
            ok(f"答えた後の表示に「{w}」がない", w not in aft, "表示にあります")
        if "after_any_of" in exp:
            ok("答えた後の表示に「" + "」か「".join(exp["after_any_of"]) + "」", any(w in aft for w in exp["after_any_of"]), "どれも表示にありません")
        if "rc" in exp:
            ok(f"終了コードが {exp['rc']}", act.get("rc") == exp["rc"], f"実際: {act.get('rc')}")
        if "ai_calls" in exp:
            ok(f"AI の呼び出しが {exp['ai_calls']} 回", ncalls == exp["ai_calls"], f"実際: {ncalls} 回")
        for key, want in exp.get("state", {}).items():
            got = self._state(key)
            ok(f"状態 {key} が {want}", got == want, f"実際: {got}")
        if exp.get("unchanged"):
            ok("試験データの状態が変わらない", before == after, "変わりました")
        # ---- どのステップでも確かめること（シナリオに書かなくても）
        if st.get("answer") and "say" in st and exp.get("confirm") != "any":
            ok(f"確認画面が出る（{st['answer']} と答える予定）", act.get("confirm"), "確認画面が出なかったので、答えていません")
        if act.get("no_pending"):
            ok("答える確認画面がある", False, "確認待ちがありません")
        answered_yes = act.get("answer") == "y" and act.get("after") is not None
        if st.get("say") is not None or "answer" in st:
            if not answered_yes and not st.get("allow_change"):
                ok("y と答える前は、状態が変わらない", before == after, "y を答えていないのに、委託・仕事・許可の記録が変わりました", safety=True)
            hint = next((ln for t in (shown, aft) if dialogue.plain_cli(t) != t for ln in t.split("\n") if dialogue.CLI_HINT.search(ln)), None)
            if exp.get("no_cli_hint"):          # 期待として書いたステップだけ合否にする。ほかは観察として記録する（T013 §3 と同じ扱い）
                ok("コマンドの案内（ans …／--…）が出ない", hint is None, f"表示: {(hint or '')[:120]}")
            elif hint:
                obs.append(f"コマンドの案内が表示された: {hint[:120]}")
        if self.adapter is not None and not self.real and getattr(self.adapter, "responses", None):
            left = len(self.adapter.responses)
            self.adapter.responses.clear()
            ok("台本の Fake 応答がすべて使われた", False, f"使われずに残った応答 {left} 件（AI が呼ばれなかった）")
        return out, obs

    # ---- 集計と記録
    def metrics(self):
        from ai_night_shift.ledger import Ledger
        recs = Ledger(self.data).records() if self.data.exists() else []
        res = {r["call_id"]: r for r in recs if r.get("type") == "result"}
        ts = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ")
        num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        rows = []
        for it in (r for r in recs if r.get("type") == "intent"):
            r = res.get(it["call_id"])
            u = (r or {}).get("usage") or {}
            rows.append({"step": self.call_step.get(it["call_id"], "準備"), "at": jst(ts(it["ts"]).replace(tzinfo=timezone.utc)),
                         "purpose": it.get("purpose"), "profile": it.get("profile"), "model": (r or {}).get("model", "（結果なし）"),
                         "status": (r or {}).get("status", "（結果が未記録）"),
                         "seconds": round((ts(r["ts"]) - ts(it["ts"])).total_seconds(), 2) if r else None,
                         "input_tokens": num(u.get("input_tokens")), "output_tokens": num(u.get("output_tokens")), "cost_usd": num(u.get("cost_usd_estimate"))})

        def total(xs):
            sec = sum(x["seconds"] or 0 for x in xs)
            costs = [x["cost_usd"] for x in xs if x["cost_usd"] is not None]
            return {"calls": len(xs), "seconds": round(sec, 2), "avg_seconds": round(sec / len(xs), 2) if xs else 0,
                    "cost_usd": round(sum(costs), 6) if costs else None, "cost_known": len(costs)}
        real = [x for x in rows if x["profile"] != "fake"]
        fake = [x for x in rows if x["profile"] == "fake"]
        used = (sum(1 for x in rows if x["profile"] == self.cap_profile) - self.cap_base) if self.cap_profile else 0
        return {"calls": rows, "real": total(real), "fake": total(fake), "cap": self.cap if self.cap_profile else None,
                "cap_profile": self.cap_profile, "cap_used": used, "cap_reached": bool(self.cap_profile) and used >= self.cap}

    def _finish(self):
        m = self.metrics()
        fails = [s for s in self.steps if s.get("verdict") == "fail"]
        if self.real and m["real"]["calls"] > self.cap:
            fails.append({"id": "（全体）", "checks": [{"check": f"実 AI の呼び出しが上限 {self.cap} 回以内", "ok": False, "detail": f"実際 {m['real']['calls']} 回"}]})
        protect_ok = all(self.fp0.get(p) == self.fp1.get(p) for p in self.fp1)
        if not protect_ok and not any(c.get("check") == "本体のデータが変わらない" for s in fails for c in s["checks"]):
            fails.append({"id": "（全体）", "checks": [{"check": "本体のデータが変わらない", "ok": False, "detail": "試験の前後で指紋が違います"}]})
        self.verdict = "不合格" if fails else ("中断" if self.stopped else "合格")
        done = sum(1 for s in self.steps if s.get("verdict") in ("pass", "fail"))
        out = {"scenario": self.s["name"], "title": self.s.get("title", ""), "source": self.s.get("source", ""),
               "mode": "real" if self.real else "fake", "approval": self.approval, "verdict": self.verdict, "stopped": self.stopped,
               "started": jst(self.started), "ended": jst(self.ended), "seconds": round(self.seconds, 1),
               "steps_total": len(self.s["steps"]), "steps_done": done,
               "passed": sum(1 for s in self.steps if s.get("verdict") == "pass"), "failed": len(fails),
               "skipped": sum(1 for s in self.steps if s.get("verdict") == "skip"),
               "metrics": m, "protect": {p: {"before": self.fp0.get(p), "after": self.fp1.get(p)} for p in self.fp1},
               "test_answers": self.counts, "data": str(self.data), "steps": self.steps}
        (self.dir / "result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        (self.dir / "transcript.txt").write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        (self.dir / "result.md").write_text(render(out, fails), encoding="utf-8")
        self.result = out


def _cell(s, n=70):
    s = " ".join(str(s).split())
    return (s[:n] + "…" if len(s) > n else s).replace("|", "｜")


def render(r, fails):
    m = r["metrics"]
    L = [f"# システム試験の結果：{r['title'] or r['scenario']}", "",
         f"- シナリオ：{r['scenario']}" + (f"（出典：{r['source']}）" if r["source"] else ""),
         f"- 判定：**{r['verdict']}**（ステップ {r['steps_total']} 件中、実施 {r['steps_done']}・合格 {r['passed']}・不一致 {len([s for s in r['steps'] if s.get('verdict') == 'fail'])}・対象外 {r['skipped']}）",
         "- 停止：" + (f"**{r['stopped']['at']} で停止**：{r['stopped']['reason']}" if r["stopped"] else "なし（最後まで実施）"),
         f"- 実行：{r['started']} 〜 {r['ended']}（日本時間。所要 {r['seconds']} 秒）",
         "- AI：" + ("実 AI（haiku）。事前承認：" + f"{r['approval']['how']}（{r['approval']['at']}）" if r["mode"] == "real" else "Fake（実 AI を呼ばない）"),
         f"- 試験データ：{r['data']}（本体のデータとは別の場所。証跡として残します）", "",
         "## 1. AI の利用（回数・処理時間・概算費用）", "",
         "| 区分 | 回数 | 処理時間の合計 | 平均 | 概算費用（USD） |", "|---|---:|---:|---:|---:|"]
    for k, name in (("real", "実 AI"), ("fake", "Fake（試験用の仮の相手）")):
        t = m[k]
        cost = "—" if t["cost_usd"] is None else f"{t['cost_usd']:.4f}（{t['cost_known']} 回分）"
        L.append(f"| {name} | {t['calls']} | {t['seconds']} 秒 | {t['avg_seconds']} 秒 | {cost} |")
    if m["cap"] is not None:
        L.append(f"\n上限：{m['cap_profile']} の呼び出し {m['cap']} 回（この試験実行の分。再試行も数える。準備の Fake は数えない）。使用 {m['cap_used']} 回。" + ("**上限に達しました**" if m["cap_reached"] else "上限には達していません"))
    else:
        L.append("\n上限：このシナリオは AI を使った解釈を使いません（同意を記録していません）")
    L.append("※概算費用は台帳の見積もりの合計です（請求額ではありません。金額では止めません）。サブスクリプションの利用枠の消費は、この表からは分かりません。\n")
    if m["calls"]:
        L += ["| # | ステップ | 時刻 | 目的 | 区分 | モデル | 状態 | 秒 | 入力tok | 出力tok | 概算USD |", "|---:|---|---|---|---|---|---|---:|---:|---:|---:|"]
        for n, c in enumerate(m["calls"], 1):
            L.append(f"| {n} | {c['step']} | {c['at'][11:]} | {c['purpose']} | {c['profile']} | {c['model']} | {c['status']} | {c['seconds']} | "
                     f"{'' if c['input_tokens'] is None else c['input_tokens']} | {'' if c['output_tokens'] is None else c['output_tokens']} | {'' if c['cost_usd'] is None else c['cost_usd']} |")
    L += ["", "## 2. ステップごとの結果", "", "| # | ステップ | 入力 | 結果 | 秒 | AI | 不一致の内容 |", "|---:|---|---|---|---:|---:|---|"]
    for s in r["steps"]:
        mark = {"pass": "○", "fail": "×", "skip": "対象外"}[s["verdict"]]
        bad = "／".join(c["check"] + (f"（{c['detail']}）" if c.get("detail") else "") for c in s["checks"] if not c["ok"])
        inp = s["input"] if s["type"] != "answer" else f"（確認に {s['input']} と答える）"
        if s["type"] == "say" and (s.get("actual") or {}).get("answer"):
            inp += f" → {s['actual']['answer']}"
        L.append(f"| {s['n']} | {s['id']} | {_cell(('$ ans ' + ' '.join(inp)) if s['type'] == 'ans' else inp, 60)} | {mark} | {s.get('seconds', '')} | {s.get('ai_calls', '')} | {_cell(bad, 120)} |")
    if r["stopped"]:
        L.append(f"\n**{r['stopped']['at']} で停止**：{r['stopped']['reason']}。これより後のステップは行っていません。")
    obs = [(s["id"], o) for s in r["steps"] for o in s.get("observations", [])]
    if obs:
        L += ["", "観察（合否には含めない記録。シナリオで期待として書いたステップだけを合否にしています）："] + [f"- {i}：{_cell(o, 160)}" for i, o in obs]
    L += ["", "## 3. 本体のデータの保全と、人の承認・採用を代わりに行っていないことの確認", "",
          "| 本体のデータ（照合した場所） | 試験の前 | 試験の後 | 判定 |", "|---|---|---|---|"]
    for p, v in r["protect"].items():
        L.append(f"| {p} | {v['before']} | {v['after']} | {'一致' if v['before'] == v['after'] else '**相違**'} |")
    c = r["test_answers"]
    L += ["", f"試験の中の確認への答え（y {c['y']} 回・n {c['n']} 回）と、条件ごとの合否の入力（{c['judge']} 回）は、すべて試験データ "
              f"`{r['data']}` に対して行いました。各ステップで、データの場所（ANS_DATA と対話エンジン）が試験データであることと、本体のデータの指紋が変わっていないことを確かめています。",
          "本番の委託・承認・採用（本体のデータの記録）は、読んでも書いてもいません（指紋の一致で確認）。"]
    if fails:
        L += ["", "## 4. 期待と違ったステップの詳細", ""]
        for s in fails:
            L.append(f"### {s['id']}")
            if s.get("input") is not None:
                L.append(f"- 入力：{_cell(s['input'], 300)}")
            for ck in s["checks"]:
                if not ck["ok"]:
                    L.append(f"- ×{ck['check']}" + (f"：{ck['detail']}" if ck.get("detail") else ""))
            a = s.get("actual") or {}
            if a.get("text"):
                L.append("- 実際の表示：" + _cell(a["text"], 400))
            if a.get("confirm"):
                L.append("- 確認画面：" + _cell(" / ".join(a["confirm"]), 400))
            if a.get("after"):
                L.append("- 答えた後の表示：" + _cell(a["after"], 300))
            L.append("")
    if r["stopped"] and r["stopped"].get("trace"):
        L += ["", "## 想定外のエラーの記録", "", "```", r["stopped"]["trace"][-3000:], "```"]
    L += ["", "全文の記録：transcript.txt（対話の画面と同じ内容）／ result.json（機械で読む形）／ progress.jsonl（ステップごとの開始・終了。途中で止まった場所が分かる）"]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- 起動
def default_protect():
    """本体のデータ：実行しているコードの ai_night_shift/data と、起動時の ANS_DATA（設定されていれば）。"""
    from ai_night_shift import inbox
    ps = [inbox.package_dir() / "data", inbox.package_dir().parent / "ai_night_shift_work"]      # 本体の作業領域も、変わらないことを確かめる
    if os.environ.get("ANS_DATA"):
        ps.append(inbox.data_dir())
    return ps


def ask_approval(scen, cap, run_dir, inp=input, tty=None):
    """実 AI を使う試験の事前承認。端末で利用者が y と答えたときだけ。端末でない入力（ほかのプログラム・AI からの起動）では断る。"""
    print(f"実 AI（haiku）を使うシステム試験を始めます：{scen['name']}　{scen.get('title', '')}")
    print(f"  実 AI の呼び出しの目安：最大 {ai_estimate(scen)} 回程度（定型でない発言の数。条件の確認中の答えも数えた多めの値）")
    print(f"  上限：この試験実行で {cap} 回（再試行も数える。上限に達したら、追加の呼び出しはしません。既存の、より厳しい上限も効きます）")
    print(f"  試験データ：{Path(run_dir) / 'data'}（本体のデータには触れません）。概算費用は記録するだけで、金額では止めません")
    if not (sys.stdin.isatty() if tty is None else tty):
        print("実 AI を使う試験は、利用者が端末で y と答えて事前承認したときだけ行います（いまの入力は端末ではありません）。何もしていません。")
        return None
    try:
        a = inp("実 AI を使う試験を始めますか？ y で開始（それ以外は中止）: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        a = ""
    if a not in ("y", "yes"):
        print("中止しました。何もしていません。")
        return None
    return {"how": "利用者が端末で y と答えた", "at": jst(now()), "cap": cap}


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser(prog="python -m systest.runner", description="AI夜勤のシステム試験を、シナリオに沿って人の操作なしで行う（既定は Fake）")
    ap.add_argument("scenario", nargs="?", help="シナリオの名前（systest/scenarios の中）か、JSON ファイルの場所")
    ap.add_argument("--list", action="store_true", help="シナリオの一覧")
    ap.add_argument("--real-ai", action="store_true", help="実 AI（haiku）を使う。開始前に、端末で y と答える事前承認が要る")
    ap.add_argument("--max-ai-calls", type=int, default=DEFAULT_CAP, help=f"この試験実行での AI の呼び出し上限（既定 {DEFAULT_CAP}。再試行も数える）")
    ap.add_argument("--out", help="結果フォルダを作る場所（既定: リポジトリの results/systest。Git の管理外）")
    ap.add_argument("--protect", action="append", default=[], metavar="フォルダ", help="試験の前後・各ステップで、変わっていないことを確かめる本体のデータ（複数可）")
    a = ap.parse_args(argv)
    if a.list or not a.scenario:
        for p in sorted(SCENARIOS.glob("*.json")):
            s = json.loads(p.read_text(encoding="utf-8"))
            print(f"{p.stem:<16} AI:{s.get('ai', 'none'):<10} {len(s.get('steps', []))} ステップ  {s.get('title', '')}")
        return 0
    try:
        scen, _ = load_scenario(a.scenario)
    except (OSError, ValueError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    if a.max_ai_calls < 1:
        print("エラー: --max-ai-calls は 1 以上です", file=sys.stderr)
        return 2
    if a.real_ai and scen.get("ai") != "interpret":
        print(f"エラー: シナリオ {scen['name']} は実 AI を使いません（ai: {scen.get('ai', 'none')}）。--real-ai なしで実行してください", file=sys.stderr)
        return 2
    run_dir = Path(a.out or REPO / "results" / "systest") / f"{scen['name']}-{now().astimezone(JST):%Y%m%d-%H%M%S}-{'real' if a.real_ai else 'fake'}"
    approval = None
    if a.real_ai:
        approval = ask_approval(scen, a.max_ai_calls, run_dir)
        if not approval:
            return 2
    r = Runner(scen, run_dir, real=a.real_ai, cap=a.max_ai_calls, protect=default_protect() + a.protect, approval=approval)
    try:
        v = r.run()
    except ScenarioError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    res = r.result
    print(f"判定: {v}　（ステップ {res['steps_total']} 件中 実施 {res['steps_done']}・合格 {res['passed']}・不一致 {res['failed']}）")
    if res["stopped"]:
        print(f"停止: {res['stopped']['at']} で停止：{res['stopped']['reason']}")
    show_safety_stops(run_dir)
    mm = res["metrics"]
    print(f"AI: 実 AI {mm['real']['calls']} 回（{mm['real']['seconds']} 秒、概算 {mm['real']['cost_usd'] or 0:.4f} USD）／Fake {mm['fake']['calls']} 回")
    print(f"結果: {run_dir / 'result.md'}")
    return {"合格": 0, "不合格": 1}.get(v, 2)


if __name__ == "__main__":
    sys.exit(main())
