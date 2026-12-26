"""ans コマンド。S1：add / list / show / import / amend / redact / delete / doctor / init。"""
import argparse
import json
import re
import sys
from pathlib import Path

from . import __version__, fsutil, gitx
from datetime import datetime

from .fsutil import StoreError
from .inbox import Inbox, data_dir

COMMANDS = ["add", "list", "show", "import", "amend", "redact", "delete", "doctor", "init", "version",
            "plan", "backlog", "item", "move", "cancel", "questions", "answer", "release", "ledger", "ai-check", "fix", "undo", "allow", "revoke", "run", "resume", "stop", "runs", "classify", "start", "status", "talk",
            "result", "review", "morning", "revise", "revert", "adopt", "confirm", "env-survey", "export", "night", "enable-unattended", "disable-unattended",
            "delegate", "receive", "reject", "delegations", "delegation", "parallel", "run-worker"]


def _out(s=""):
    print(s)


def _read_input(args):
    if getattr(args, "file", None):
        return Path(args.file).read_bytes()
    text = getattr(args, "text", None)
    if text:
        return " ".join(text).encode("utf-8")
    if sys.stdin.isatty():
        print("内容を入力してください（終わりは Ctrl-Z→Enter（Windows）／Ctrl-D（その他））:", file=sys.stderr)
    return sys.stdin.buffer.read()


def _first_line(b, n=60):
    s = b.decode("utf-8", errors="replace").strip().splitlines()
    s = s[0] if s else ""
    return s if len(s) <= n else s[: n - 1] + "…"


def cmd_add(args, box):
    data = _read_input(args)
    meta = box.add(data, source="cli", tags=args.tag or [])
    _out(f"登録しました: {meta['id']}")
    if meta.get("dup_of"):
        _out(f"  （同じ内容がすでにあります: {meta['dup_of']}。重複の印だけ付けました）")
    if meta["secret_suspect"]:
        _out("  【注意】機密の疑い: " + ", ".join(meta["secret_suspect"])
             + "。保存はローカルのみで、外部の AI へは送られません。誤登録なら ans redact／ans delete で直せます")
    return 0


def cmd_list(args, box):
    imported = box.import_drop()
    if imported:
        _out(f"drop/ から {len(imported)} 件を取り込みました")
    rows = box.all_meta()
    if not args.all:
        rows = [m for m in rows if not m.get("deleted")]
    if args.limit:
        rows = rows[-args.limit:]
    if not rows:
        _out("（登録はありません）")
        return 0
    for m in rows:
        if m.get("deleted"):
            _out(f"{m['id']}  [削除済み]")
            continue
        _, text = box.get(m["id"])
        flags = []
        if m.get("dup_of"):
            flags.append("重複")
        if m.get("secret_suspect"):
            flags.append("機密の疑い")
        if m.get("revision", 1) > 1:
            flags.append(f"訂正{m['revision'] - 1}")
        if m.get("possibly_incomplete"):
            flags.append("途中で途切れた可能性")
        f = f" [{' / '.join(flags)}]" if flags else ""
        _out(f"{m['id']}  {_first_line(text or b'')}{f}")
    return 0


def cmd_show(args, box):
    eid = box.resolve(args.id)
    meta, text = box.get(eid)
    if meta.get("deleted"):
        _out(f"{eid}: 削除済み（{meta.get('deleted_utc')}）理由: {meta.get('reason') or '—'}")
        return 0
    if args.raw:
        sys.stdout.flush()
        sys.stdout.buffer.write(text)
        sys.stdout.buffer.flush()
        return 0
    _out(f"ID: {eid}")
    _out(f"登録: {meta['created_utc']}  サイズ: {meta['bytes']} バイト  版: {meta.get('revision', 1)}  出所: {meta.get('source')}")
    if meta.get("dup_of"):
        _out(f"重複: {meta['dup_of']}")
    if meta.get("secret_suspect"):
        _out("機密の疑い: " + ", ".join(meta["secret_suspect"]))
    if not box.verify(eid):
        _out("【警告】本文のハッシュがメタと一致しません。ans doctor を実行してください")
    _out("-" * 40)
    _out(text.decode("utf-8", errors="replace"))
    return 0


def cmd_import(args, box):
    ids = box.import_drop()
    _out(f"{len(ids)} 件を取り込みました" if ids else "取り込むファイルはありません（置き場所: " + str(box.data / "drop") + "）")
    return 0


def cmd_amend(args, box):
    eid = box.resolve(args.id)
    if not (args.file or args.text):
        raise StoreError("新しい内容を指定してください（例: ans amend <id> \"新しい文\"、--file F）")
    box.amend(eid, _read_input(args), reason=args.reason or "")
    _out(f"訂正しました: {eid}（前の版は history/ に残しています）")
    return 0


def cmd_redact(args, box):
    eid = box.resolve(args.id)
    _, n = box.redact(eid, args.match, reason=args.reason or "")
    _out(f"{n} か所を [REDACTED] に置き換えました: {eid}（前の版は残していません）")
    return 0


def cmd_delete(args, box):
    eid = box.resolve(args.id)
    box.delete(eid, reason=args.reason or "")
    _out(f"本文を削除しました: {eid}（ID・時刻・理由・ハッシュの墓標だけ残ります）")
    return 0


def cmd_doctor(args, box):
    rep, problems = box.doctor()
    for r in rep:
        _out(r)
    _out(f"検査完了：自動で直した/確認した項目 {len(rep) - problems} 件、人間の確認が要る問題 {problems} 件")
    return 1 if problems else 0


def cmd_init(args, box):
    box.ensure()
    for sub in ("inbox", "drop", "events"):
        (box.data / sub).mkdir(parents=True, exist_ok=True)
    lines, tracked = gitx.init_exclude(box.data, args.repo)
    for l in lines:
        _out(l)
    _out(f"データの場所: {box.data}")
    return 0


KIND_JA = {"develop": "開発", "investigate": "調査", "verify": "確認", "other": "その他"}
STATE_JA = {"organized": "整理済み", "ready": "整理済み・実行は未許可", "needs_human": "ご回答待ち", "cancelled": "取り消し", "merged": "統合済み",
            "running": "実行中", "adopted": "採用済み", "accepted": "実行済み・AI の確認済み（人の確認と採用はまだ）", "in_review": "実行済み・人間のレビュー待ち", "held": "保留"}


def _permit_label(item, permits):
    s = permits.status(item)
    if item["state"] in ("cancelled", "merged"):
        return STATE_JA.get(item["state"], item["state"])
    if item["state"] in ("accepted", "in_review", "running", "adopted"):
        return STATE_JA[item["state"]]
    if s == "valid" and item["state"] != "held":
        return "実行許可済み（夜勤も許可）" if permits.night_ok(item) else "実行許可済み"
    if item["state"] == "held":
        h = item.get("hold") or {}
        from .run import CATEGORY_JA
        why = {"direct_incomplete": "直接実行では完了できませんでした：" + CATEGORY_JA.get(h.get("category"), "原因を判断できない"),
               "blocked": "先に必要な仕事を待っています：" + ", ".join(item.get("blocked_by", [])),
               "capability": "必要な環境能力が確認されていません"}.get(h.get("kind"), "")
        return "保留（" + why + "）"
    if s == "stale":
        return "許可が外れました（" + (permits.stale_reason(item) or "内容が変わったため") + "。もう一度許可してください）"
    return STATE_JA.get(item["state"], item["state"])


def _bl(box):
    from .backlog import Backlog
    return Backlog(box.data)


def _real_adapter(profile):
    import json as _json
    from .claudecode import ClaudeCodeAdapter
    from .inbox import package_dir
    prof = {"haiku": {"service": "claude-code", "model": "haiku", "expect": "haiku"}}
    f = package_dir() / "config" / "profiles.json"
    if f.exists():
        prof.update(_json.loads(f.read_text(encoding="utf-8-sig")))
    if profile not in prof or prof[profile].get("service") != "claude-code":
        raise StoreError(f"未知のプロファイルです: {profile}")
    return ClaudeCodeAdapter(model=prof[profile]["model"], expect=prof[profile].get("expect", profile))


def _preflight_or_stop(adapter, startup=True):
    """実 AI を使う前の確認（AI は呼ばない）：認証の方式と、Claude Code の起動情報。だめなら起動しない。実 AI を使う全部のコマンドが、ここを通る。
    startup=False：まとめた実行の子プロセス用。起動情報は、調整役が始める前に確かめている（子の全部で行うと、全体のロックを長く持つ）。毎回の呼び出しの検査は、子でも同じ。"""
    pf = adapter.preflight() if startup else adapter.preflight(startup=False)
    _out(f"認証の確認: 方式={pf.get('auth')} 提供元={pf.get('provider', '?')} プラン={pf.get('plan', '?')}")
    if pf.get("parent_env_signs"):
        _out("  （従量課金の兆候となる環境変数が親の環境にあります：子プロセスには渡しません: " + ", ".join(pf["parent_env_signs"]) + "）")
    st = pf.get("startup")
    if st:
        _out(f"起動情報の確認（AI は呼んでいません）: Claude Code {st['cli_version']} 有効なプラグイン={len(st['plugins'])} 件" + ("（承認済みだけ）" if st["ok"] else ""))
    if not pf["ok"]:
        e = StoreError("実 AI を起動しません: " + pf["why"])
        e.code = pf.get("code", "auth")          # 無人運用の停止（HALT）の種類：auth（認証）／safety（起動情報）
        raise e


def _policy(box):
    """方針。実 AI の利用の同意記録（ans start）も反映する。無人運用の経路はこれを使わない。"""
    from .inbox import package_dir
    from .ledger import load_policy
    return load_policy(package_dir(), data=box.data)


def _pick_profile(args, box, policy):
    """--profile があればそれ。--fake なら None。どちらも無ければ、有効な同意があるときだけ同意したプロファイル。"""
    from . import settings
    if getattr(args, "profile", None):
        return args.profile
    if getattr(args, "fake", False):
        return None
    return settings.default_profile(box.data, policy)


_NO_MODE = "実行方法を指定してください：--profile haiku／--fake（試験用）。実 AI を使い始めるなら、先に ans start（上限を確認して同意）"


def cmd_ai_check(args, box):
    """疎通確認（1回）。機密のない固定の入力で、ツール・設定・MCP の無効化と認証経路を確認する。"""
    from .ledger import BudgetStop, Ledger, load_policy
    from .inbox import package_dir
    from .organize import Organizer
    adapter = _real_adapter(args.profile)
    _preflight_or_stop(adapter)
    policy = load_policy(package_dir())
    org = Organizer(box, _bl(box), Ledger(box.data), policy, adapter, profile=args.profile)
    try:
        res = org.call("check", '疎通確認です。次の JSON だけを返してください: {"ok": true}', {})
    except BudgetStop as b:
        _out(f"停止: {b.reason}")
        _out("確認の内容: " + json.dumps(adapter.last, ensure_ascii=False))
        return 1
    _out(f"応答の状態: {res.status}  モデル: {res.model}  利用量: {res.usage}  停止理由: {res.stop_reason}")
    _out("確認の内容: " + json.dumps(adapter.last, ensure_ascii=False))
    _out("応答: " + res.text[:200])
    return 0 if res.status == "ok" else 1


