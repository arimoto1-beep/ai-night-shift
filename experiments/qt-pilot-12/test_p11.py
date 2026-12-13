"""QT-P11 の runner の試験（模擬モデル。モデルの呼び出し0）。python -B -m pytest test_p11.py"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import filemethod as fm  # noqa: E402
import k1  # noqa: E402
import run  # noqa: E402

P09 = Path(__file__).resolve().parent.parent / "qt-pilot-09"


def no_tests(files, targets):
    return {"report": {"passed": 1, "failed": 0, "tests": [], "collect_errors": []}}


P10 = Path(__file__).resolve().parent.parent / "qt-pilot-10"


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rules_only_add_to_p10():
    """規則の文面は、QT-P10 の行をすべて同じ順で残し、行を加えただけ（QT-P11 の修正）。"""
    sys.path.insert(0, str(P10))
    old = _load("fm10", P10 / "filemethod.py").rule_files()
    new = fm.rule_files()
    assert set(new) == set(old)
    for k in new:
        it = iter(new[k].split("\n"))
        assert all(line in it for line in old[k].split("\n")), k
    added = {k: len(new[k].split("\n")) - len(old[k].split("\n")) for k in new}
    assert added == {"rules/common.md": 0, "rules/execute.md": 0, "rules/decide.md": 4, "rules/fix.md": 2,
                     "rules/integrate.md": 1, "rules/verify.md": 2}, added


def test_allowed_folder_exclusion():
    a = fm.Allowed(prefixes=["deliverable/"], exclude=["deliverable/kakeibo/", "deliverable/README.md"])
    assert a("deliverable/docs/x.md") and not a("deliverable/kakeibo/cli.py") and not a("deliverable/README.md")
    allow, deny = a.rules()
    assert "Edit(//work/deliverable/kakeibo/**)" in deny and "Edit(//work/deliverable/README.md)" in deny


def test_sf_plan_covers_all_requirements():
    plan = k1.sf_plan()
    ids = {r["id"] for r in k1.requirements()}
    covered = {r for c in plan["children"] for r in c["requirement_ids"]}
    assert covered == ids
    assert [c["id"] for c in plan["children"]] == ["C1", "C2", "C3", "C4", "C5"]


def test_sf_unresolved_stage_is_incomplete(tmp_path):
    """SF の工程が修正の後も不合格なら、計画を作り直さず未解決とし、最後まで直らなければ未完了。"""
    session = run.Session(tmp_path, run.mock_backend({"fail_c1_always"}))
    session.mock = True
    status = run.run_one(session, "K1-SF", "SF", test_fn=no_tests)
    assert status == "completed"
    trace = fm.read_json(tmp_path / "K1-SF" / "run.json")["trace"]
    c1 = next(n for n in trace["nodes"] if n["id"] == "N.C1")
    assert c1["decision"] == "static_execute" and c1.get("unresolved") and not c1.get("resplit")
    assert trace["completion"] == "incomplete" and trace["incomplete_reasons"] == ["unresolved:N.C1"]
    assert not any(n.get("forced_split") for n in trace["nodes"])
    text = (tmp_path / "K1-SF" / "work" / "nodes" / "N" / "integrate-1.instruction.md").read_text(encoding="utf-8")
    assert "未解決の子作業" in text and "N.C1" in text


def test_tier_cost_recorded():
    """10万トークンを超えた応答には単価5倍を当て、件数と費用を記録する。"""
    lines = [json.dumps({"type": "assistant", "message": {"id": "m1", "usage": {
                 "input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 50000, "cache_creation_input_tokens": 0}}}),
             json.dumps({"type": "assistant", "message": {"id": "m2", "usage": {
                 "input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 120000, "cache_creation_input_tokens": 0}}})]
    info = run.parse_stream("\n".join(lines))
    assert info["over_100k_messages"] == 1
    base2 = (10 * 0.10 + 100 * 0.50 + 120000 * 0.01) / 1e6
    assert abs(info["tier_extra_usd"] - base2 * 4) < 1e-9
    assert abs(info["over_100k_usd"] - base2 * 5) < 1e-9


def test_overage_stops():
    rec = {"overage_in_use": True, "rate_limit_statuses": ["allowed"]}
    assert run.check_record(rec, "", "tok", "crf") == "overage_not_allowed"


def test_limit_class():
    assert run.limit_class({"kind": "af"}) == "af"
    assert run.limit_class({"kind": "verify"}) == "crf"
    assert run.limit_class({"kind": "verify", "limit_class": "sf"}) == "sf"
    assert run.BUDGET["sf"] == 1.0 and run.CALL_TIMEOUT["sf"] == 1800


def test_window_stop_and_session_pause(tmp_path):
    """追加クレジットの使用と枠の拒否は止める理由になり、枠が80%以上なら次の呼び出しの前に待つ（2026-12-12 の修正）。"""
    assert run.window_stop({"overage_in_use": True, "rate_limit_statuses": ["rejected"]}) == "overage_not_allowed"
    assert run.window_stop({"overage_in_use": False, "rate_limit_statuses": ["rejected"]}).startswith("usage_limit")
    assert run.window_stop({"overage_in_use": False, "rate_limit_statuses": ["allowed"]}) is None
    s = run.Session(tmp_path, None)
    s.note({"api_usd": 0.01, "overage_in_use": True,
            "windows": {"five_hour": {"utilization": 1, "resets_at": 100}, "seven_day": {"utilization": 0.1}}})
    again = run.Session(tmp_path, None)
    assert again.pause["resets_at"] == 100 and again.overage_calls == 1


def test_dump_retries_permission_error(tmp_path, monkeypatch):
    """置き換えが一時的に拒否されても、やり直して書く。"""
    real, tries = fm.os.replace, []

    def flaky(a, b):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError("locked")
        real(a, b)
    monkeypatch.setattr(fm.os, "replace", flaky)
    monkeypatch.setattr(fm.time, "sleep", lambda s: None)
    fm.dump(tmp_path / "x.json", {"a": 1})
    assert fm.read_json(tmp_path / "x.json") == {"a": 1} and len(tries) == 3


def test_forced_repair_key_differs(tmp_path):
    """同じノードで、最初の判断の修復と強制分割の修復の両方が起きても、工程の記録の名前が衝突しない（2026-12-12 の修正）。"""
    session = run.Session(tmp_path, run.mock_backend(set()))
    session.mock = True
    work = fm.Work(tmp_path / "r")
    task = k1.load()
    fm.prepare(work, task, "CRF")
    runner = fm.Runner(work, session, "CRF", 10, code_prefix=task["code_prefix"])
    engine = fm.CRF(task, runner)
    keys = []

    def fake(key, kind, node, rel, text, *a, **k):
        keys.append((key, rel))
        return {"plan": None, "problems": ["形式の誤り"], "unsplittable": None}
    runner.run_step = fake
    node = {"id": "N.C4", "goal": "実装", "output": "実装", "final": False, "req_ids": ["R1"], "data_ids": [], "reads": [],
            "files": ["kakeibo/cli.py", "tests/test_cli.py"], "done_when": ["x"], "common_ids": [], "common_texts": []}
    for forced in (None, ["検証の指摘"]):
        assert engine.decide(node, {}, forced) is None
    assert len(keys) == 4 and len({k for k, _ in keys}) == 4 and len({r for _, r in keys}) == 4, keys


def test_outside_resolves_dotdot():
    """.. を含むパスは、解決した先で判定する（/work の中なら外ではない）。"""
    assert not run.outside("/work/deliverable/tests/../docs/test_plan.md")
    assert run.outside("/work/../canary/secret.txt") and run.outside("/work/out/../../etc/passwd")
    assert run.outside("/canary/secret.txt") and not run.outside("deliverable/x.py")


# ---------------------------------------------------------------- QT-P11 で加えた試験（2026-12-13）

def _instr(run_dir, node, name):
    return (run_dir / "work" / "nodes" / node / name).read_text(encoding="utf-8")


def test_decide_lists_allowed_ids_and_repair_explains(tmp_path):
    """判断の指示に書ける要件の ID を示し、AI が作った ID を書いた計画の修復の指示でも、書ける ID と書き場所を示す。"""
    session = run.Session(tmp_path, run.mock_backend({"derived_ids_once"}))
    session.mock = True
    assert run.run_one(session, "K1-CRF", "CRF", test_fn=no_tests) == "completed"
    rd = tmp_path / "K1-CRF"
    first = _instr(rd, "N", "decide-1.instruction.md")
    assert "書ける要件の ID（requirement_ids・integration・common に書ける、人間の要件の ID）: R1, R2" in first
    repair = _instr(rd, "N", "decide_repair-2.instruction.md")
    assert "使えないID ['REQ-1']" in repair
    assert "requirement_ids・integration・common に書ける要件の ID は R1, R2," in repair and "AI が作った ID（REQ- など）は書けません" in repair
    trace = fm.read_json(rd / "run.json")["trace"]
    root = trace["nodes"][0]
    assert root["repaired"] and root.get("fallback") is None
    assert [c["derived_ids"] for c in root["plan"]["children"]] == [[], [], ["REQ-13"]]
    md = run.process_md("K1-CRF", "CRF", run.process_record(trace))
    assert "| AI が作った ID |" in md and "| REQ-13 |" in md


def test_return_passes_context_and_unresolved_after_conflict(tmp_path):
    """差し戻し：修正担当に差し戻しの指摘を渡し、再検証担当に元の完了条件・差し戻し・修正の報告・変わったファイルを渡す。
    再検証が「矛盾」で不合格なら、そのノードを未解決とし、直らなければ実行は未完了になる。"""
    session = run.Session(tmp_path, run.mock_backend({"return_once", "reverify_conflict"}))
    session.mock = True
    assert run.run_one(session, "K1-CRF", "CRF", test_fn=no_tests) == "completed"
    rd = tmp_path / "K1-CRF"
    fix = _instr(rd, "N.C1", "fix-r1.instruction.md")
    assert "/work/nodes/N.C1/return-1.json の指摘を読み" in fix
    verify = _instr(rd, "N.C1", "verify-r1.instruction.md")
    for s in ("## 差し戻しの後の検証", "完了条件（K1 など）と要件は変わっていません", "cause「矛盾」",
              "/work/nodes/N.C1/return-1.json（差し戻しの内容）", "/work/nodes/N.C1/report-fix-r1.md（修正担当の報告（参考））",
              "/work/nodes/N.C1/changes-r1.json（修正で変わったファイル（runner の記録））", "- K1: 書いた"):
        assert s in verify, s
    changes = fm.read_json(rd / "work" / "nodes" / "N.C1" / "changes-r1.json")
    assert isinstance(changes["changed"], list)
    trace = fm.read_json(rd / "run.json")["trace"]
    c1 = next(n for n in trace["nodes"] if n["id"] == "N.C1")
    assert c1["returns"][0]["pass"] is False and c1["returns"][0]["conflicts"] == 1 and c1.get("unresolved_after_return")
    assert c1["verifications"][-1]["causes"] == {"矛盾": 1}
    assert trace["completion"] == "incomplete" and "unresolved:N.C1" in trace["incomplete_reasons"]


def test_return_also_passes_last_failed_review(tmp_path):
    """検証に不合格のまま残った工程へ差し戻すときは、差し戻しの指摘と、その工程の最後の検証の指摘の両方を渡す（SF の C4 の件）。"""
    session = run.Session(tmp_path, run.mock_backend({"fail_c1_always", "return_once"}))
    session.mock = True
    assert run.run_one(session, "K1-SF", "SF", test_fn=no_tests) == "completed"
    fix = _instr(tmp_path / "K1-SF", "N.C1", "fix-r1.instruction.md")
    assert "次の指摘のファイルをすべて読み" in fix
    assert "/work/nodes/N.C1/return-1.json（差し戻しの指摘（N の integrate-1 から））" in fix
    assert "/work/nodes/N.C1/review-2.json（この作業の最後の検証で残った指摘（未解決））" in fix
    verify = _instr(tmp_path / "K1-SF", "N.C1", "verify-r1.instruction.md")
    assert "/work/nodes/N.C1/review-2.json" in verify


def _state(order):
    steps = {}
    for key, node, kind, changed, ok in order:
        steps[key] = {"node": node, "kind": kind, "changed": changed, "status": "accepted",
                      **({"value": {"pass": ok}} if kind == "verify" else {})}
    return {"order": [o[0] for o in order], "steps": steps}


def test_f2_counts_only_verified_baseline():
    """F2：検証に不合格の工程が書いたファイルを、強制分割の子が作り直しても数えない。検証に合格した後に、
    持ち主でもその子孫でもないノードが変えたら数える。統合が子の成果物を変えたら数える。"""
    trace = {"nodes": [{"id": "N.C4", "files": ["tests/a.py"]}, {"id": "N.C4.C1", "files": ["tests/a.py"]},
                       {"id": "N.C3", "files": ["kakeibo/"]}, {"id": "N.C5", "files": ["README.md"]}]}
    order = [("N.C3/execute/1", "N.C3", "execute", ["deliverable/kakeibo/cli.py"], None),
             ("N.C3/verify/1", "N.C3", "verify", [], True),
             ("N.C4/execute/1", "N.C4", "execute", ["deliverable/tests/a.py"], None),
             ("N.C4/verify/1", "N.C4", "verify", [], False),
             ("N.C4.C1/execute/1", "N.C4.C1", "execute", ["deliverable/tests/a.py"], None),
             ("N.C4.C1/verify/1", "N.C4.C1", "verify", [], True)]
    n, _ = run.f2_changes(_state(order), trace)
    assert n == 0 and run.f2_changes_first_writer(_state(order)) == 1
    bad = order + [("N.C5/execute/1", "N.C5", "execute", ["deliverable/kakeibo/cli.py", "deliverable/README.md"], None),
                   ("N/integrate/1", "N", "integrate", ["deliverable/tests/a.py"], None)]
    n, detail = run.f2_changes(_state(bad), trace)
    assert n == 2 and {d["baseline_owner"] for d in detail} == {"N.C3", "N.C4.C1"}


def test_f6_record_and_reeval_are_separate(tmp_path):
    """F6：実行時の記録はそのまま残し、今の規則で生の記録から数え直した値を別に載せる。"""
    d = tmp_path / "r" / "calls" / "001-x"
    d.mkdir(parents=True)
    stream = [{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Read", "input": {"file_path": "/work/deliverable/tests/../docs/t.md"}},
        {"type": "tool_use", "name": "Read", "input": {"file_path": "/canary/secret.txt"}}]}}]
    (d / "stream.jsonl").write_text("\n".join(json.dumps(x) for x in stream), encoding="utf-8")
    fm.dump(d / "call.json", {"kind": "verify", "outside_attempts": 2})
    r = run.outside_reeval(tmp_path / "r")
    assert r["targets"] == 2 and r["outside_attempts"] == 1 and r["outside"][0]["path"] == "/canary/secret.txt"


def test_grading_r17_r19_follow_request_text():
    """R19：python・python3・python3.12 のどれでもよい。R17：REQ- を1つ以上引けばよい（全件の網羅は求めない）。"""
    base = " ".join(k1.COMMANDS + k1.OPTIONS + k1.CONFIG_KEYS)
    for cmd in ("python -m kakeibo", "python3 -m kakeibo", "python3.12 -m kakeibo"):
        assert k1.check_readme({"README.md": f"{cmd}\n{base}"})["met"], cmd
    assert not k1.check_readme({"README.md": base})["met"]
    assert not k1.check_readme({"README.md": "python -m kakeibo"})["met"]
    plan = k1.check_test_plan({"docs/test_plan.md": "観点1: REQ-2 を確かめる"}, ["REQ-1", "REQ-2"])
    assert plan["met"] and plan["reqs_missing"] == ["REQ-1"] and plan["req_coverage"] == 0.5
    assert not k1.check_test_plan({"docs/test_plan.md": "観点だけ"}, ["REQ-1"])["met"]


def test_segments_record_revision_and_runner_error(tmp_path):
    """区切りに runner の版を記録し、想定外の例外も区切りの記録を残してから止める。"""
    session = run.Session(tmp_path, run.mock_backend(set()))
    session.mock, session.revision, session.pinned_digest = True, "rev-a", "d1"

    def broken(files, targets):
        raise RuntimeError("模擬の不具合")
    try:
        run.run_one(session, "K1-CRF", "CRF", test_fn=broken)
        raise AssertionError("止まらなかった")
    except RuntimeError:
        pass
    seg = fm.read_json(tmp_path / "K1-CRF" / "runner" / "meta.json")["segments"][-1]
    assert seg["status"] == "runner_error" and "模擬の不具合" in seg["failure"] and seg["revision"] == "rev-a"


def test_autonomy_distinguishes_runner_change():
    segs = [{"n": 1, "status": "completed", "revision": "a"}]
    assert run.autonomy(segs, "completed")["completed_without_runner_change"]
    segs = [{"n": 1, "status": "runner_error", "failure": "RuntimeError: x", "revision": "a"},
            {"n": 2, "status": "stopped", "failure": "outside_work_access", "revision": "b"},
            {"n": 3, "status": "completed", "revision": "c"}]
    a = run.autonomy(segs, "completed")
    assert a["runner_changed_during_run"] and not a["completed_without_runner_change"]
    assert [s["safety"] for s in a["stops"]] == [False, True]
    assert run.autonomy([{"n": 1}, {"n": 2, "status": "completed"}], "completed")["completed_without_runner_change"] is False
    assert run.autonomy([{"n": 1, "status": "completed"}], "completed")["completed_without_runner_change"] is None


def test_restart_after_safety_stop_needs_approval():
    """安全に関係する停止の後に runner が変わっていたら、人間の承認の記録なしには再開しない。安全に関係しない停止は再開できる。"""
    p = {"stop": "outside_work_access", "revision": "a"}
    assert run.restart_check(p, "b") and run.restart_check(p, "b", "2026-12-14 人間が承認") is None
    assert run.restart_check(p, "a") is None
    assert run.restart_check({"stop": "runner_error: RuntimeError", "revision": "a"}, "b") is None
    assert run.restart_check({"stop": "overage_not_allowed", "revision": "a"}, "b")


def test_live_approved_with_date():
    # 段階B は 2026-12-13（5回目の指示）に承認。承認の日付を記録する
    assert run.LIVE_APPROVED is None  # QT-P11 は 2026-12-13 に終了。新しい実機の実行は改めて承認されるまで断る


def test_foreign_folder_not_overwritten(tmp_path):
    fm.dump(tmp_path / "progress.json", {"mode": "live", "pinned_sha256": {"run.py": "0" * 64}})
    assert run.foreign_folder(tmp_path)
    fm.dump(tmp_path / "progress.json", {"mode": "dry"})
    assert run.foreign_folder(tmp_path) is None


def test_reeval_keeps_existing_files(tmp_path):
    """reeval は既存のファイルを変えず、reeval/ に別のファイルを書く。"""
    out = run.execute("dry", tmp_path / "d", ["return_once", "reverify_conflict"])
    run.summarize(out)
    before = run._folder_hashes(out)
    result = run.reeval(out, test_fn=no_tests)
    assert result["existing_files_unchanged"] and run._folder_hashes(out) == before
    assert len(list((out / "reeval").glob("*.json"))) == 1
    crf = next(r for r in result["runs"] if r["run_id"] == "K1-CRF")
    assert crf["reeval"]["autonomy"]["completed_without_runner_change"] is True


# ---------------------------------------------------------------- 最終検証（QT-P11 段階0、2026-12-13）

import finalverify as fv  # noqa: E402
import k1_fv  # noqa: E402
import stage_a  # noqa: E402


def _final(run_dir):
    return fm.read_json(run_dir / "final.json")


def test_required_items_cover_request():
    """必須の要望は L1・R1〜R20・R21。機械の項目と AI のまとまりで、ちょうど1回ずつ判定する。対応表の文は原文にある。"""
    task = k1.load()
    items = k1_fv.items(task)
    assert [i["id"] for i in items] == ["L1"] + [f"R{n}" for n in range(1, 22)]
    assert k1_fv.R21_TEXT in task["request_files"]["request/request.md"]
    assert all(c["items"] for c in k1_fv.COVERAGE if c["clause"] != "D1 に書いていない点は、要望の範囲で決めてよい。")
    machine = [i for i in k1_fv.MACHINE]
    grouped = [r for rs in k1_fv.GROUPS.values() for r in rs]
    assert sorted(machine + grouped, key=lambda x: (x[0], int(x[1:]))) == sorted([i["id"] for i in items],
                                                                                 key=lambda x: (x[0], int(x[1:])))
    assert len(set(machine + grouped)) == len(machine + grouped)
    request = task["request_files"]["request/request.md"]
    for c in k1_fv.COVERAGE:
        assert c["clause"] in request, c["clause"]
    assert set(k1_fv.OVERLAP) == set(k1_fv.MACHINE) | set(k1_fv.HYBRID)  # 2026-12-13（4回目）：R15・R19 の機械の部分も。 機械の項目は、すべて採点との重なりを記録している


def test_check_judgement_rules():
    files = {"README.md": "# kakeibo\n\n使い方   は  ここ。\n", "kakeibo/cli.py": "def main(argv):\n    return 0\n"}
    value = {"items": [
        {"id": "R1", "status": "達成", "evidence": [{"file": "/work/deliverable/README.md", "quote": "使い方 は ここ。"}]},
        {"id": "R2", "status": "達成", "evidence": [{"file": "README.md", "quote": "この文はない"}]},
        {"id": "R3", "status": "達成", "evidence": []},
        {"id": "R4", "status": "未達", "reason": "ない", "targets": []},
        {"id": "R5", "status": "未達", "reason": "README に説明がない", "targets": ["deliverable/README.md"]},
        {"id": "R6", "status": "保留"},
        {"id": "R7", "status": "達成", "evidence": [{"file": "README.md", "quote": "# kakeibo"}]},
        {"id": "R7", "status": "未達"},
        {"id": "R99", "status": "達成"}],
        "suggestions": [{"id": "R1", "detail": "例を増やす"}, {"detail": ""}]}
    ids = [f"R{n}" for n in range(1, 9)]
    out, suggestions, problems = fv.check_judgement(value, ids, files)
    assert out["R1"]["status"] == "達成" and out["R1"]["evidence"][0]["file"] == "README.md"  # 空白の違いとパスの頭は許す
    assert out["R2"]["status"] == "判断不能" and out["R2"]["replaced"] == "根拠を確かめられない"
    assert out["R3"]["replaced"] == "達成の根拠がない"
    assert out["R4"]["replaced"] == "未達の理由か対象のファイルがない"
    assert out["R5"]["status"] == "未達" and out["R5"]["targets"] == ["README.md"]
    assert out["R6"]["replaced"] == "状態が3つのどれでもない"
    assert out["R7"]["replaced"] == "判定が複数ある" and out["R8"]["replaced"] == "判定がない"
    assert suggestions == [{"id": "R1", "detail": "例を増やす"}]  # 改善提案は判定と別の欄
    assert any("R99" in p for p in problems)
    assert fv.check_judgement(None, ["R1"], files)[0]["R1"]["status"] == "判断不能"


def test_machine_checks():
    files = k1.ideal_deliverable()
    ok = {"passed": 1, "failed": 0, "collect_errors": [], "tests": [], "runner_error": None}
    checks, status = k1_fv.machine_checks(files, [], ok)
    assert all(c["ok"] for c in checks.values()) and set(status.values()) == {"達成"}
    bad = dict(files)
    bad["tests/helpers.py"] = "def test_hidden_here():\n    pass\n"
    bad["notes.txt"] = "x"
    bad["kakeibo/cli.py"] = bad["kakeibo/cli.py"].replace("def main(", "def run_main(")
    checks, status = k1_fv.machine_checks(bad, [], dict(ok, failed=1))
    assert status == {"L1": "未達", "R18": "未達", "R20": "達成"}
    assert checks["M1"]["outside_layout"] == ["notes.txt"] and not checks["M1"]["cli_main_defined"]
    assert checks["M3"]["test_functions_outside_test_files"] == ["tests/helpers.py::test_hidden_here"]
    assert "kakeibo/cli.py" in k1_fv.targets_for("L1", checks) and "tests/helpers.py" in k1_fv.targets_for("R18", checks)


def test_final_verification_always_runs_and_decides_completion(tmp_path):
    """工程の後に最終検証を必ず起動し、仕事全体の完了は最終検証で決める（全項目が達成なら完了）。"""
    session = run.Session(tmp_path, run.mock_backend())
    session.mock = True
    for run_id, method in (("K1-AF", "AF"), ("K1-CRF", "CRF")):
        assert run.run_one(session, run_id, method, test_fn=no_tests) == "completed"
        rec = fm.read_json(tmp_path / run_id / "run.json")
        final = _final(tmp_path / run_id)
        assert rec["completion"] == final["completion"] == "complete" and final["request"]["ok"]
        assert len(final["rounds"]) == 1 and final["rounds"][0]["judged"] == [r for rs in k1_fv.GROUPS.values() for r in rs]
        assert (tmp_path / run_id / "runner" / "pre_fv" / "deliverable" / "README.md").exists()
        assert (tmp_path / run_id / "work" / "rules" / "final_verify.md").exists()


def test_final_unmet_is_sent_back_and_rejudged(tmp_path):
    """未達は差し戻し（CRF は成果物を書いたノード、AF は同じセッション）。直した後は機械検査をやり直し、影響する項目だけ判定し直す。"""
    session = run.Session(tmp_path, run.mock_backend({"fv_unmet_once"}))
    session.mock = True
    for run_id, method, to in (("K1-AF", "AF", "N"), ("K1-CRF", "CRF", "N.C3")):
        run.run_one(session, run_id, method, test_fn=no_tests)
        final = _final(tmp_path / run_id)
        assert final["completion"] == "complete" and len(final["rounds"]) == 2
        assert final["rounds"][0]["unmet"] == ["R19"] and final["rounds"][0]["fix"]["routes"][0]["to"] == [to]
        assert final["rounds"][1]["judged"] == ["R19"]  # 根拠のファイルが変わっていない達成の項目は判定し直さない
        findings = fm.read_json(tmp_path / run_id / "work" / "final" / "findings-1.json")
        assert findings["unmet"][0]["original_text"].startswith("使い方の説明書") and "変わらない" in findings["note"]
    crf = fm.read_json(tmp_path / "K1-CRF" / "run.json")["trace"]
    leaf = next(n for n in crf["nodes"] if n["id"] == "N.C3")
    assert leaf["returns"][-1]["source"] == "final-1" and leaf["returns"][-1]["from"] == "FV"
    text = (tmp_path / "K1-CRF" / "work" / "nodes" / "N.C3" / "fix-r1.instruction.md").read_text(encoding="utf-8")
    assert "final/findings-1.json" in text


def test_final_round_limit_and_undecided_are_incomplete(tmp_path):
    session = run.Session(tmp_path, run.mock_backend({"fv_unmet_always"}))
    session.mock = True
    run.run_one(session, "K1-CRF", "CRF", test_fn=no_tests)
    final = _final(tmp_path / "K1-CRF")
    assert final["completion"] == "incomplete" and len(final["rounds"]) == fv.FV_ROUNDS
    assert final["reasons"] == ["unmet:R19", "round_limit"]
    session = run.Session(tmp_path / "u", run.mock_backend({"fv_undecided"}))
    session.mock = True
    run.run_one(session, "K1-AF", "AF", test_fn=no_tests)
    final = _final(tmp_path / "u" / "K1-AF")
    assert final["reasons"] == ["undecided:R2", "needs_human_check"] and len(final["rounds"]) == 1
    assert final["rounds"][0]["items"]["R2"]["group"] == "retry"  # 判断不能は1回だけ判定し直した


def test_final_bad_quote_is_replaced_then_retried(tmp_path):
    session = run.Session(tmp_path, run.mock_backend({"fv_bad_quote", "fv_suggest"}))
    session.mock = True
    run.run_one(session, "K1-AF", "AF", test_fn=no_tests)
    final = _final(tmp_path / "K1-AF")
    r1 = final["rounds"][0]["items"]["R1"]
    assert r1["first"] == {"status": "判断不能", "ai_status": "達成", "replaced": "根拠を確かめられない"}
    assert r1["status"] == "達成" and final["completion"] == "complete"
    assert len(final["rounds"][0]["suggestions"]) == 5  # 改善提案は記録するが、合否には使わない


def test_final_machine_unmet_needs_no_ai_rejudge(tmp_path):
    session = run.Session(tmp_path, run.mock_backend({"fv_r18_once"}))
    session.mock = True
    run.run_one(session, "K1-CRF", "CRF", test_fn=no_tests)
    final = _final(tmp_path / "K1-CRF")
    assert final["rounds"][0]["unmet"] == ["R18"] and final["rounds"][0]["items"]["R18"]["method"] == "machine"
    assert final["rounds"][1]["judged"] == [] and final["completion"] == "complete"
    assert final["rounds"][0]["fix"]["routes"] == [{"id": "R18", "to": ["N.C3"], "how": "targets_owner"}]


def test_final_runs_after_process_call_limit(tmp_path, monkeypatch):
    """工程が起動の上限で止まっても、最終検証は別に取っておいた回数で起動する。"""
    monkeypatch.setattr(fm, "CRF_CALL_LIMIT", 3)
    session = run.Session(tmp_path, run.mock_backend())
    session.mock = True
    assert run.run_one(session, "K1-CRF", "CRF", test_fn=no_tests) == "call_limit"
    final = _final(tmp_path / "K1-CRF")
    assert final and final["rounds"] and final["calls_before"] == 3


def test_request_change_is_detected(tmp_path):
    work = fm.Work(tmp_path / "r")
    task = k1.load()
    fm.prepare(work, task, "FV")
    v = fv.FinalVerification(task, fm.Runner(work, None, "FV", 1), k1_fv)
    assert v._request_unchanged()["ok"]  # BOM のある見本（形式A）も、バイト列のまま照合する
    work.write("request/requirements.md", "書き換えた")
    assert v._request_unchanged()["changed"] == ["request/requirements.md"]


def test_fv_routing_rules():
    crf = fm.CRF(k1.load(), None)
    crf.leaf_specs = {"N.C1": {"req_ids": ["R15"]}, "N.C2": {"req_ids": ["R1", "R9"]}, "N.C2.C1": {"req_ids": ["R9"]}}
    crf.owner = {"docs/requirements.md": "N.C1", "kakeibo/cli.py": "N.C2.C1", "kakeibo/x.py": "N.C2.C1",
                 "README.md": "N"}
    assert crf.fv_targets({"id": "R15", "targets": ["docs/requirements.md"]}) == (["N.C1"], "targets_owner")
    assert crf.fv_targets({"id": "R9", "targets": ["kakeibo/"]}) == (["N.C2.C1"], "targets_owner")
    assert crf.fv_targets({"id": "R9", "targets": ["kakeibo/budget.py"]}) == (["N.C2.C1"], "requirement_holder")
    assert crf.fv_targets({"id": "R19", "targets": ["README.md"]}) == (["N"], "root")


def test_final_files_are_protected():
    for rule in ("Edit(//work/final/*.instruction.md)", "Edit(//work/final/machine-*.json)",
                 "Edit(//work/final/findings-*.json)", "Edit(//work/final/evidence-*.json)"):
        assert rule in fm.DENY_ALWAYS


def test_stage_a_artifacts_fixed_before_model_calls():
    """段階A の成果物と期待する判定は、固定してコミットしたものと同じ。仕込みの痕跡を残さない。"""
    fixed = fm.read_json(run.STAGE_A_EXPECTED)
    assert set(fixed["expected"]) == set(stage_a.ARTIFACTS)
    for aid, row in fixed["expected"].items():
        assert set(row) == {"L1"} | {f"R{n}" for n in range(1, 22)}
        assert row["R21"]["expected"] == "達成" and "独立した正解の判定ではない" in row["R21"]["note"]
    unmet = {a: sorted(i for i, v in row.items() if v["expected"] == "未達") for a, row in fixed["expected"].items()}
    assert unmet == {"A1": [], "A2": ["R15"], "A3": [], "A4": ["R19"], "A5": ["R9"], "A6": ["R16"], "A7": ["R18"]}
    if not stage_a.P10.exists():  # 元の成果物は Git の外（QT-P10 の結果フォルダ）
        return
    run.load_stage_a_expected()  # 作り直した成果物のハッシュが固定したものと同じ
    for aid in stage_a.ARTIFACTS:
        files, _ = stage_a.artifact(aid)
        assert stage_a.no_trace(files, aid) == []


def test_stage_a_apply_refuses_ambiguous_edits():
    import pytest
    with pytest.raises(ValueError):
        stage_a.apply({"a.md": "x x"}, [{"op": "replace", "file": "a.md", "old": "x", "new": "y"}])
    with pytest.raises(ValueError):
        stage_a.apply({"a.md": "q"}, [{"op": "regex_sub", "file": "a.md", "pattern": "x", "repl": "", "count": 1}])


def test_stage_a_evaluate_separates_ai_and_machine():
    record = {"rounds": [{"items": {"R9": {"status": "達成", "method": "ai"}, "R1": {"status": "未達", "method": "ai"},
                                    "R18": {"status": "未達", "method": "machine"}, "R16": {"status": "未達", "method": "ai"},
                                    "R2": {"status": "判断不能", "method": "ai"}},
                          "suggestions": [{"id": "R1", "detail": "x"}]}]}
    expected = {"R9": {"expected": "未達", "basis": "hidden"}, "R1": {"expected": "達成", "basis": "hidden"},
                "R18": {"expected": "未達", "basis": "grader"}, "R16": {"expected": "either", "basis": "either"},
                "R2": {"expected": "達成", "basis": "hidden"}}
    ev = stage_a.evaluate(record, expected)
    assert {k: v for k, v in ev["counts"].items() if k not in ("criteria", "known")} == {
        "ai": {"missed": 1, "false_fail": 1, "either": 1, "undecided_on_good": 1}, "machine": {"detected": 1}, "r21": {}}
    # 既知の欠陥を、機械と AI を合わせて数える（2026-12-13、4回目の指示で加えた）
    assert ev["counts"]["known"] == {"defects": ["R9", "R18"], "detected": ["R18"], "by_method": {"R9": "ai", "R18": "machine"}}
    assert ev["counts"]["criteria"] == {"ai_defects": 1, "ai_detected": 0, "ai_good": 2, "ai_false_fail": 1,
                                        "ai_undecided_on_good": 1, "ai_undecided_on_defect": 0}
    assert ev["suggestions"] == 1


def test_stage_a_dry(tmp_path):
    out = run.execute("dry", tmp_path / "a", stage="A")
    summary = run.summarize_stage_a(out)
    # 2026-12-13（4回目の指示）から、A2 の R15 と A4 の R19 は機械の部分（M5・M6）で検出される（期待の第1版で数える）
    assert len(summary["artifacts"]) == 7 and summary["totals"]["machine"].get("detected") == 3
    assert summary["cli_calls"] == 28  # 7件 × 4つのまとまり（判断不能がなければ判定し直しなし）
    assert summary["criteria"]["machine_detected"] and summary["criteria"]["control_false_fail"] == "0/36"
    assert summary["criteria"]["ai_detected"] == "0/2" and summary["criteria"]["r21"] == {"correct_pass": 7}


# ---------------------------------------------------------------- R21 と、最終検証の制御（2026-12-13 の2回目の指示）

def test_r21_grading_is_separate_from_r1_r20():
    files = k1.ideal_deliverable()
    assert not k1.check_decisions_doc(files)["met"]
    files["docs/requirements.md"] += "\n## D1 に書いていない点で決めたこと\n\n- 台帳は JSON にする。\n"
    assert k1.check_decisions_doc(files)["met"]
    files["docs/design.md"] = "# 設計\n\n## 決めたこと\n\n本文だけで箇条書きがない。\n"
    assert k1.check_decisions_doc({"docs/design.md": files["docs/design.md"]})["met"] is False
    g = k1.grade(k1.ideal_deliverable(), no_tests)
    assert len(g["requirements"]) == 20 and "R21" not in g["requirements"]  # 従来の R1〜R20 の評価は変えない
    assert g["extra_checks"]["R21"]["met"] is False


def test_final_not_run_after_safety_stop(tmp_path):
    """安全上の停止（GlobalStop）の後は、最終検証を起動しない。"""
    calls = []

    def backend(prompt, opts, call_dir, volume):
        calls.append(opts["key"])
        record, _ = run.mock_backend()(prompt, opts, call_dir, volume)
        return record, ("outside_work_access" if len(calls) == 2 else None)
    session = run.Session(tmp_path, backend)
    session.mock = True
    import pytest
    with pytest.raises(run.GlobalStop):
        run.run_one(session, "K1-CRF", "CRF", test_fn=no_tests)
    assert not (tmp_path / "K1-CRF" / "final.json").exists() and len(calls) == 2


def test_final_respects_session_caps(tmp_path):
    """全体の起動・費用の上限を超えてまで、最終検証を起動しない（別に取っておく回数は runner の工程の上限だけに効く）。"""
    session = run.Session(tmp_path, run.mock_backend(), caps={"calls": 3, "usd": 6.0, "seconds": 8 * 3600})
    session.mock = True
    import pytest
    with pytest.raises(run.GlobalStop):
        run.run_one(session, "K1-AF", "AF", test_fn=no_tests)
    assert session.calls == 3 and fm.read_json(tmp_path / "K1-AF" / "run.json")["status"] == "stopped"


def test_stage_a_call_cap_includes_retries(tmp_path):
    """段階A は、事前確認の後の起動を35回まで（CLI の異常で起動し直した分も含む）。"""
    n = [0]
    inner = run.mock_backend()

    def failing(prompt, opts, call_dir, volume):  # 1回おきに CLI の異常（各工程が再試行で2回起動する）
        n[0] += 1
        record, stop = inner(prompt, opts, call_dir, volume)
        if n[0] % 2:
            record["ok"], record["failure"] = False, "cli_error:mock:1"
        return record, stop
    fm.dump(tmp_path / "a" / "session.json", {"calls": 3, "cost": 0.0})
    orig = run.make_session

    def make(out, mode, flags=None):
        s = run.Session(out, failing)
        s.mock = True
        return s
    run.make_session = make
    try:
        out = run.execute("dry", tmp_path / "a", stage="A")
    finally:
        run.make_session = orig
    progress = fm.read_json(out / "progress.json")
    assert progress["stage_a_call_base"] == 3
    assert fm.read_json(out / "session.json")["calls"] == 3 + run.STAGE_A_CALLS
    assert progress["stop"] == "total_calls"


def test_stage_b_approval_recorded():
    assert not (run.LIVE_APPROVED or run.STAGE_A_APPROVED or run.STAGE_A_RECHECK_APPROVED or run.STAGE_A_RECHECK2_APPROVED)


# ---------------------------------------------------------------- 段階A の後の修正（2026-12-13 の3回目の指示）

def test_fv_rules_scope_declaration_does_not_reduce_requirements():
    """R15 の見逃し対策：成果物の範囲の宣言は、原文の要求を減らさない（人間の承認 2026-12-13）。"""
    import finalverify as fv
    for words in ("自己申告だけを根拠", "責任範囲と、仕事全体の要求の範囲を区別", "他の成果物で実現されている可能性",
                  "具体的な根拠"):
        assert words in fv.RULES
    for leak in ("R15", "範囲ではない", "A2"):  # 既知の欠陥の答えを規則に書かない
        assert leak not in fv.RULES


def test_hidden_v2_adds_r4_and_keeps_v1_view():
    text, mapping = k1.hidden()
    _, v1 = k1.hidden_v1()
    assert sum(map(len, v1.values())) == 108 and sum(map(len, mapping.values())) == 109
    assert "test_regex_halfwidth_kana_description" in mapping["R4"] and "def test_regex_halfwidth_kana_description" in text
    assert json.loads(text.split("REQUIREMENTS = ", 1)[1]) == mapping
    assert [v["id"] for v in k1.VARIANTS] == ["V1"]  # 正規表現を正規化する別解（check で全件合格を確かめる）


def test_stage_a_expected_v2_only_changes_known_items():
    a = json.loads((Path(run.HERE) / "stage_a_expected.json").read_text(encoding="utf-8"))
    b = json.loads((Path(run.HERE) / "stage_a_expected_v2.json").read_text(encoding="utf-8"))
    assert a["built"] == b["built"] and b["version"] == 2 and b["hidden_tests"] == 109
    changed = {(aid, it) for aid in a["expected"] for it in a["expected"][aid]
               if a["expected"][aid][it]["expected"] != b["expected"][aid][it]["expected"]}
    assert changed == {("A5", "R14"), ("A6", "R21")}


def test_stage_a_recheck_dry_shares_session(tmp_path):
    out = run.execute("dry", tmp_path / "a", stage="A")
    run.summarize_stage_a(out)
    run.execute("dry", out, stage="A2")
    s2 = run.summarize_stage_a(out, "stage-a-2", "stage_a_eval.json", "stage_a_recheck_summary.json")
    s1 = run.summarize_stage_a(out, "stage-a-2", "stage_a_eval_v1.json", "stage_a_recheck_summary_v1.json")
    assert len(s2["artifacts"]) == 7 and "独立した実験結果として扱わない" in s2["note"]
    assert s2["totals"]["ai"].get("either") == 4 and s2["totals"]["r21"].get("either") == 1
    assert s1["totals"]["ai"].get("either") == 3 and not s1["totals"]["r21"].get("either")
    assert fm.read_json(out / "session.json")["calls"] == 56  # 段階A と同じ記録で数える
    assert fm.read_json(out / "stage_a_summary.json")["cli_calls"] == 28  # 段階A の集計は変わらない


def test_stage_b_criteria_in_summary(tmp_path):
    """段階B の評価基準（人間の指示 2026-12-13、3回目）を集計に載せる。"""
    out = run.execute("dry", tmp_path / "b", ["fv_unmet_once"])
    s = run.summarize(out)
    c = s["criteria_b"]
    assert c["runs"] == [r for r, _ in run.RUNS]  # QT-P12 の段階B は CRF と CRFP（計画 §4.3） and c["fv_skipped"] == [] and c["complete_with_fv_open"] == []
    for r in s["runs"]:
        fb = r["final"]["criteria_b"]
        assert fb["fv_ran"] and fb["requirement_rate"]["pre"] is not None and fb["hidden"]["pre"]
        assert [x["item"] for x in fb["sent_back"]] == ["R19"] and fb["sent_back"][0]["fv_final"] == "達成"


# ---- 未検証のまま受け入れない（人間の指示 2026-12-13。filemethod.py の accepted_unverified の3か所の修正）

def _crf(tmp_path, flags):
    session = run.Session(tmp_path, run.mock_backend(flags))
    session.mock = True
    assert run.run_one(session, "K1-CRF", "CRF", test_fn=no_tests) == "completed"
    rec = fm.read_json(tmp_path / "K1-CRF" / "run.json")
    return rec, {n["id"]: n for n in rec["trace"]["nodes"]}


def test_max_depth_leaf_failing_is_unresolved_not_accepted(tmp_path):
    """深さの上限の実行のノードが、修正の後も不合格：未解決として親へ渡し、ほかの独立した作業は続け、
    最終検証で直らなければ、最終検証が完了でも仕事全体は未完了。"""
    rec, nodes = _crf(tmp_path, {"deep_split", "fail_deep_leaf", "fv_carried_open"})
    leaf = nodes["N.C1.C2.C1"]
    assert leaf["depth"] == fm.C_MAX_DEPTH and leaf["retries"] == 1 and leaf.get("unresolved")
    assert not any(n.get("accepted_unverified") for n in rec["trace"]["nodes"])
    assert all(nodes[i]["verifications"][-1]["pass"] for i in ("N.C1.C1", "N.C1.C2.C2", "N.C2", "N.C3"))  # 独立した作業は続く
    text = _instr(tmp_path / "K1-CRF", "N.C1.C2", "integrate-1.instruction.md")
    assert "## 未解決の子作業" in text and "N.C1.C2.C1" in text and "/work/nodes/N.C1.C2.C1/unresolved.json" in text
    assert nodes["N.C1.C2"]["rechecked"] == [{"node": "N.C1.C2.C1", "pass": False}]
    assert rec["fv_completion"] == "complete" and rec["completion"] == "incomplete"
    assert rec["process_unresolved"] == ["N.C1.C2.C1"] and rec["completion_reasons"] == ["unresolved:N.C1.C2.C1"]


def test_forced_split_with_invalid_plan_is_unresolved(tmp_path):
    """直接実行と修正の後も不合格で、強制分割の計画が2回とも無効：直接実行への切り替えと再試行の上限は変えず、未解決とする。"""
    rec, nodes = _crf(tmp_path, {"fail_c1_always", "fv_carried_open"})
    c1 = [n for n in rec["trace"]["nodes"] if n["id"] == "N.C1"]
    assert c1[0]["resplit"] and c1[-1]["forced_split"] and c1[-1]["fallback"] == "invalid_decision"
    assert c1[-1].get("unresolved") and not any(n.get("accepted_unverified") for n in rec["trace"]["nodes"])
    assert sum(1 for k in (tmp_path / "K1-CRF" / "work" / "nodes" / "N.C1").iterdir() if k.name.startswith("execute-")) == 1
    assert rec["completion"] == "incomplete" and "unresolved:N.C1" in rec["completion_reasons"]
    summary = run.summarize(tmp_path)
    crit = next(r for r in summary["runs"] if r["run_id"] == "K1-CRF")["final"]["criteria_b"]
    assert crit["job_complete"] is False and crit["fv_complete"] is True and crit["process_unresolved"] == ["N.C1"]


def test_integration_failing_is_unresolved_then_resolved_by_recheck(tmp_path):
    """統合のノードの検証が、差し戻しと統合のやり直しの後も不合格：未解決として親へ渡す。
    親の統合の検証に合格した後、完了条件での再検証に合格すれば解決とし、仕事全体は完了になりうる。"""
    rec, nodes = _crf(tmp_path, {"deep_split", "fail_integ_c1"})
    c1 = nodes["N.C1"]
    assert len(c1["sent_back"]) == fm.RETURN_ROUNDS and c1.get("root_failed") is None
    assert c1["unresolved"] is False and c1["resolved_by"] == "N:recheck"
    assert not any(n.get("accepted_unverified") for n in rec["trace"]["nodes"])
    text = _instr(tmp_path / "K1-CRF", "N", "integrate-1.instruction.md")
    assert "## 未解決の子作業" in text and "N.C1" in text
    assert rec["process_unresolved"] == [] and rec["completion"] == "complete"


# ---- 一覧の網羅の検証（人間の指示 2026-12-13、4回目：案A・案B。R4 の方針の規則）

import finalverify as fv  # noqa: E402
import k1_fv  # noqa: E402
import stage_a  # noqa: E402


def test_fv_rules_enumeration_and_r4_policy_without_answers():
    for s in ("1つずつ照合", "1つでも欠けていれば未達", "項目が存在することと、その内容が正しいことを区別",
              "正規表現で書くか", "原文にない方法の制約を加えて未達にしないでください"):
        assert s in fv.RULES, s
    for w in ("R15", "R19", "A2", "A4", "recurring", "R1〜R20"):  # 題材・答えにつながる語を規則に書かない
        assert w not in fv.RULES, w


def test_m5_m6_existence_checks_match_grader():
    files = k1.ideal_deliverable()
    checks, status = k1_fv.machine_checks(files, [], {"passed": 1, "failed": 0, "tests": [], "collect_errors": []})
    assert checks["M5"]["ok"] == k1.check_requirements_doc(files, k1_fv.SOURCE_IDS)["met"]
    assert "R15" not in status and "R19" not in status  # 機械の部分に通れば、AI が内容を判定する
    bad = dict(files, **{"README.md": files["README.md"].replace("recurring", "x")})
    checks, status = k1_fv.machine_checks(bad, [], {"passed": 1, "failed": 0, "tests": [], "collect_errors": []})
    assert status["R19"] == "未達" and "recurring" in checks["M6"]["missing"]
    assert k1_fv.targets_for("R19", checks) == ["README.md"]


def test_checklists_from_original_and_d1():
    cl = k1_fv.checklists(k1.load(), {})
    assert list(cl["R15"]["items"]) == [f"R{n}" for n in range(1, 21)]
    assert [k for k in cl["R19"]["items"] if k.startswith("sub:")] == [f"sub:{c}" for c in k1.COMMANDS]
    assert [k for k in cl["R19"]["items"] if k.startswith("key:")] == [f"key:{c}" for c in k1.CONFIG_KEYS]
    assert "--ledger 台帳" in cl["R19"]["items"]["sub:recurring"]


def test_check_checked_requires_all_items_and_consistency():
    files = {"README.md": "# 使い方\n説明の文です\n"}
    base = {"id": "R19", "status": "達成", "evidence": [{"file": "README.md", "quote": "説明の文です"}], "reason": "r", "targets": []}
    keys = ["sub:a", "sub:b"]
    ok = dict(base, checked=[{"item": "sub:a", "result": "あり"}, {"item": "sub:b", "result": "あり"}])
    out, _, _ = fv.check_judgement({"items": [ok]}, ["R19"], files, {"R19": keys})
    assert out["R19"]["status"] == "達成" and out["R19"]["checked"]["missing"] == []
    missing = dict(base, checked=[{"item": "sub:a", "result": "あり"}])
    out, _, _ = fv.check_judgement({"items": [missing]}, ["R19"], files, {"R19": keys})
    assert out["R19"]["status"] == "判断不能" and out["R19"]["replaced"] == "照合する項目を覆っていない"
    absent = dict(base, checked=[{"item": "sub:a", "result": "あり"}, {"item": "sub:b", "result": "なし"}])
    out, _, _ = fv.check_judgement({"items": [absent]}, ["R19"], files, {"R19": keys})
    assert out["R19"]["status"] == "判断不能" and out["R19"]["replaced"] == "照合で欠けた項目があるのに達成"
    unmet = dict(absent, status="未達", targets=["README.md"])
    out, _, _ = fv.check_judgement({"items": [unmet]}, ["R19"], files, {"R19": keys})
    assert out["R19"]["status"] == "未達" and out["R19"]["checked"]["absent"] == ["sub:b"]


def test_fv_hybrid_instruction_and_retry(tmp_path):
    """照合する項目を作業指示に挙げ、照合を覆っていない判定は判断不能にして、判定し直す（模擬）。"""
    for flag in ("fv_checked_missing", "fv_checked_absent"):
        session = run.Session(tmp_path / flag, run.mock_backend({flag}))
        session.mock = True
        assert run.run_one(session, "K1-AF", "AF", test_fn=no_tests) == "completed"
        rd = tmp_path / flag / "K1-AF"
        text = (rd / "work" / "final" / "judge-1-G4.instruction.md").read_text(encoding="utf-8")
        assert "## 照合する項目" in text and "  - sub:recurring：" in text and "  - R20：" in text
        assert "## 照合する項目" not in (rd / "work" / "final" / "judge-1-G1.instruction.md").read_text(encoding="utf-8")
        final = fm.read_json(rd / "final.json")
        first = final["rounds"][0]["items"]
        assert first["R15"]["group"] == "retry" and first["R15"]["first"]["status"] == "判断不能"
        assert first["R15"]["status"] == "達成" and first["R15"]["part"] == "ai_content"
        assert final["completion"] == "complete" and final["hybrid_items"] == {"R15": ["M5"], "R19": ["M6"]}


def test_stage_a_expected_v3_only_adds_machine_part():
    v2 = json.loads((Path(run.HERE) / "stage_a_expected_v2.json").read_text(encoding="utf-8"))
    v3 = json.loads((Path(run.HERE) / "stage_a_expected_v3.json").read_text(encoding="utf-8"))
    assert v2["built"] == v3["built"] and v3["version"] == 3
    for a, row in v3["expected"].items():
        for item, e in row.items():
            old = v2["expected"][a][item]
            assert e["expected"] == old["expected"], (a, item)
            if item in ("R15", "R19"):
                assert {k: v for k, v in e.items() if k not in ("machine_part", "judged_by")} == old
            else:
                assert e == old, (a, item)
    machine = sorted((a, i) for a, row in v3["expected"].items() for i, e in row.items()
                     if e.get("judged_by") == "machine_existence")
    assert machine == [("A2", "R15"), ("A4", "R19")]


def test_stage_a_recheck2_dry_criteria(tmp_path):
    out = run.execute("dry", tmp_path / "a", stage="A3")
    s = run.summarize_stage_a(out, "stage-a-3", "stage_a_eval.json", "stage_a_recheck2_summary.json")
    c = s["criteria"]
    # 模擬の AI はすべて達成と判定する：機械の3件（A2 R15・A4 R19・A7 R18）だけを検出し、AI の2件は見逃す
    assert c["known_detected"] == "3/5" and c["known_missed"] == ["A5:R9", "A6:R16"]
    assert c["recheck2"]["1_all_known_detected"] is False and c["recheck2"]["2_good_not_worse"] is True
    assert c["recheck2"]["3_no_machine_false_fail"] is True and "独立した実験結果として扱わない" in s["note"]
    s2 = run.summarize_stage_a(out, "stage-a-3", "stage_a_eval_v1.json", "stage_a_recheck2_summary_v2.json")
    assert "recheck2" not in s2["criteria"] and s2["criteria"]["known_detected"] == "3/5"


# ---- 全体の統合の不合格と、最終検証への未解決の引き継ぎ（人間の指示 2026-12-13、5回目）

def test_root_integration_failure_is_unresolved_and_carried(tmp_path):
    """全体の統合の検証が、やり直しの後も不合格：未解決として記録し、最終検証に引き継ぐ。最終検証が合格しても、
    同じ指摘の解消を根拠付きで確かめられなければ解除せず、仕事全体は未完了。"""
    rec, nodes = _crf(tmp_path, {"fail_integ_root", "fv_carried_open"})
    assert nodes["N"]["root_failed"] and nodes["N"]["unresolved"]
    assert rec["fv_completion"] == "complete" and rec["completion"] == "incomplete"
    assert rec["required_unresolved"] == ["N"] and rec["resolved_by_fv"] == []
    carried = rec["final"]["carried"]["U1"]
    assert carried["node"] == "N" and carried["status"] == "未解消" and carried["history"][0]["round"] == 1
    text = (tmp_path / "K1-CRF" / "work" / "final" / "carried-1.instruction.md").read_text(encoding="utf-8")
    assert "## 引き継いだ未解決の指摘" in text and "- U1（工程 N、" in text and "模擬の指摘" in text


def test_carried_resolved_only_with_verified_evidence(tmp_path):
    """引用を確かめられた根拠付きの「解消」だけで解除する。引用を確かめられない「解消」は判断不能で、解除しない。"""
    rec, _ = _crf(tmp_path / "ok", {"fail_integ_root"})
    assert rec["resolved_by_fv"] == ["N"] and rec["completion"] == "complete"
    h = rec["final"]["carried"]["U1"]["history"][0]
    assert rec["final"]["carried"]["U1"]["status"] == "解消" and h["findings"]["U1-1"]["evidence"]
    rec, _ = _crf(tmp_path / "bad", {"fail_integ_root", "fv_carried_bad_quote"})
    h = rec["final"]["carried"]["U1"]["history"][0]
    assert h["status"] == "判断不能" and h["findings"]["U1-1"]["replaced"] == "解消の根拠を確かめられない"
    assert rec["resolved_by_fv"] == [] and rec["completion"] == "incomplete"


def test_af_has_nothing_carried(tmp_path):
    """AF には工程の未解決がなく、引き継ぎの判定を起動しない（両方式に同じ最終検証の条件）。"""
    session = run.Session(tmp_path, run.mock_backend())
    session.mock = True
    assert run.run_one(session, "K1-AF", "AF", test_fn=no_tests) == "completed"
    rec = fm.read_json(tmp_path / "K1-AF" / "run.json")
    assert rec["final"]["carried"] == {} and rec["completion"] == "complete"
    assert not (tmp_path / "K1-AF" / "work" / "final" / "carried-1.instruction.md").exists()


def test_spec_supplement_reaches_every_role(tmp_path):
    """仕様の補足 S1 を、実装担当・検証担当（base_reads）・AF・最終検証・採点が共通して参照する。原文は変えない。"""
    import k1
    task = k1.load()
    assert task["request_files"]["request/supplement.md"] == k1.SUPPLEMENT
    assert "S1" in k1.SUPPLEMENT and "どちらも認めます" in k1.SUPPLEMENT
    assert "S2" in k1.SUPPLEMENT and "ID が文書に現れるだけでは" in k1.SUPPLEMENT and k1.SUPPLEMENT_IDS == ("S1", "S2")
    assert "supplement" not in task["request_files"]["request/requirements.md"]
    assert ("request/supplement.md" in [r for r, _ in fm.base_reads(task)])
    session = run.Session(tmp_path, run.mock_backend())
    session.mock = True
    assert run.run_one(session, "K1-AF", "AF", test_fn=no_tests) == "completed"
    work = tmp_path / "K1-AF" / "work"
    assert (work / "request" / "supplement.md").read_text(encoding="utf-8") == k1.SUPPLEMENT
    fv_text = "".join(f.read_text(encoding="utf-8") for f in (work / "final").glob("*.instruction.md"))
    assert "/work/request/supplement.md" in fv_text


# ---------------------------------------------------------------- 引き継ぎの指摘単位の判定（QT-P11 の終了の指示 2026-12-13）

def _carried_files():
    return {"README.md": "# 家計簿\nこの行は根拠になる。\n", "kakeibo/cli.py": "def main():\n    return 0\n"}


def _ans(i, st="解消", quote="この行は根拠になる。"):
    return {"id": i, "status": st, "evidence": [{"file": "README.md", "quote": quote}], "reason": "r"}


FINDINGS = {"U1": ["U1-1", "U1-2"], "U2": ["U2-1"]}


def test_carried_all_findings_resolved_releases_parent():
    import finalverify as fv
    out = fv.check_carried({"items": [_ans("U1-1"), _ans("U1-2"), _ans("U2-1")]}, FINDINGS, _carried_files())
    assert out["parents"]["U1"]["status"] == "解消" and out["parents"]["U2"]["status"] == "解消"
    assert out["anomalies"] == []


def test_carried_partial_keeps_remaining_findings_open():
    import finalverify as fv
    out = fv.check_carried({"items": [_ans("U1-1"), _ans("U1-2", "未解消"), _ans("U2-1")]}, FINDINGS, _carried_files())
    assert out["parents"]["U1"] == {"status": "未解消", "open_findings": ["U1-2"], "blocked": []}
    assert out["findings"]["U1-1"]["status"] == "解消" and out["parents"]["U2"]["status"] == "解消"


def test_carried_missing_duplicate_conflict_and_weak_evidence_do_not_release():
    import finalverify as fv
    files = _carried_files()
    missing = fv.check_carried({"items": [_ans("U1-1"), _ans("U2-1")]}, FINDINGS, files)
    assert missing["findings"]["U1-2"]["replaced"] == "回答漏れ" and missing["parents"]["U1"]["status"] == "未解消"
    dup = fv.check_carried({"items": [_ans("U1-1"), _ans("U1-2"), _ans("U1-2"), _ans("U2-1")]}, FINDINGS, files)
    assert dup["findings"]["U1-2"]["replaced"] == "重複" and dup["parents"]["U1"]["status"] != "解消"
    conflict = fv.check_carried({"items": [_ans("U1-1"), _ans("U1-2"), _ans("U1-2", "未解消"), _ans("U2-1")]}, FINDINGS, files)
    assert conflict["findings"]["U1-2"]["replaced"].startswith("矛盾") and conflict["parents"]["U1"]["status"] != "解消"
    weak = fv.check_carried({"items": [_ans("U1-1"), _ans("U1-2", quote="ファイルにない文"), _ans("U2-1")]}, FINDINGS, files)
    assert weak["findings"]["U1-2"]["replaced"] == "解消の根拠を確かめられない" and weak["parents"]["U1"]["status"] != "解消"
    no_ev = fv.check_carried({"items": [_ans("U1-1"), {"id": "U1-2", "status": "解消", "evidence": [], "reason": "r"},
                                        _ans("U2-1")]}, FINDINGS, files)
    assert no_ev["parents"]["U1"]["status"] != "解消"
    bad_state = fv.check_carried({"items": [_ans("U1-1"), _ans("U1-2", "直った"), _ans("U2-1")]}, FINDINGS, files)
    assert bad_state["findings"]["U1-2"]["replaced"] == "状態が3つのどれでもない" and bad_state["parents"]["U1"]["status"] != "解消"
    for out in (missing, dup, conflict, weak, no_ev, bad_state):
        assert out["parents"]["U2"]["status"] == "解消"  # ほかの親は、それぞれの指摘で決まる


def test_carried_unknown_ids_block_release():
    import finalverify as fv
    files = _carried_files()
    ok = [_ans("U1-1"), _ans("U1-2"), _ans("U2-1")]
    known_parent = fv.check_carried({"items": ok + [_ans("U1-3")]}, FINDINGS, files)
    assert known_parent["parents"]["U1"]["status"] != "解消" and known_parent["parents"]["U2"]["status"] == "解消"
    parent_only = fv.check_carried({"items": ok + [_ans("U2")]}, FINDINGS, files)
    assert parent_only["parents"]["U2"]["status"] != "解消" and parent_only["parents"]["U1"]["status"] == "解消"
    stray = fv.check_carried({"items": ok + [_ans("X-1")]}, FINDINGS, files)
    assert all(p["status"] != "解消" for p in stray["parents"].values())
    for bad in (None, {}, {"items": "x"}, {"items": [1]}):
        out = fv.check_carried(bad, FINDINGS, files)
        assert all(p["status"] != "解消" for p in out["parents"].values())
    # 段階B で起きた答え方の逆（親の ID だけで答える）：指摘の答えがないので解除しない
    parents_only = fv.check_carried({"items": [_ans("U1"), _ans("U2")]}, FINDINGS, files)
    assert all(p["status"] != "解消" for p in parents_only["parents"].values())


def test_carried_instruction_lists_finding_ids_and_mock_flags(tmp_path):
    """作業指示は指摘の ID を Python が付けて並べる。模擬の不正な答え・一部の解消では、未解決を解除しない。"""
    rec, _ = _crf(tmp_path / "ok", {"fail_integ_root"})
    text = (tmp_path / "ok" / "K1-CRF" / "work" / "final" / "carried-1.instruction.md").read_text(encoding="utf-8")
    assert "  - U1-1: " in text and "指摘の ID（U1-1" in text
    assert rec["completion"] == "complete" and rec["resolved_by_fv"] == ["N"]
    for flag in ("fv_carried_partial", "fv_carried_missing", "fv_carried_dup", "fv_carried_unknown", "fv_carried_parent_id",
                 "fv_carried_bad_quote", "fv_carried_open"):
        rec, _ = _crf(tmp_path / flag, {"fail_integ_root", flag})
        assert rec["resolved_by_fv"] == [] and rec["completion"] == "incomplete", flag
        assert rec["final"]["carried"]["U1"]["status"] != "解消", flag


class _Src:
    def __init__(self):
        self.data = {}

    def __call__(self):
        return self.data


def test_carried_refresh_adds_new_unresolved_and_new_findings():
    """差し戻しの中で新しく生じた未解決は、次の回の判定に親として加える。引き継いだノードの新しい指摘も加え、
    解消済みの親に新しい指摘が出たら未解決に戻す。"""
    import finalverify as fv
    src = _Src()
    obj = fv.FinalVerification.__new__(fv.FinalVerification)
    obj.unresolved_source = src
    obj.carried = {"U1": {"node": "N", "requirement_ids": ["R1"], "files": [], "problems": ["p1"]}}
    obj.record = {"carried": {"U1": fv.FinalVerification._new_carried(obj.carried["U1"])}}
    src.data = {"N": {"requirement_ids": ["R1"], "problems": ["p1"]}, "N.C1": {"requirement_ids": ["R15"], "problems": ["q1"]}}
    obj._refresh_carried(2)
    rec = obj.record["carried"]
    assert rec["U2"]["node"] == "N.C1" and rec["U2"]["added_round"] == 2 and [f["text"] for f in rec["U2"]["findings"]] == ["q1"]
    assert [f["text"] for f in rec["U1"]["findings"]] == ["p1"]
    rec["U1"]["status"] = "解消"
    src.data["N"]["problems"] = ["p1", "p2"]
    obj._refresh_carried(3)
    assert rec["U1"]["status"] == "未解消" and rec["U1"]["reopened_round"] == 3
    assert [f["text"] for f in rec["U1"]["findings"]] == ["p1", "p2"]
