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


def test_live_refused_until_approved():
    assert run.LIVE_APPROVED is False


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