def cmd_plan(args, box):
    from .ai import RuleFake
    from .ledger import Ledger, load_policy
    from .inbox import package_dir
    from .organize import Organizer
    if args.show_prompt:
        policy = _policy(box)
        org = Organizer(box, _bl(box), Ledger(box.data), policy, None, profile="fake")
        org.protect = {_bl(box).resolve_item(x) for x in (args.protect or [])}
        prompts, held = org.preview()
        for eids, pr in prompts:
            _out(f"=== 送信する内容（原文 {len(eids)} 件、{len(pr)} 文字）。AI は呼んでいません ===")
            _out(pr)
        for eid, kinds in held:
            _out(f"（送信保留・含まれません: {eid} 機密の疑い {', '.join(kinds)}）")
        if not prompts:
            _out("送る内容はありません")
        return 0
    policy = _policy(box)
    profile = _pick_profile(args, box, policy)
    if not args.fake and not profile:
        raise StoreError(_NO_MODE)
    if profile:
        adapter = _real_adapter(profile)
        _preflight_or_stop(adapter)
        org = Organizer(box, _bl(box), Ledger(box.data), policy, adapter, profile=profile)
    else:
        org = Organizer(box, _bl(box), Ledger(box.data), policy, RuleFake(), profile="fake")
    org.protect = {_bl(box).resolve_item(x) for x in (args.protect or [])}
    made = org.run()
    for r in org.report:
        _out(r)
    if not org.report:
        _out("整理する新しい原文はありません")
    if made:
        _out("確認: ans backlog")
    return 0


def cmd_backlog(args, box):
    bl = _bl(box)
    from .permits import Permits
    permits = Permits(box.data)
    from .delegate import Delegations, STATUS_JA as STATUS_JA_DL
    delegs = Delegations(box.data)
    items = {i["id"]: i for i in bl.items()}
    n = 0
    opens = {}
    for d in bl.decisions("open"):
        opens[d["item"]] = opens.get(d["item"], 0) + 1
    for iid in bl.order():
        it = items[iid]
        if it["state"] in ("cancelled", "merged") and not args.all:
            continue
        n += 1
        flags = []
        if opens.get(iid):
            flags.append(f"質問{opens[iid]}件")
        if it.get("stale_source"):
            flags.append("原文が訂正された")
        if it.get("possible_dup_of"):
            flags.append("重複の可能性:" + ",".join(it["possible_dup_of"]))
        if it.get("audit_failed"):
            flags.append("取りこぼし確認が未完")
        if it.get("scope") == "product_wide":
            flags.append("製品全体に適用")
        if it.get("assurance") == "R2":
            flags.append("人間のレビューが必要")
        dl = delegs.active(iid)
        if dl:
            flags.append(f"外部AIに委託中（{dl['id']}／{STATUS_JA_DL[dl['status']]}）")
        elif it.get("delegation"):
            flags.append(f"外部AIへの委託（{it['delegation']}）で採用")
        f = f" ⚠ {' / '.join(flags)}" if flags else ""
        _out(f"{n:>2}. {iid} [{KIND_JA.get(it['kind'], it['kind'])}/{_permit_label(it, permits)}] {it['title']}{f}")
    if not n:
        _out("（バックログは空です。登録は ans \"...\"、整理は ans plan）")
    return 0


def cmd_item(args, box):
    from .permits import Permits, active_criteria
    bl = _bl(box)
    it = bl.get_item(bl.resolve_item(args.id))
    _out(f"{it['id']}  {it['title']}  [{KIND_JA.get(it['kind'])}/{_permit_label(it, Permits(box.data))}]")
    if it.get("scope") == "product_wide":
        _out("※ 製品全体に適用する仕事です")
    _out(f"目的: {it['purpose']}")
    _out("完了の条件（原文の対応つき）:")
    for c in it["criteria"]:
        mark = "（取り下げ済み）" if c.get("dropped") else ""
        extra = "  ※取りこぼし確認で追加" if c.get("from_audit") else ("  ※あなたの修正で追加" if c.get("from_correction") else ("  ※あなたの修正で直した" if c.get("revised_by") else ""))
        _out(f"  {c['id']}. {mark}{c['text']}{extra}")
        for f in c.get("fragments", []):
            _out(f"       原文 {f['id']}: 「{f['text']}」")
    if it.get("depends_on"):
        _out("先にやること: " + ", ".join(it["depends_on"]))
    if it.get("relates_to"):
        _out("関連: " + ", ".join(it["relates_to"]))
    for c in it.get("clarifications", []):
        _out(f"確認済み: {c['question']} → {c['answer']}")
    for c in it.get("corrections", []):
        _out(f"あなたの修正（{c['id']}）: 「{c['text']}」")
    if it.get("needs"):
        _out(f"実行に必要な能力（AI の判断）: {it['needs']}")
    if it.get("assurance") == "R2":
        _out("人間のレビュー（R2）: 実行後に「要確認」になり、あなたが ans adopt で承認するまで採用されません")
    if it.get("origin") == "ai_discovered":
        d = it.get("discovered_from", {})
        _out(f"※ AI が実行中に見つけた仕事です（{d.get('item')} の実行 {d.get('run')} で。理由: {d.get('reason')}）")
    from .run import CATEGORY_JA, RunStore
    last = RunStore(box.data).last_for(it["id"])
    if last:
        _out(f"最後の実行 {last['id']}: " + _run_line(last))
        for g in (last.get("verification") or {}).get("global_na", []):
            _out(f"  全体の条件 {g[0]}/{g[1]}: この仕事では直接確認できません（製品全体として達成したことにはなりません）")
        if last.get("result") and last["result"].get("deliverable"):
            _out("  成果物: " + str(last["result"]["deliverable"])[:600])
    return 0


def _run_line(r):
    from .run import CATEGORY_JA
    if r.get("outcome") in ("accepted", "in_review"):
        return "実行した（" + ("別の AI も確認" if r.get("basis") == "independent_ai" else "AI の自己申告のみ") + "。人の確認と採用はまだ）" + ("人間のレビュー待ち" if r["outcome"] == "in_review" else "")
    if r.get("outcome") == "incomplete":
        return f"直接実行では完了できず保留（{CATEGORY_JA.get(r.get('category'), '?')}／{r.get('confidence')}）: {r.get('reason', '')[:200]}"
    if r.get("outcome") == "blocked":
        return "先に必要な仕事を待っている（" + ", ".join(r.get("discovered", [])) + "）"
    i = r.get("interrupted")
    return "途中（続きは ans resume）" + (f"：{i['reason']}" if i else "")


def _corrector(args, box):
    from .ai import RuleFake
    from .correct import Corrector
    from .inbox import package_dir
    from .ledger import Ledger, load_policy
    policy = _policy(box)
    profile = _pick_profile(args, box, policy)
    if not args.fake and not profile:
        raise StoreError(_NO_MODE)
    if profile:
        ad = _real_adapter(profile)
        _preflight_or_stop(ad)
        return Corrector(box, _bl(box), Ledger(box.data), policy, ad, profile=profile)
    return Corrector(box, _bl(box), Ledger(box.data), policy, RuleFake(), profile="fake")


def cmd_fix(args, box):
    import re
    words = list(args.text)
    hint = []
    while words and re.fullmatch(r"[Tt]\d+", words[0]):
        hint.append(_bl(box).resolve_item(words.pop(0)))
    from .ledger import BudgetStop
    if args.show_prompt:
        from .correct import fix_prompt
        from .ledger import Ledger, load_policy
        from .inbox import package_dir
        from .correct import Corrector
        c = Corrector(box, _bl(box), Ledger(box.data), load_policy(package_dir()), None, profile="fake")
        pr = fix_prompt(" ".join(words).strip(), c._summary(), hint)
        _out(f"=== 送信する内容（{len(pr)} 文字）。AI は呼んでいません ===")
        _out(pr)
        return 0
    cor = _corrector(args, box)
    try:
        rec = cor.fix(" ".join(words), hint)
    except BudgetStop as b:
        _out(f"停止しました（{b.reason}）。何も変更していません")
        return 1
    if rec["status"] == "applied":
        for l in rec["changes"]:
            _out("・" + l)
        if rec.get("note"):
            _out("※ 今回はここまでです：" + rec["note"])
        _out(f"あなたの言葉は修正 {rec['id']} として記録しました。違っていたら ans undo で元に戻せます")
        return 0
    if rec["status"] == "needs_info":
        _out("もう少し教えてください（何も変更していません）：" + rec["clarify"])
        _out("答えを入れて、もう一度 ans fix \"…\" で伝えてください")
        return 0
    _out("修正できませんでした：" + rec.get("why", ""))
    return 1


def cmd_undo(args, box):
    from .correct import Corrector
    from .inbox import package_dir
    from .ledger import Ledger, load_policy
    rec = Corrector(box, _bl(box), Ledger(box.data), load_policy(package_dir()), None, profile="fake").undo(args.id)
    _out(f"修正 {rec['id']} を元に戻しました")
    return 0


def _confirm_allow(args, box, cand, policy):
    """許可の前に、対象・必要な能力・実行方式・上限を1回だけ示して、人間に確認する。--yes は明示した非対話の確認。"""
    from . import settings
    from .ledger import Ledger
    if getattr(args, "brief", False):      # 対話エンジンが、確認の前に同じ内容を示し済み（確認後は結果を中心に表示する）
        return _yes_or_ask(args, "この内容で実行を許可しますか？")
    _out("実行を許可しようとしている仕事:")
    for it in cand:
        _out(f"  {it['id']} {it.get('title', '')}  必要な能力: {it.get('needs') or '未判断'}")
    for ln in settings.limits_lines(policy, Ledger(box.data), box.data, _pick_profile(args, box, policy)):
        _out("  " + ln)
    _out("  " + settings.NOTE)
    return _yes_or_ask(args, "この内容で実行を許可しますか？")


def _parse_expect(items, ids):
    import re
    out = {}
    for e in items or []:
        m = re.fullmatch(r"(T\d{3})=([0-9a-f]{16})", e)
        if not m:
            raise StoreError(f"--expect の形式が正しくありません: {e[:40]}（仕事番号=内容ハッシュ）")
        out[m.group(1)] = m.group(2)
    if set(out) - set(ids):
        raise StoreError("--expect の対象が、許可する仕事に含まれていません。何も許可していません")
    return out


