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


def test_rules_same_as_p09_except_example():
    """CRF の規則の文面は QT-P09 と同じ（変えたのは書き出し方の例の files だけ）。"""
    sys.path.insert(0, str(P09))
    import importlib.util
    spec = importlib.util.spec_from_file_location("fm09", P09 / "filemethod.py")
    fm09 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fm09)
    new, old = fm.rule_files(), fm09.rule_files()
    assert set(new) == set(old)
    for k in new:
        assert new[k].replace("成果物のファイル（deliverable からの相対パス）", "dupfinder/loader.py") == old[k], k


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