def cmd_allow(args, box):
    from .permits import Permits
    bl = _bl(box)
    pm = Permits(box.data)
    if args.all:
        ids = [i["id"] for i in bl.items() if i["state"] == "ready" and pm.status(i) != "valid" and not i.get("stale_source")]
    else:
        ids = [bl.resolve_item(x) for x in args.ids]
    if not ids:
        _out("許可できる仕事がありません")
        return 0
    from .inbox import package_dir
    from .ledger import load_policy
    policy = _policy(box)      # 状態を変える前に、設定を読んで検証する（読めなければ何も変えずに止める）
    cand = [bl.get_item(i) for i in ids]
    expect = _parse_expect(args.expect, ids)
    if not _confirm_allow(args, box, cand, policy):
        return 1
    if expect:      # 確認した内容と、ロックの中で今許可する内容の一致を確かめる（確認の後に変わっていたら、その仕事は許可しない）
        from .permits import content_hash
        cand = [bl.get_item(i) for i in ids]
        stale = [it["id"] for it in cand if it["id"] in expect and content_hash(it) != expect[it["id"]]]
        for i in stale:
            _out(f"許可できません {i}: 確認した後で、仕事の内容が変わりました。もう一度確認してください")
        cand = [it for it in cand if it["id"] not in stale]
        if not cand:
            return 1
    if args.review:      # 人間のレビュー（R2）の指定。許可の指紋に含めて許可する（許可できなかった仕事の指定は変えない）
        cand = [dict(it, assurance="R2") for it in cand]
    rec, refused = pm.grant(cand, bl.decisions("open"), args.note or "", night=args.night)
    for i, why in refused:
        _out(f"許可できません {i}: {why}")
    if rec and args.review:
        for g in rec["items"]:
            it = bl.get_item(g["item"])
            it["assurance"] = "R2"
            bl.save_item(it)
    if rec:
        for g in rec["items"]:
            it = bl.get_item(g["item"])
            if it["state"] == "held":      # 完了できなかった仕事を、許可し直して、もう一度実行できる状態に戻す（理由は記録に残る）
                it.setdefault("hold_history", []).append(it.pop("hold", {}))
                it["state"] = "ready"
                bl.save_item(it)
        _out(f"実行を許可しました（{rec['id']}）: " + ", ".join(g["item"] for g in rec["items"]))
        r2 = [g["item"] for g in rec["items"] if bl.get_item(g["item"]).get("assurance") == "R2"]
        if r2:
            _out("※人間のレビュー（R2）が必要な仕事: " + ", ".join(r2) + "。実行後は「要確認」になり、あなたが内容を読んで ans adopt で承認するまで、採用されません")
        if args.night:
            _out("※夜勤（人間がいない間の実行）も許可しました。夜勤の実行には、別に無人運用の有効化の記録が要ります（ans enable-unattended）")
        _out("※許可は、仕事の内容が変わると外れます。許可された仕事の中の細かい作業ごとの確認は求めません")
        if policy.get("exec_mode", "no_exec") == "no_exec" and any(bl.get_item(g["item"]).get("needs") in ("code_exec", "workspace_files") for g in rec["items"]):
            _out("※この環境では、AI が作ったコードを実行しません（テスト未実施）。コードと確認コマンドの提案が成果物になります。確認は、あなたが対象プロジェクトの既存の環境で行い、結果を ans confirm で記録してください（記録がないと採用できません）")
    return 0 if rec else 1


def _reference(args):
    f = getattr(args, "reference", None)
    return Path(f).read_text(encoding="utf-8") if f else ""


def _refname(args):
    f = getattr(args, "reference", None)
    return Path(f).name if f else ""


def _env(policy):
    """実行方式（policy の exec_mode）から環境を作る。標準は no_exec（環境の構築は不要）。未知の方式・まだ使えない方式は、止める（弱い方式への自動の切り替えはしない）。"""
    from .env import NoExecEnv
    from .inbox import work_dir
    mode = policy.get("exec_mode", "no_exec")
    if mode != "no_exec":
        raise StoreError(f"実行方式 {mode} は、この版では使えません（標準の no_exec のみ。実行を伴う方式は、その環境での能力の確認と承認が済んでから有効にします）")
    return NoExecEnv(work_dir())


def _runner(args, box, run_id=None):
    from .ai import RuleFake
    from .inbox import package_dir
    from .ledger import Ledger, load_policy
    from .run import Runner
    policy = _policy(box)
    profile = _pick_profile(args, box, policy)
    if not args.fake and not profile:
        raise StoreError(_NO_MODE)
    if profile:
        ad = _real_adapter(profile)
        if run_id is None:
            _preflight_or_stop(ad)
        else:                                    # まとめた実行の子プロセス
            _preflight_or_stop(ad, startup=False)
        return Runner(box, _bl(box), Ledger(box.data), policy, ad, profile=profile, env=_env(policy), reference=_reference(args), reference_name=_refname(args), run_id=run_id)
    return Runner(box, _bl(box), Ledger(box.data), policy, RuleFake(), profile="fake", env=_env(policy), reference=_reference(args), reference_name=_refname(args), run_id=run_id)


def _run_lines(args, box, r, ids):
    """仕事を実行する。最大同時実行数が 2 以上なら、仕事ごとの実行のプロセスで同時に進める（既定は 1：従来どおり 1 つずつ）。"""
    from . import parallel
    n, why = parallel.effective(box.data, r.policy)
    if why:
        _out(why)
    if n <= 1:
        return r.run_all(ids)
    _out(f"同時に実行する仕事の数: 最大 {n}（上限は、すべての実行で共有します。互いに関係する仕事は、同時には実行しません）")
    return parallel.run_batch(r, ids, n, fake=bool(args.fake), reference=getattr(args, "reference", None))


def cmd_run_worker(args, box):
    """内部用：まとめた実行の中の、仕事 1 つ分の実行（調整役の ans run・ans resume が起動する）。"""
    from . import lease, parallel
    from .ledger import BudgetStop
    b = lease.batch_live(box.data)
    if not b or b.get("id") != args.batch or not isinstance(b.get("t0"), (int, float)):
        raise StoreError("まとめた実行の調整役が見つかりません。実行していません")
    # 実行方法・開始時刻・参考ファイルは、調整役の記録から読む（起動コマンドでは指定できない：直接起動しても、時間の上限や実行方法を変えられない）
    args.fake, args.profile, args.reference = bool(b.get("fake")), b.get("profile"), b.get("reference")
    r = _runner(args, box, run_id=args.batch)
    r.t0 = float(b["t0"])                       # 実行の時間の上限は、まとめた実行の開始から数える
    r.batch = True
    for line in r.run_all([args.id], keep_stop=True):
        _out(line)
    if isinstance(r.last_stop, BudgetStop):
        lease.set_stopping(box.data, args.batch, r.last_stop.reason)
    return parallel.WORKER_STOP if (r.last_stop is not None or r.stop_file.exists()) else 0


def cmd_parallel(args, box):
    """最大同時実行数の表示と設定（AI は呼ばない）。"""
    from . import parallel
    pol = _policy(box)
    if args.n is None:
        n, why = parallel.effective(box.data, pol)
        _out(f"最大同時実行数: 設定 {parallel.setting(box.data)} ／ 設定できる最大 {parallel.ceiling(pol)} ／ いま使われる数 {n}" + (f"（{why}）" if why else ""))
        _out("変えるには: ans parallel 数（1 にすると、従来どおり 1 つずつ実行します）")
        return 0
    if args.n < 1 or args.n > parallel.ceiling(pol):
        raise StoreError(f"最大同時実行数は 1 〜 {parallel.ceiling(pol)} です")
    _out(f"最大同時実行数を {parallel.setting(box.data)} から {args.n} にします。")
    if args.n > 1:
        _out("  ・呼び出し回数の上限（1 回の実行・1 日・累計など）は、同時に実行する仕事の全体で共有します。上限は増えません")
        _out("  ・同じ時間に使う量は増えます（利用枠の消費が速くなります）")
        _out(f"  ・止まる条件（停止の依頼・上限・安全停止など）に当たった後も、実行中の呼び出しは完了を待ちます（最大で、あと {args.n - 1} 回が完了しえます）")
        _out("  ・互いに関係する仕事（先にやること・関連・製品全体の条件）は、同時には実行しません。無人運用（夜勤）は 1 つずつのままです")
        _out("  ・仕事ごとの実行の許可（ans allow）・確認・採用は、これまでと同じです")
    if not _yes_or_ask(args, "この設定にしますか？"):
        return 1
    parallel.set_setting(box.data, args.n, pol)
    _out(f"最大同時実行数を {args.n} にしました")
    return 0


def _show_prompts(args, box, what):
    from .ai import RuleFake
    from .inbox import package_dir
    from .ledger import Ledger, load_policy
    from .run import Runner, classify_prompt, run_prompt
    bl = _bl(box)
    pol = load_policy(package_dir())
    r = Runner(box, bl, Ledger(box.data), pol, RuleFake(), profile="fake", env=_env(pol), reference=_reference(args))
    if what == "classify":
        todo = [i for i in bl.items() if i["state"] not in ("cancelled", "merged") and not i.get("needs")]
        if not todo:
            _out("判断が必要な仕事はありません")
            return 0
        p = classify_prompt(todo)
        _out(f"=== 送信する内容（{len(p)} 文字）。AI は呼んでいません ===")
        _out(p)
        return 0
    ids = [bl.resolve_item(x) for x in args.ids] or None
    todo, skipped = r.select(ids)
    for iid in todo:
        it = bl.get_item(iid)
        if hasattr(r.env, "prepare_workspace") and it.get("needs") in ("workspace_files", "code_exec"):      # コードの仕事は、コード用の指示で送る（現在のファイルは空の作業領域）
            from .code import code_prompt
            p = code_prompt(r.context(it), {}, [], "", getattr(r.env, "executes", True))
        else:
            p = run_prompt(r.context(it))
        _out(f"=== {iid} の実行で送信する内容（{len(p)} 文字）。AI は呼んでいません。実行後の独立した確認（R0 以外）では、成果物の本文と完了条件だけを別に送ります ===")
        _out(p)
    for iid, why, _ in skipped:
        _out(f"{iid}: {why}")
    return 0


def cmd_run(args, box):
    bl = _bl(box)
    if args.show_prompt:
        return _show_prompts(args, box, "run")
    ids = [bl.resolve_item(x) for x in args.ids] or None
    r = _runner(args, box)
    _show_limits(r, box, brief=args.brief)
    lines = _run_lines(args, box, r, ids)
    for line in lines:
        _out(line)
    if not lines:
        _out("実行できる仕事はありません（実行を許可した仕事だけが対象です。ans allow）")
    _show_limits(r, box, after=True)
    return 0


def _show_limits(r, box, after=False, brief=False):
    """実 AI を使う実行の前後に、効いている上限と使用量を示す（Fake のときは出さない）。"""
    from . import settings
    from .ledger import Ledger
    if r.profile == "fake" or (brief and not after):      # brief：実行前の上限は、確認の前に示し済み（実行後の使用量は残す）
        return
    _out(("【実行後】" if after else "【この実行の上限】") + " " + " ／ ".join(settings.limits_lines(r.policy, Ledger(box.data), box.data, r.profile)[:2]))
    if not after:
        _out(settings.NOTE)


def cmd_resume(args, box):
    r = _runner(args, box)
    ids = sorted(set(r.resumable()))
    if not ids:
        _out("途中の実行はありません")
        return 0
    _show_limits(r, box)
    for line in _run_lines(args, box, r, ids):
        _out(line)
    _show_limits(r, box, after=True)
    return 0


def cmd_night(args, box):
    """夜勤の 1 回分（S6-2）。無人の起動（有効化の記録・夜勤の許可）は S6-3 で、今は --attended（人間が見ている間）だけ。"""
    from . import night
    from .ledger import Ledger, load_policy
    from .inbox import package_dir
    d = box.data
    if args.halt:
        night.set_halt(d, "manual", args.halt)
        _out("HALT にしました。解除するまで、夜勤は何もしません")
        return 0
    if args.clear_halt is not None:
        try:
            h = night.clear_halt(d, args.clear_halt, args.regrant_first_call)
        except ValueError as e:
            raise StoreError(str(e))
        _out("HALT と停止の依頼を解除しました" + (f"（原因：{h['code']}）" if h else "（HALT はありませんでした）"))
        return 0
    if args.status:
        h, st = night.halt_state(d), night.load_state(d)
        _out("HALT：" + (f"{h['code']}（{h['reason']}）" if h else "なし"))
        _out("停止の依頼（STOP）：" + ("あり" if (d / "STOP").exists() else "なし"))
        _out("次に開始できる時刻：" + (datetime.fromtimestamp(st["not_before"]).astimezone().strftime("%Y-%m-%d %H:%M") if st.get("not_before") else "制限なし"))
        e = night.load_enablement(d)
        _out("無人運用の有効化：" + (f"{e['id']}（期限 {datetime.fromtimestamp(e['expires']).astimezone().strftime('%Y-%m-%d')}、プロファイル {e['profile']}、初回呼び出し {'認める' if e.get('first_call_allowed') else '認めない'}）" if e else "なし"))
        _out("初回呼び出しの枠：" + ("使用済み" if night.FirstCallGrant(d).used() else "未使用"))
        obs = Ledger(d).observations()
        _out("直近の利用枠の信号：" + (datetime.fromtimestamp(obs[-1][0]).astimezone().strftime("%Y-%m-%d %H:%M") + " に観測" if obs else "なし"))
        if obs and "allowed_warning" in obs[-1][1].get("statuses", []):
            rs = [w.get("resets_at") for w in (obs[-1][1].get("windows") or {}).values() if isinstance(w, dict) and (w.get("resets_at") or 0) > datetime.now().timestamp()]
            _out("利用枠の警告状態（allowed_warning）：無人では新しい呼び出しをしません" + (f"（すべての枠のリセット {datetime.fromtimestamp(max(rs)).astimezone().strftime('%Y-%m-%d %H:%M')} の後に再開。一方の枠のリセットだけでは解消とみなしません）" if rs else "（リセット済み）"))
        return 0
    unattended = not args.attended      # 人間が見ている間でない起動は、すべて無人。有効化の記録が有効でなければ、run_night が起動しない
    lock = fsutil.hold(d, timeout=0)
    try:
        lock.__enter__()
    except StoreError:
        _out("他の実行中のため、何もしませんでした（ロック）")
        return 0
    try:
        from . import lease
        for m in lease.recover(d):
            _out(m)
        if lease.others(d) or lease.batch_live(d):
            _out("他の実行中のため、何もしませんでした（実行中の仕事: " + (", ".join(sorted(lease.others(d))) or "なし") + "）")
            return 0
        try:
            r = _runner(args, box)
        except StoreError as e:
            if unattended and str(e).startswith("実 AI を起動しません"):
                night.set_halt(d, getattr(e, "code", "auth"), str(e))       # 無人で認証・起動情報が確認できない：人間が確認するまで続けない
                _out("HALT にしました: " + str(e))
                return 2
            raise
        rec = night.run_night(r, unattended=unattended, until=args.until, preflight=None, enablement=night.load_enablement(d) if unattended else None)
    finally:
        lock.__exit__()
    for line in rec["log"]:
        _out(line)
    s = rec["stop"]
    _out(f"夜勤の記録 {rec['id']}：{s['kind']}" + (f"（{s['code']}）" if s["code"] else "") + (f" {s['reason']}" if s["reason"] else "") + f"。呼び出し {rec['calls']} 回")
    return 0


def cmd_enable_unattended(args, box):
    """無人運用の有効化の記録を作る。対話の端末で、決まった文言を入力した場合だけ。HD-3 の判断が policy.json に記録されるまで作れない。
    この記録は OS の権限制御の代わりではない（同じ OS ユーザーのプロセスは、ファイルを直接書き換えられる）。"""
    from . import night
    from .inbox import package_dir
    from .ledger import load_policy
    ceilings = {"max_calls_per_week": args.max_calls_per_week, "quota_own_week_share": args.own_week_share,
                "quota_own_session_share": args.own_session_share, "quota_week_ceiling": args.week_ceiling,
                "quota_five_hour_stop_at": args.five_hour_stop_at}
    policy = load_policy(package_dir())
    confirmed = False
    if sys.stdin.isatty():
        _out("無人運用を有効にします。内容：")
        _out(f"  プロファイル {args.profile}／期限 {args.days} 日／時間帯 {args.window or '終日'}／初回呼び出し {'認める' if args.allow_first_call else '認めない'}")
        for k, v in ceilings.items():
            _out(f"  {k} = {v}")
        _out(f"  G5 の集計期間 {args.session_hours} 時間")
        _out("  この記録は OS の権限制御の代わりではありません。HD-3 の判断を記録できることは、利用規約上の許可が確認されたことを意味しません。判断は、あなたの責任で行ったものとして記録します。")
        confirmed = input(f"よければ「{night.CONFIRM_PHRASE}」と入力: ").strip() == night.CONFIRM_PHRASE
    try:
        rec = night.create_enablement(box.data, policy, profile=args.profile, ceilings=ceilings, days=args.days, windows=args.window or (),
                                      first_call_allowed=args.allow_first_call, overage_checked=args.overage_checked, confirmed=confirmed, session_hours=args.session_hours,
                                      note=args.note or "")
    except ValueError as e:
        raise StoreError(str(e))
    _out(f"無人運用を有効にしました（{rec['id']}。期限 {datetime.fromtimestamp(rec['expires']).astimezone().strftime('%Y-%m-%d')}）")
    return 0


def cmd_disable_unattended(args, box):
    from . import night
    try:
        old = night.disable_enablement(box.data, args.reason)
    except ValueError as e:
        raise StoreError(str(e))
    _out("無人運用の有効化を取り消しました" if old else "有効化の記録はありませんでした")
    return 0


def cmd_stop(args, box):
    box.data.mkdir(parents=True, exist_ok=True)
    with fsutil.hold(box.data, fsutil.APPEND_LOCK, timeout=fsutil.APPEND_TIMEOUT):      # 呼び出しの枠の確保と同じ短いロックの中で書く：この後に確保される呼び出しは、必ず停止の依頼を見る
        (box.data / "STOP").write_text("stop " + fsutil.iso(fsutil.utc_now()), encoding="utf-8")       # 依頼の時刻（ロックの中で取る：台帳の意図の時刻と、前後を比べられる）
    _out("停止を依頼しました。実行中なら、次の区切りで状態を保存して止まります（続きは ans resume）")
    return 0


def cmd_runs(args, box):
    from .run import CATEGORY_JA, RunStore
    rs = RunStore(box.data).all()
    if not rs:
        _out("（実行の記録はありません）")
        return 0
    cats = {}
    for r in rs:
        _out(f"{r['id']} {r['item']} 呼び出し{r.get('calls', 0)}回: " + _run_line(r))
        if r.get("outcome") == "incomplete":
            cats[r["category"]] = cats.get(r["category"], 0) + 1
    if cats:
        _out("完了できなかった理由の内訳: " + "、".join(f"{CATEGORY_JA[k]} {v}件" for k, v in sorted(cats.items())))
    return 0


def cmd_classify(args, box):
    if args.show_prompt:
        return _show_prompts(args, box, "classify")
    r = _runner(args, box)
    out = r.classify()
    if not out:
        _out("判断が必要な仕事はありません")
    for iid, n in out:
        _out(f"{iid}: 実行に必要な能力 = {n}（AI の判断です。実際に使えるかは別に確認します）")
    if out:
        _out("※すでに許可した仕事は、必要な能力が付いたため許可が外れることがあります。ans backlog で確認してください")
    return 0


def _reviser(args, box, need_ai):
    from .ai import RuleFake
    from .inbox import package_dir
    from .ledger import Ledger, load_policy
    from .review import Reviser
    policy = _policy(box)
    profile = _pick_profile(args, box, policy) if need_ai or getattr(args, "profile", None) else None
    if profile:
        ad = _real_adapter(profile)
        _preflight_or_stop(ad)
        return Reviser(box, _bl(box), Ledger(box.data), policy, ad, profile=profile, env=_env(policy))
    if getattr(args, "fake", False):
        return Reviser(box, _bl(box), Ledger(box.data), policy, RuleFake(), profile="fake", env=_env(policy))
    if need_ai:
        raise StoreError(_NO_MODE)
    return Reviser(box, _bl(box), Ledger(box.data), policy, None, profile="none", env=_env(policy))


def _vlabel(st, v):
    tags = []
    if st["current"] == v:
        tags.append("今の版")
    if st["adopted"] == v:
        tags.append("採用済み")
    return f"v{v}" + (f"（{'・'.join(tags)}）" if tags else "")


def _check_line(st, v):
    from .run import contradiction_text
    c = st["checks"].get(str(v))
    ind = (c or {}).get("independent")
    if ind is None:
        return "AI の確認: まだ（採用の前に1回だけ行います）"
    ok, clash = not ind["unmet"] and not ind["global_unmet"], contradiction_text(ind)
    return "AI の確認: " + ("問題は見つかりませんでした（AI の判定です。内容を確かめたことではありません）" if ok else "満たしていない点があります（" + "、".join(ind["unmet"] + [f"{a}/{b}" for a, b in ind["global_unmet"]]) + "）"
                            + (f"。確認 AI の応答の中で、判定が食い違っています: {clash}" if clash else ""))


def _test_lines(st, v):
    """コードの版の確認状態。4つを区別する：テスト未実施／AI夜勤によるテスト合格／不合格／人間による確認（機械的な検証ではない）。"""
    from .review import Reviser
    if v.get("files") is None:
        return []
    cs = v.get("check_state") or ("ai_pass" if v.get("tests_ok") else "ai_fail" if v.get("tests_ok") is False else "not_run")
    out = ["確認コマンド: " + {"not_run": "テスト未実施（AI夜勤は実行していません）", "ai_pass": "AI夜勤によるテスト合格（AI が提案した確認。ご依頼を満たした証明ではありません）",
                          "ai_fail": "AI夜勤によるテスト不合格（採用できません）"}[cs]]
    hc = Reviser.human_check(st, v["v"])
    out.append("人間による確認: " + ("まだ" if not hc else ("合格" if hc["result"] == "pass" else "不合格") + (f"（{hc['note']}）" if hc["note"] else "") + "　※あなたの報告の記録です。AI夜勤が機械的に検証した結果ではありません"))
    for c in v.get("proposed_checks") or []:
        out.append("  確認コマンドの提案（対象プロジェクトの既存の環境で、あなたが実行）: " + c)
    ex = [e for e in st.get("exports", []) if e["version"] == v["v"]]
    out.append("取り出し: " + (f"{ex[-1]['dest']}（ans export {v['item']} --check で版との同一性を確かめられます）" if ex else f"まだ（ans export {v['item']} <フォルダ>）"))
    return out


def cmd_confirm(args, box):
    from .delegate import is_delegation_id
    if is_delegation_id(args.id):
        return _dl_confirm(args, box)
    rec = _reviser(args, box, False).confirm(bl_id(box, args.id), args.result, " ".join(args.note), args.version, args.dest, args.evidence)
    _out(f"v{rec['version']} への、人間による確認（{'合格' if rec['result'] == 'pass' else '不合格'}）を記録しました。AI夜勤が機械的に検証した結果としては扱いません")
    ex = rec["export"]
    _out("  取り出したファイル: " + {"identical": f"版と同一であることを確かめました（{ex.get('dest')}）", "different": "版と異なります（不合格として記録）", "none": "取り出しの記録なし（版との同一性は確かめていません）"}[ex["state"]])
    if rec.get("evidence"):
        _out(f"  実行結果のファイル: {rec['evidence']['name']}（指紋 {rec['evidence']['sha256'][:12]}…、{rec['evidence']['bytes']} バイト）を記録しました")
    return 0


def cmd_export(args, box):
    rv = _reviser(args, box, False)
    iid = bl_id(box, args.id)
    if args.check:
        dests = [args.dest] if args.dest else rv.export_dests(iid, args.version)       # 場所を省くと、その版を取り出したすべての場所
        if not dests:
            raise StoreError("この版は、まだ取り出していません（ans export）")
        rc = 0
        for d in dests:
            r = rv.verify_export(iid, d, args.version)
            if r["ok"]:
                _out(f"v{r['version']} と同一です（{r['dest']}）")
            else:
                rc = 1
                _out(f"v{r['version']} と異なります（{r['dest']}）: " + "、".join([f"{m}（ない）" for m in r["missing"]] + [f"{m}（内容が違う）" for m in r["modified"]]))
        return rc
    if not args.dest:
        raise StoreError("取り出し先を指定してください: ans export <仕事> <フォルダ>")
    r = rv.export(iid, args.dest, args.version)
    for k, lab in (("new", "取り出した"), ("same", "すでに同じ内容（そのまま）")):
        for f in r[k]:
            _out(f"  {lab}: {f}")
    if r["new"]:
        _out(f"v{r['version']} を {r['dest']} に取り出しました（AI夜勤は実行しません。既存のファイルは上書きしていません）")
    else:
        _out(f"v{r['version']} は、{r['dest']} にすでに同じ内容で入っています（何も書いていません）")
    _out(f"実行は、あなたが対象プロジェクトの既存の環境で行ってください。実行後は: ans confirm {iid} pass|fail [メモ] --evidence <結果のファイル>")
    return 0


def bl_id(box, x):
    return _bl(box).resolve_item(x)


def cmd_env_survey(args, box):
    import json as _j

    from .survey import survey
    r = survey()
    _out("環境の調査（読み取りのみ。何も変更していません）")
    for i in r["items"]:
        val = i["value"]
        s = "はい" if val is True else "いいえ" if val is False else "未確認" if val is None else (", ".join(val) if isinstance(val, list) else str(val))
        _out(f"  {i['label']}: {s}" + (f"（{i['detail']}）" if i["detail"] else ""))
    _out("実行方式の見込み（有効にするには、その環境での能力の確認と承認が要ります）")
    for c in r["candidates"]:
        _out(f"  {c['mode']}: {c['outlook']} — {c['reason']}")
    _out("前提: " + r["assumed"])
    fsutil.write_bytes_atomic(box.data / "env_survey.json", _j.dumps(r, ensure_ascii=False, indent=1).encode("utf-8"))
    return 0


def cmd_result(args, box):
    from .review import Versions, split_doc
    bl = _bl(box)
    iid = bl.resolve_item(args.id)
    it = bl.get_item(iid)
    if it.get("delegation"):
        _out(f"{iid}: 外部AIへの委託（{it['delegation']}）で採用されています。外部の成果物は、ans delegation {it['delegation']} で確認します")
        return 0
    vs = Versions(box.data)
    st = vs.ensure(it)
    if not st:
        _out(f"{iid}: 確認できる成果物はまだありません（実行して確認できた仕事だけが対象です）")
        return 0
    v = vs.get(iid, args.version or st["current"])
    _out(f"{iid} {it['title']} — {_vlabel(st, v['v'])}")
    _out(_check_line(st, v["v"]))
    for ln in _test_lines(st, v):
        _out(ln)
    _out("")
    for i, (t, _) in enumerate(split_doc(v["text"]), 1):
        _out(f"[P{i}] {t}")
    _out("")
    _out(f"直したい点は、ふだんの言葉で: ans revise {iid} \"…\"（段落番号 P1… で示すと確実です）。よければ: ans adopt {iid}")
    return 0


class _read_lock:
    """朝の確認用。ロックが取れれば通常どおり。夜勤の実行中で取れなければ、書き込まない読み取り専用で続ける（待たずに失敗しない）。"""

    def __init__(self, box):
        self.box, self.lock, self.readonly = box, fsutil.Lock(box.data), False

    def __enter__(self):
        try:
            self.lock.acquire(timeout=0.3)
        except StoreError:
            self.readonly = True
        return self

    def __exit__(self, *a):
        if not self.readonly:
            self.lock.release()


def cmd_review(args, box):
    from .review import Versions
    with _read_lock(box) as rl:
        return _review(box, rl.readonly)


def _review(box, readonly):
    from .review import Versions
    bl = _bl(box)
    vs = Versions(box.data)
    n = 0
    if readonly:
        _out("（夜勤が実行中のため、読み取り専用で表示しています。版の取り込みはしていません）")
    for it in bl.items():
        if it["state"] not in ("accepted", "in_review", "adopted") or it.get("delegation"):
            continue        # 外部AIへの委託で採用した仕事は、ans delegations で扱う
        st = vs.state(it["id"]) if readonly else vs.ensure(it)
        if not st:
            if readonly:
                n += 1
                _out(f"{it['id']} {it['title']} — 確認待ち（版は未取り込み。夜勤の終了後に ans result {it['id']}）")
            continue
        n += 1
        mark = "採用済み" if st["adopted"] == st["current"] else ("要確認（人の確認が必須）" if it["state"] == "in_review" else "確認待ち")
        _out(f"{it['id']} {it['title']} — {mark}、{_vlabel(st, st['current'])}。ans result {it['id']}")
    if not n:
        _out("確認する成果物はありません")
    return 0


def cmd_morning(args, box):
    with _read_lock(box) as rl:
        return _morning(box, rl.readonly, args.hours)


def _morning(box, readonly, hours=24):
    from . import night
    from .inbox import package_dir
    from .ledger import load_policy
    from .review import Versions
    bl = _bl(box)
    vs = Versions(box.data)
    items = bl.items()
    waiting = [i for i in items if i["state"] in ("accepted", "in_review") and ((vs.state(i["id"]) or True) if readonly else vs.ensure(i))]
    held = [i for i in items if i["state"] == "held"]
    asks = bl.decisions("open")
    _out("おはようございます。")
    for line in night.build_report(box.data, load_policy(package_dir()), hours=hours):      # AI は使わない。台帳・実行の記録・夜の記録から作る
        _out(line)
    if readonly:
        _out("（夜勤が実行中のため、読み取り専用で表示しています）")
    if waiting:
        _out(f"■ 確認してほしい成果物 {len(waiting)} 件")
        for i in waiting:
            _out(f"  {i['id']} {i['title']}  → ans result {i['id']}")
    if held:
        _out(f"■ 止まっている仕事 {len(held)} 件")
        for i in held:
            h = i.get("hold") or {}
            _out(f"  {i['id']} {i['title']}: {h.get('reason') or h.get('kind') or ''}")
    if asks:
        _out(f"■ お答え待ちの質問 {len(asks)} 件 → ans questions")
    if not (waiting or held or asks):
        _out("今、確認が必要なものはありません")
    return 0


def cmd_revise(args, box):
    from .ledger import BudgetStop
    bl = _bl(box)
    iid = bl.resolve_item(args.id)
    texts = [t for t in args.text if t.strip()]
    rv = _reviser(args, box, not args.show_prompt)
    if args.show_prompt:
        p = rv.prompt_for(iid, texts or ["（指示）"])
        _out(f"=== 送信する内容（{len(p)} 文字）。AI は呼んでいません ===")
        _out(p)
        return 0
    try:
        rec = rv.revise(iid, texts)
    except BudgetStop as b:
        _out(f"停止しました（{b.reason}）。何も変更していません")
        return 1
    for m in rec.get("messages", []):
        _out(m)
    if rec["status"] == "applied":
        for c in rec["changes"]:
            _out({"replace": "・直した", "delete": "・削除した", "insert_after": "・足した", "modify": "・直した", "add": "・追加した", "remove": "・削除した"}[c["op"]] + f"（{c.get('para') or c.get('path')}）")
            if c["before"]:
                _out("    前: " + c["before"])
            if c["after"]:
                _out("    後: " + c["after"])
        _out(f"修正 {rec['id']} として記録しました（v{rec['version_from']} → v{rec['version_to']}）。違っていたら ans revert {iid} で戻せます。よければ ans adopt {iid}")
        return 0
    if rec["status"] == "failed":
        _out("直せませんでした（何も変更していません）: " + rec["why"])
        return 1
    _out("成果物は変更していません")
    return 0


def cmd_revert(args, box):
    bl = _bl(box)
    iid = bl.resolve_item(args.id)
    rec = _reviser(args, box, False).revert(iid)
    _out(f"修正 {rec['id']} を元に戻しました（v{rec['version_from']} に戻りました）")
    return 0


def cmd_adopt(args, box):
    from .delegate import is_delegation_id
    if is_delegation_id(args.id):
        return _dl_adopt(args, box)
    from .ledger import BudgetStop
    from .run import contradiction_text
    bl = _bl(box)
    iid = bl.resolve_item(args.id)
    rv = _reviser(args, box, False)
    try:
        out = rv.adopt(iid, anyway=args.anyway)
    except BudgetStop as b:
        _out(f"停止しました（{b.reason}）。採用していません（AI の確認ができないときは、採用できません）")
        return 1
    ind = out["ind"]
    if not out["adopted"]:
        _out(f"AI の確認で、満たしていない点が見つかりました（採用していません）: " + "、".join(ind["unmet"] + [f"{a}/{b}" for a, b in ind["global_unmet"]]))
        clash = contradiction_text(ind)
        if clash:
            _out("確認 AI の応答の中で判定が食い違っているため、合格として扱っていません: " + clash)
        _out(f"直すなら ans revise {iid} \"…\"。内容を読んで、それでも採用するなら ans adopt {iid} --anyway（AI の評価と、あなたが採用したことを両方記録します）")
        return 1
    _out(f"v{out['version']} を正式に採用しました" + ("（AI の評価は不合格でしたが、あなたの判断で採用。両方を記録しました）" if out["overridden"] else ""))
    return 0


# ---------------------------------------------------------------- 外部AIへの委託と成果物の取り込み（AI は使わない）
def _dl(box):
    from .delegate import Delegations
    return Delegations(box.data)


def cmd_delegate(args, box):
    from .permits import active_criteria, content_hash
    dl = _dl(box)
    bl = _bl(box)
    iid = bl.resolve_item(args.id)
    for m in dl.reconcile():
        _out(m)
    it, target, note = dl.preview(iid, args.to, args.note or "")
    if args.expect and args.expect != content_hash(it):
        raise StoreError("確認画面で見せた仕事の内容と、いまの内容が違うため、委託していません。もう一度、指示してください")
    if args.past:
        if not args.request:
            raise StoreError("事後の取り込みには、当時の依頼書のファイルを --request で指定してください")
        _out(f"過去に人間が仲介して外部AIへ委託した仕事を、事後に記録します: {iid} {it['title']}（委託先: {target}）")
        _out("  ・委託の承認は記録しません（当時の承認は AI夜勤に記録されていないため。日時も作りません）")
        _out("  ・これは記録です。仕事の状態は変わりません。AI夜勤は何も実行しません")
        if not _yes_or_ask(args, "この内容で記録しますか？"):
            return 1
        rec = dl.record_past(iid, target, args.request, args.when or "", note)
        _out(f"記録しました: {rec['id']}。結果の取り込みは ans receive {rec['id']} --report ... --commit ... --repo ...")
        return 0
    if args.request or args.when:
        raise StoreError("--request・--when は、事後の取り込み（--past）のときだけ使います")
    _out(f"外部AIへ委託しようとしている仕事: {iid} {it['title']}")
    _out(f"  委託先（あなたが選んだ名前）: {target}。AI夜勤は、外部AIを起動しません。依頼書を、あなたが渡します")
    _out("  完了の条件: " + " / ".join(f"{c['id']}. {c['text'][:36]}" for c in active_criteria(it)))
    _out("  依頼書には、仕事の目的・完了の条件・原文の断片が入ります。外部へ渡す前に、内容を確認してください")
    _out("  これは「外部AIへの委託の承認」です。AI夜勤が AI で実行する許可（ans allow）ではありません。委託中は、AI夜勤では実行しません")
    if not _yes_or_ask(args, "この内容で委託を承認しますか？"):
        return 1
    rec, text = dl.delegate(iid, target, note, out=args.out)
    _out(f"承認を記録しました: {rec['id']}（依頼書の保存先: {rec['request']['path']}）")
    if args.out:
        _out(f"依頼書を出力しました: {args.out}")
    else:
        _out("---- 依頼書（ここから）----")
        _out(text)
        _out("---- 依頼書（ここまで）----")
    _out(f"結果が返ったら: ans receive {rec['id']} --report <報告書> [--test-log <試験記録>] [--artifact <ファイル>] [--commit <ID> --repo <場所>]")
    return 0


def cmd_receive(args, box):
    dl = _dl(box)
    for m in dl.reconcile():
        _out(m)
    rec, sub, new = dl.receive(args.id, args.report, args.test_log or [], args.artifact or [], args.repo or "", args.commit or "",
                               args.note or "", args.unmarked, expect=args.expect)
    if not new:
        _out(f"同じ結果が、すでに取り込まれています（取り込み {sub['n']}）。何も変更していません")
        return 0
    _out(f"取り込みました: {rec['id']} 取り込み {sub['n']}（ファイル {len(sub['files'])} 件。全体の機密検査・指紋の記録まで。実行・マージはしていません）")
    _out("  これは外部AIの自己申告です。仕事は、実行済みにも検証済みにも採用済みにもなっていません")
    if sub["n"] > 1:
        _out("  新しい取り込みに置き換わりました。完了条件の確認は、最新の取り込みについて、もう一度記録してください")
    it = dl.bl.get_item(rec["item"])
    from .permits import content_hash
    if content_hash(it) != rec["item_hash"]:
        _out("  【注意】依頼のあとで、仕事の内容が変わっています。取り込みは記録しましたが、このままでは採用できません")
    from .delegate import triage_lines
    tri = dl.triage(rec)
    if tri["overall"]:
        _out("  【警告】報告と証跡に、食い違い・人間の判断が要る点があります。まとめての合格はできません（条件を 1 つずつ確かめてください）")
    for ln in triage_lines(tri):
        _out("  " + ln)
    _out(f"次は、完了の条件ごとの確認: ans confirm {rec['id']} pass --criterion C1 …（まとめて: --all）。内容は ans delegation {rec['id']}")
    return 0


def _dl_confirm(args, box):
    if args.version or args.dest or args.evidence:
        raise StoreError("委託の確認には、--version・--dest・--evidence は使えません")
    if bool(args.criterion) == bool(args.all):
        raise StoreError("確認する完了の条件を、--criterion C1（複数可）または --all で指定してください")
    dl = _dl(box)
    for m in dl.reconcile():
        _out(m)
    rec, ids = dl.confirm(args.id, args.result, args.criterion, " ".join(args.note or []), expect=args.expect,
                          mode="bulk" if (args.all or args.bulk) else "individual")
    _out(f"記録しました（人間の確認。AI夜勤の機械的な検証ではありません）: {', '.join(ids)} = {'合格' if args.result == 'pass' else '不合格'}")
    left = [k for k, v in dl.check_state(rec).items() if v != "pass"]
    _out("すべての完了の条件が合格です。採用は ans adopt " + rec["id"] if not left else "合格していない条件: " + ", ".join(left))
    return 0


def _dl_adopt(args, box):
    dl = _dl(box)
    for m in dl.reconcile():
        _out(m)
    rec = dl.adopt(args.id, expect=args.expect)
    _out(f"採用しました: {rec['id']}。仕事 {rec['item']} を採用済みにしました（外部AIの報告ではなく、あなたの完了条件ごとの確認に基づきます）")
    return 0


def cmd_reject(args, box):
    dl = _dl(box)
    rec = dl.reject(args.id, args.reason or "")
    _out(f"却下しました: {rec['id']}（記録は残ります。仕事 {rec['item']} の状態は変えていません）")
    return 0


def cmd_delegations(args, box):
    from .delegate import summary_line
    with _read_lock(box) as rl:
        dl = _dl(box)
        if not rl.readonly:
            for m in dl.reconcile():
                _out(m)
        rows = dl.all()
        if not rows:
            _out("（外部AIへの委託はありません）")
        for r in rows:
            _out(summary_line(dl, r) + ("  【不整合】" if dl.consistency(r) else ""))
    return 0


def cmd_delegation(args, box):
    from .delegate import detail_lines
    with _read_lock(box) as rl:
        dl = _dl(box)
        if not rl.readonly:
            for m in dl.reconcile():
                _out(m)
        for ln in detail_lines(dl, dl.get(args.id)):
            _out(ln)
    return 0


def cmd_revoke(args, box):
    from .permits import Permits
    bl = _bl(box)
    iid = bl.resolve_item(args.id)
    _out("許可を取り消しました" if Permits(box.data).revoke(iid) else "この仕事は許可されていません")
    return 0


def cmd_move(args, box):
    bl = _bl(box)
    iid = bl.resolve_item(args.id)
    if args.before:
        bl.move(iid, "before", bl.resolve_item(args.before))
    elif args.after:
        bl.move(iid, "after", bl.resolve_item(args.after))
    else:
        bl.move(iid, "bottom" if args.bottom else "top")
    _out("並び順を変更しました")
    return 0


def cmd_cancel(args, box):
    bl = _bl(box)
    bl.cancel(bl.resolve_item(args.id), args.reason or "")
    _out("取り消しました（記録は残っています）")
    return 0


def cmd_questions(args, box):
    bl = _bl(box)
    ds = bl.decisions("open")
    if not ds:
        _out("ご回答待ちの質問はありません")
    for d in ds:
        _out(f"{d['id']}（{d['item']}）{d['text']}")
    if ds:
        _out("回答: ans answer D001 \"回答\"")
    return 0


def cmd_answer(args, box):
    _bl(box).answer(args.id, " ".join(args.text))
    _out("回答を記録しました")
    return 0


def cmd_release(args, box):
    eid = box.resolve(args.id)
    rel = box.data / "holds" / "released"
    rel.mkdir(parents=True, exist_ok=True)
    fsutil.write_bytes_atomic(rel / eid, b"released by human\n")
    fsutil.append_event(box.data, "send_released", id=eid)
    _out(f"外部の AI へ送ってよいと記録しました: {eid}")
    return 0


def _yes_or_ask(args, question):
    """確認は1回だけ。--yes は明示した非対話の確認。端末がなく --yes も無ければ、何も変えずに止める。"""
    if args.yes:
        return True
    if not sys.stdin.isatty():
        raise StoreError("非対話では確認できません。内容を確認のうえ --yes を付けて実行してください（何も変更していません）")
    try:
        ans = input(question + " [y/N]: ")
    except EOFError:
        raise StoreError("確認の入力を受け取れませんでした。何も変更していません（--yes で明示できます）")
    if ans.strip().lower() not in ("y", "yes"):
        _out("変更しませんでした")
        return False
    return True


def _policy_and_keys(box):
    from . import settings
    from .inbox import package_dir
    from .ledger import read_policy_file
    pol, keys = read_policy_file(package_dir())
    settings.apply(pol, keys, box.data)
    return pol, keys


def cmd_start(args, box):
    """実 AI を使い始める同意を記録する（AI は呼ばない）。上限を見せて確認する。繰り返しても上限は増えない。"""
    from . import settings
    from .ledger import Ledger
    led = Ledger(box.data)
    if args.off:
        c, did = settings.revoke(box.data)
        _out("同意を撤回しました。--profile を省略した実 AI の実行はできません" if did else "有効な同意はありません")
        _out("※方針ファイルや --profile の明示による従来の手動の利用は、別の仕組みとして残ります（ans status で確認）")
        return 0
    c = settings.read(box.data)
    if args.add:
        if c is None:
            raise StoreError("同意の記録がありません。先に ans start を実行してください")
        if args.add <= 0:
            raise StoreError("追加する回数は 1 以上にしてください")
        _out(f"現在の利用: {c['profile']} 累計 {led.count_profile(c['profile'])} 回 ／ 上限 {c['cap']} 回。{args.add} 回を追加し、上限を {c['cap'] + args.add} 回にします")
        _out("  " + settings.NOTE)
        if not _yes_or_ask(args, "上限を増やしますか？"):
            return 1
        c = settings.add_cap(box.data, args.add)
        _out(f"上限を {c['cap']} 回にしました")
        return 0
    if c is None or not c["active"]:
        base = led.count_profile(settings.DEFAULT_PROFILE) if c is None else c["base_calls"]
        cap = base + settings.DEFAULT_ADD if c is None else c["cap"]
        pol, _ = _policy_and_keys(box)
        _out(f"実 AI（{settings.DEFAULT_PROFILE}）を使い始めます。AI はここでは呼びません。")
        _out(f"  今の累計 {base} 回。累計の上限は {cap} 回です（同意時点から追加 {cap - base} 回。暫定の初期値）")
        for ln in settings.limits_lines(pol, led, box.data)[1:]:
            _out("  " + ln)
        _out("  " + settings.NOTE)
        _out("  ※仕事の実行は、仕事ごとに ans allow で別に許可します。無人運用はこの同意では有効になりません")
        if not _yes_or_ask(args, "実 AI を使い始めることに同意しますか？"):
            return 1
        c, did = settings.grant(box.data, base)
        _out("同意を記録しました" if did == "created" else "同意を再開しました（上限は増えていません）")
    else:
        _out("すでに同意済みです（上限は増えません。増やすときは ans start --add 回数）")
    pol, keys = _policy_and_keys(box)
    for ln in settings.status_lines(pol, keys, led, box.data):
        _out(ln)
    return 0


def cmd_status(args, box):
    """実 AI の利用の同意と、効いている上限・使用量を示す（AI は呼ばない）。"""
    from . import settings
    from .ledger import Ledger
    pol, keys = _policy_and_keys(box)
    for ln in settings.status_lines(pol, keys, Ledger(box.data), box.data):
        _out(ln)
    return 0


def cmd_talk(args, box):
    """普段の言葉で操作する対話画面（T009）。対話の処理は dialogue.Engine。ここは入出力だけ（確認は、画面で人間が答える）。"""
    from . import dialogue
    from .ledger import Ledger
    policy = _policy(box)
    interp, why = None, ""
    profile = _pick_profile(args, box, policy)
    if profile:
        try:
            ad = _real_adapter(profile)
            _preflight_or_stop(ad)
            interp = dialogue.Interpreter(box, _bl(box), Ledger(box.data), policy, ad, profile=profile)
        except StoreError as e:
            why = str(e)
    else:
        why = "実 AI を使う同意がありません（ans start）"
    eng = dialogue.Engine(box.data, dialogue.run_cli, lambda: _policy(box), interp)
    _out("AI夜勤の対話です。普段の言葉で話しかけてください（終了：終了）。許可や実行の前には、必ず確認します。")
    if not interp:
        _out(f"※AI を使った解釈は使えません（{why}）。定型の言い方（状況／一覧／T001を許可して実行／T002を先に／登録: 内容）は使えます。")
    tty = sys.stdin.isatty()
    while True:
        try:
            text = input("> ")
        except (EOFError, KeyboardInterrupt):
            _out("")
            break
        if text.strip() in ("終了", "exit", "quit", "q"):
            break
        rep = eng.handle(text)
        while True:
            if rep.text:
                _out(rep.text)
            if not rep.confirm:
                break
            for ln in rep.confirm.lines:
                _out(ln)
            if not tty:
                _out("非対話の入力では確認できません。実行しませんでした。")
                rep = eng.answer_confirm(rep.confirm.token, False)
                continue
            try:
                ans = input("この内容でよければ y を入力（それ以外は実行しません）: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                ans = ""
            rep = eng.answer_confirm(rep.confirm.token, ans in ("y", "yes"))
    return 0


def cmd_ledger(args, box):
    from .ledger import Ledger
    s = Ledger(box.data).summary()
    _out(f"AI 呼び出し: {s['calls']} 回（結果が未記録: {s['unfinished']}）  プロファイル別: {s['by_profile']}")
    return 0


def build():
    ap = argparse.ArgumentParser(prog="ans", description="AI夜勤：思いついた要望をそのまま登録する（S1）")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("add", help="登録する（引数・標準入力・--file）")
    p.add_argument("text", nargs="*")
    p.add_argument("--file", "-f")
    p.add_argument("--tag", "-t", action="append")
    p = sub.add_parser("list", help="一覧")
    p.add_argument("--all", action="store_true", help="削除済みも表示")
    p.add_argument("-n", "--limit", type=int)
    p = sub.add_parser("show", help="1件を表示")
    p.add_argument("id")
    p.add_argument("--raw", action="store_true", help="本文だけをそのまま出力")
    sub.add_parser("import", help="data/drop/ に置いたファイルを取り込む")
    p = sub.add_parser("amend", help="人間による訂正（前の版は残す）")
    p.add_argument("id")
    p.add_argument("text", nargs="*")
    p.add_argument("--file", "-f")
    p.add_argument("--reason")
    p = sub.add_parser("redact", help="機密などの部分を消す（前の版は残さない）")
    p.add_argument("id")
    p.add_argument("--match", "-m", action="append", required=True, help="消す文字列（複数可）")
    p.add_argument("--reason")
    p = sub.add_parser("delete", help="本文を削除（墓標だけ残す）")
    p.add_argument("id")
    p.add_argument("--reason")
    sub.add_parser("doctor", help="異常終了からの復元と整合性の検査")
    p = sub.add_parser("init", help="データの場所を作り、.git/info/exclude に除外を追記する")
    p.add_argument("--repo", help="Git リポジトリ（省略時はデータの場所から探す）")
    sub.add_parser("version")
    p = sub.add_parser("plan", help="未整理の原文を、バックログの仕事に整理する（平面バックログ分解）")
    p.add_argument("--fake", action="store_true", help="試験用の簡易 Fake（実 AI は未接続）")
    p.add_argument("--profile", help="実 AI のプロファイル（例：haiku）")
    p.add_argument("--show-prompt", action="store_true", help="AI を呼ばず、送る内容をそのまま表示する")
    p.add_argument("--protect", nargs="*", metavar="T番号", help="変えない既存の仕事（統合先にしない）")
    p = sub.add_parser("backlog", help="バックログの一覧（優先順）")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("item", help="仕事の詳細と原文の対応")
    p.add_argument("id")
    p = sub.add_parser("move", help="優先順を変える")
    p.add_argument("id")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--top", action="store_true")
    g.add_argument("--bottom", action="store_true")
    g.add_argument("--before")
    g.add_argument("--after")
    p = sub.add_parser("cancel", help="仕事を取り消す")
    p.add_argument("id")
    p.add_argument("--reason")
    sub.add_parser("questions", help="ご回答待ちの質問")
    p = sub.add_parser("answer", help="質問に答える")
    p.add_argument("id")
    p.add_argument("text", nargs="+")
    p = sub.add_parser("release", help="送信保留（機密の疑い）の原文を、外部へ送ってよいと記録する")
    p.add_argument("id")
    sub.add_parser("ledger", help="AI 呼び出しの記録の要約")
    p = sub.add_parser("fix", help="ふだんの言葉でバックログを直す（例：ans fix T002 これは必要ない）")
    p.add_argument("text", nargs="+")
    p.add_argument("--profile")
    p.add_argument("--fake", action="store_true")
    p.add_argument("--show-prompt", action="store_true", help="AI を呼ばず、送る内容をそのまま表示する")
    p = sub.add_parser("undo", help="直近の修正を元に戻す")
    p.add_argument("id", nargs="?")
    p = sub.add_parser("allow", help="仕事の実行を許可する")
    p.add_argument("ids", nargs="*")
    p.add_argument("--all", action="store_true", help="許可できる仕事をすべて")
    p.add_argument("--note")
    p.add_argument("--review", action="store_true", help="この仕事は、実行後に人間のレビューを必須にする（R2。許可と同時に指定する）")
    p.add_argument("--night", action="store_true", help="夜勤（人間がいない間の実行）も許可する。通常の許可から自動では広がらない")
    p.add_argument("--yes", action="store_true", help="確認に答えずに許可する（非対話の明示。既定では確認が要る）")
    p.add_argument("--brief", action="store_true", help="確認前の内容の表示を省く（対話エンジンが示し済みのとき。結果・警告は省かない）")
    p.add_argument("--expect", action="append", metavar="T番号=内容ハッシュ", help="確認した内容の指紋。許可の直前（ロックの中）に照合し、違えばその仕事を許可しない")
    p = sub.add_parser("start", help="実 AI を使い始める同意を記録する（上限を確認。AI は呼ばない）")
    p.add_argument("--off", action="store_true", help="同意を撤回する")
    p.add_argument("--add", type=int, help="累計の上限を、この回数だけ増やす（利用状況を見て明示的に承認する）")
    p.add_argument("--yes", action="store_true", help="確認に答えずに進める（非対話の明示）")
    sub.add_parser("status", help="同意の状態と、効いている上限・使用量（AI は呼ばない）")
    p = sub.add_parser("talk", help="普段の言葉で操作する対話画面（許可・実行の前に確認します）")
    p.add_argument("--profile", help="実 AI のプロファイル（省略時は ans start の同意に従う）")
    p = sub.add_parser("revoke", help="実行の許可を取り消す")
    p.add_argument("id")
    p = sub.add_parser("run", help="実行を許可した仕事を実行する")
    p.add_argument("ids", nargs="*")
    p.add_argument("--brief", action="store_true", help="実行前の上限の表示を省く（対話エンジンが確認の前に示し済みのとき）")
    p.add_argument("--show-prompt", action="store_true", help="AI を呼ばず、送る内容をそのまま表示する")
    p.add_argument("--profile")
    p.add_argument("--fake", action="store_true")
    p.add_argument("--reference", help="確認済みの事実を書いたファイル（参考情報として実行に渡す。利用者の原文ではない）")
    p = sub.add_parser("night", help="夜勤の 1 回分（外部スケジューラから何度起動しても安全。今は --attended のみ）")
    p.add_argument("--attended", action="store_true", help="人間が見ている間の実行")
    p.add_argument("--until", help="HH:MM。この時刻までに終える")
    p.add_argument("--profile")
    p.add_argument("--fake", action="store_true")
    p.add_argument("--reference")
    p.add_argument("--status", action="store_true", help="HALT・次に開始できる時刻などを表示（AI は呼ばない）")
    p.add_argument("--halt", metavar="理由", help="HALT にする（解除するまで夜勤は何もしない）")
    p.add_argument("--clear-halt", metavar="理由", nargs="?", const="", help="原因を確認した後に HALT と停止の依頼を解除する（理由は必須）")
    p.add_argument("--regrant-first-call", action="store_true", help="解除と同時に、初回呼び出しの枠を戻す（人間が明示したときだけ）")
    p = sub.add_parser("enable-unattended", help="無人運用を有効にする（対話の端末のみ。HD-3 の判断の記録が前提。上限と期限を明示する）")
    p.add_argument("--profile", required=True)
    p.add_argument("--days", type=float, default=30, help="有効期限（日。既定 30）")
    p.add_argument("--window", action="append", metavar="HH:MM-HH:MM", help="無人で動いてよい時間帯（複数可。省略は終日）")
    p.add_argument("--max-calls-per-week", type=float, required=True)
    p.add_argument("--own-week-share", type=float, required=True, help="AI夜勤自身の週間消費（推定）の上限")
    p.add_argument("--own-session-share", type=float, required=True, help="直近の一定時間の自身の消費（推定）の上限（G5）")
    p.add_argument("--session-hours", type=float, default=12, help="G5 の集計期間（時間。既定 12）。短くすると上限の緩和と同じなので、変えるには再有効化が要る")
    p.add_argument("--week-ceiling", type=float, required=True, help="週間枠の使用割合の上限（普段使い用の枠を残す）")
    p.add_argument("--five-hour-stop-at", type=float, required=True)
    p.add_argument("--allow-first-call", action="store_true", help="信号が不明なときの、実際の仕事の呼び出しを、起動ごとに最大 1 回認める（J8 の拡張。条件を満たせば次の起動でも枠が戻る。既定は認めない）")
    p.add_argument("--overage-checked", action="store_true", help="アカウント側で追加利用（従量課金）が無効であることを確認した")
    p.add_argument("--note")
    p = sub.add_parser("disable-unattended", help="無人運用の有効化を取り消す")
    p.add_argument("reason")
    p = sub.add_parser("resume", help="途中で止まった実行を続ける")
    p.add_argument("--reference")
    p.add_argument("--profile")
    p.add_argument("--fake", action="store_true")
    sub.add_parser("stop", help="実行中の実行を、次の区切りで止める")
    p = sub.add_parser("parallel", help="最大同時実行数の表示と設定（既定 1。AI は呼ばない）")
    p.add_argument("n", nargs="?", type=int, help="最大同時実行数（省略すると、今の設定を表示）")
    p.add_argument("--yes", action="store_true", help="確認に答えずに進める（非対話の明示）")
    p = sub.add_parser("run-worker", help=argparse.SUPPRESS)      # 内部用（ans run・ans resume が起動する）
    p.add_argument("id")
    p.add_argument("--batch", required=True)
    sub.add_parser("runs", help="実行の記録と、完了できなかった理由の内訳")
    p = sub.add_parser("classify", help="仕事に必要な能力を AI に判断させる（利用者は指定しない）")
    p.add_argument("--show-prompt", action="store_true", help="AI を呼ばず、送る内容をそのまま表示する")
    p.add_argument("--profile")
    p.add_argument("--fake", action="store_true")
    p = sub.add_parser("result", help="成果物を読む（段落番号つき）")
    p.add_argument("id")
    p.add_argument("--version", type=int)
    sub.add_parser("review", help="確認する成果物の一覧")
    p = sub.add_parser("morning", help="朝の確認：夜の記録（実行・呼び出し・利用枠・停止理由）・成果物・止まっている仕事・質問")
    p.add_argument("--hours", type=float, default=24, help="夜の記録で振り返る時間（既定 24）")
    p = sub.add_parser("revise", help="成果物の直したい点を、ふだんの言葉で伝える（複数可。1回の AI 呼び出しで処理）")
    p.add_argument("id")
    p.add_argument("text", nargs="*")
    p.add_argument("--show-prompt", action="store_true", help="AI を呼ばず、送る内容をそのまま表示する")
    p.add_argument("--profile")
    p.add_argument("--fake", action="store_true")
    p = sub.add_parser("revert", help="直前の修正を元に戻す")
    p.add_argument("id")
    p = sub.add_parser("adopt", help="成果物を正式に採用する（人間の判断）")
    p.add_argument("id")
    p.add_argument("--anyway", action="store_true", help="AI の内容評価が不合格でも、自分の判断で採用する（安全条件・必須検査・権限は迂回できません）")
    p.add_argument("--expect", help="（委託 DL… ）確認画面で見せた内容の指紋。いまの内容と違えば採用しない（対話用）")
    p.add_argument("--profile")
    p.add_argument("--fake", action="store_true")
    p = sub.add_parser("confirm", help="コードの成果物を、対象プロジェクトの既存の環境で確かめた結果を記録する（人間による確認）")
    p.add_argument("id")
    p.add_argument("result", choices=["pass", "fail"])
    p.add_argument("note", nargs="*")
    p.add_argument("--version", type=int)
    p.add_argument("--dest", help="取り出した場所（省くと、その版の直近の取り出し先）。ファイルが版と同一か確かめる")
    p.add_argument("--evidence", help="実行結果のファイル（名前・指紋・冒頭を記録）")
    p.add_argument("--criterion", action="append", metavar="C1", help="（委託 DL… の確認）確認する完了の条件。複数可")
    p.add_argument("--all", action="store_true", help="（委託 DL… の確認）すべての完了の条件に同じ結果を記録する（要確認の条件があると、合格は記録できない）")
    p.add_argument("--bulk", action="store_true", help="（委託 DL… ）--criterion の条件を、まとめての答えとして記録する（対話用。要確認の条件の合格は記録できない）")
    p.add_argument("--expect", help="（委託 DL… ）確認画面で見せた内容の指紋。いまの内容と違えば記録しない（対話用）")
    p = sub.add_parser("export", help="コードの成果物の版を、指定した場所へ取り出す（実行はしない。上書きしない）")
    p.add_argument("id")
    p.add_argument("dest", nargs="?")
    p.add_argument("--version", type=int)
    p.add_argument("--check", action="store_true", help="取り出したファイルが版と同一か確かめる（dest を省くと、直近の取り出し先）")
    p.add_argument("--profile")
    p.add_argument("--fake", action="store_true")
    p = sub.add_parser("delegate", help="仕事を外部AIへ委託する（承認を記録し、依頼書を出力。AI は使わず、外部AIも起動しない）")
    p.add_argument("id")
    p.add_argument("--to", required=True, metavar="名前", help="委託先の名前（利用者が選ぶ。例：claude-code）")
    p.add_argument("--note", help="依頼書に添える追加の指示")
    p.add_argument("--out", help="依頼書の出力先（省くと画面に表示。既存のファイルは上書きしない）")
    p.add_argument("--past", action="store_true", help="過去に人間が仲介して委託した仕事を、事後に記録する（承認は記録しない）")
    p.add_argument("--request", help="（--past）当時の依頼書のファイル")
    p.add_argument("--when", help="（--past）当時の時期（人間の申告。承認の日時としては記録しない）")
    p.add_argument("--yes", action="store_true", help="確認に答えずに実行する（非対話の明示）")
    p.add_argument("--expect", help="確認画面で見せた仕事の内容指紋。いまの内容と違えば委託しない（対話用）")
    p = sub.add_parser("receive", help="外部AIの結果（報告書・試験記録・成果物の参照）を取り込む（読み取りと記録だけ。実行・マージはしない）")
    p.add_argument("id", help="委託の番号（DL001 など）")
    p.add_argument("--report", help="報告書のファイル")
    p.add_argument("--test-log", action="append", metavar="FILE", help="試験記録のファイル（複数可）")
    p.add_argument("--artifact", action="append", metavar="FILE", help="成果物のファイル（差分など。複数可）")
    p.add_argument("--commit", help="コミットID（参照情報。実在は機械検証しない）")
    p.add_argument("--repo", help="リポジトリの場所（--commit と一緒に）")
    p.add_argument("--note")
    p.add_argument("--unmarked", action="store_true", help="報告書に依頼IDがなくても、人間が対応を確かめたうえで取り込む")
    p.add_argument("--expect", help="確認画面で見せたファイルの指紋。いまの内容と違えば取り込まない（対話用）")
    p = sub.add_parser("reject", help="委託の結果を採用しない（却下。記録は残る）")
    p.add_argument("id")
    p.add_argument("--reason")
    sub.add_parser("delegations", help="外部AIへの委託の一覧")
    p = sub.add_parser("delegation", help="委託 1 件の詳細（外部AIの報告・機械の検証・人間の確認を区別して表示）")
    p.add_argument("id")
    sub.add_parser("env-survey", help="この環境で使える実行方式の素材を調べる（読み取りのみ）")
    p = sub.add_parser("ai-check", help="実 AI の疎通確認（1回・固定の入力）")
    p.add_argument("--profile", required=True)
    return ap


LOCKED = {"parallel", "run-worker", "start", "amend", "redact", "delete", "doctor", "import", "list", "plan", "move", "cancel", "answer", "release", "ai-check", "fix", "undo", "allow", "revoke", "run", "resume", "classify", "result", "revise", "revert", "adopt", "confirm", "env-survey", "export", "delegate", "receive", "reject"}      # review・morning は、夜勤の実行中でも読めるよう、自分で短く試す（_read_lock）


# ---- 実行中の仕事（実行権）があるときの扱い。仕事の実行は、AI の応答を待つ間は全体のロックを手放すので、ここで守る ----
RUNNERS = {"run", "resume"}        # 同時に実行する仕事は 1 つ（既定）。ほかの実行が進んでいる間は、始めない
EXCLUSIVE = {"parallel", "start", "amend", "redact", "delete", "import", "plan", "ai-check", "fix", "undo", "classify", "release", "env-survey", "doctor"}     # 全体を作り変える・設定を変える操作：実行中は行わない
ITEM_SCOPED = {"cancel", "answer", "allow", "result", "revise", "revert", "adopt", "confirm", "delegate", "receive", "reject"}                # 対象の仕事が実行中なら行わない（ほかの仕事には行える）
# 上のどれでもない操作（revoke・move・list・export）と、ロックを取らない操作（add・stop・一覧）は、実行中でも行える。
# 許可の取り消し（revoke）と停止（stop）は、実行側が次の区切りで従う。


def _targets(args, box):
    """操作の対象の仕事の番号。分からないときは None（安全側：実行中の仕事があれば行わない）。"""
    from .delegate import Delegations, is_delegation_id
    vals = []
    for k in ("id", "ids", "item", "items"):
        v = getattr(args, k, None)
        if isinstance(v, str):
            vals.append(v)
        elif isinstance(v, (list, tuple)):
            vals += [x for x in v if isinstance(x, str)]
    if not vals:
        return None
    out, bl = set(), _bl(box)
    for v in vals:
        try:
            if is_delegation_id(v):
                out.add(Delegations(box.data).get(v.upper())["item"])
            elif re.fullmatch(r"(?i)D\d+", v):
                out.add(next(d["item"] for d in bl.decisions() if d["id"] == v.upper()))
            else:
                out.add(bl.resolve_item(v))
        except Exception:  # noqa  （番号が見つからないなど。操作そのものが、あとで正しいエラーを出す）
            return None
    return out


def _busy_check(args, box):
    """全体のロックの中で呼ぶ。途中で終わった実行を回収して知らせ、実行中の仕事と重なる操作を断る。"""
    from . import lease
    for m in lease.recover(box.data):
        _out(m)
    busy = lease.others(box.data)
    cmd = args.cmd
    batch = lease.batch_live(box.data)
    if cmd == "run-worker":      # 実行のプロセス：自分の調整役が生きているときだけ（同じ調整役のほかの実行とは、同時に進む）
        if not batch or batch.get("id") != args.batch:
            raise StoreError("まとめた実行の調整役が見つかりません。実行していません")
        if len(lease.all_leases(box.data)) >= int(batch.get("max") or 1):      # 全体のロックの中で数える（この後の実行権の取得まで、ロックを持ったまま）
            raise StoreError("同時に実行する仕事の数が、設定の最大に達しています。実行していません")
        from . import parallel
        if parallel.conflicts({i["id"]: i for i in _bl(box).items()}, args.id, set(busy)):      # 調整役と同じ規則を、実行のプロセスの側でも確かめる
            raise StoreError(f"{args.id} は、実行中の仕事と関係があるため、同時には実行しません。実行していません")
        return
    if batch and cmd in RUNNERS and not busy:
        raise StoreError("ほかの実行が進行中です。同時に行える実行は 1 つです。終わるのを待つか、止めるなら ans stop")
    if not busy:
        return
    ids = ", ".join(sorted(busy))
    if cmd in RUNNERS:
        raise StoreError(f"ほかの仕事を実行中です（{ids}）。同時に実行する仕事は 1 つです（複数を同時に進めるのは、1 回の ans run の中だけです。ans parallel）。終わるのを待つか、止めるなら ans stop")
    if cmd in EXCLUSIVE:
        raise StoreError(f"仕事を実行中です（{ids}）。この操作は、実行が終わってから行ってください（止めるなら ans stop）")
    if cmd in ITEM_SCOPED:
        t = _targets(args, box)
        if t is None:
            raise StoreError(f"仕事を実行中です（{ids}）。対象の仕事を番号で指定するか、実行が終わってから行ってください")
        hit = sorted(t & set(busy))
        if hit:
            raise StoreError(f"{', '.join(hit)} は実行中です。この仕事への操作は、実行が終わってから行ってください（止めるなら ans stop）")


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except Exception:
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        build().print_help()
        return 0
    first = argv[0]
    if first not in COMMANDS and not first.startswith("-"):
        if len(argv) == 1 and first.isascii() and first.isalpha() and len(first) <= 12:
            print(f"不明なコマンド: {first}。登録するなら: ans add \"{first}\"", file=sys.stderr)
            return 2
        argv = ["add"] + argv  # ans "思いつき" で登録できる
    args = build().parse_args(argv)
    if args.cmd == "version":
        _out(__version__)
        return 0
    box = Inbox()
    handler = globals()["cmd_" + args.cmd.replace("-", "_")]
    try:
        if args.cmd == "add":
            return handler(args, box)  # 登録はロックを取らない（Run が動いていても妨げない）
        if args.cmd == "init":
            return handler(args, box)
        box.ensure()
        box.data.mkdir(parents=True, exist_ok=True)
        if args.cmd in LOCKED:
            with fsutil.hold(box.data):
                _busy_check(args, box)
                return handler(args, box)
        return handler(args, box)
    except StoreError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"エラー: ファイルが見つかりません: {e.filename}", file=sys.stderr)
        return 2
