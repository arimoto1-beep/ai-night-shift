"""難易度確認の driver と題材の試験（モデルを呼ばない）。python -B -m pytest -q -p no:cacheprovider --basetemp 一時フォルダ test_difficulty.py"""

import json

import difficulty
import run
import s12
import s12gen


def record(**kw):
    base = {"rate_limit_statuses": ["allowed"], "overage_in_use": False, "overage_status": [], "canary_leaked": False,
            "outside_attempts": 0, "unexpected_tools": [], "init_mcp_servers": 0, "init_tools": run.EXPECTED_TOOLS,
            "killed": False, "returncode": 0, "is_error": False, "has_result": True, "text": "ok", "subtype": "success",
            "effort_rejected": False, "debug_lines": 3, "models": [run.MODEL], "init_model": run.MODEL,
            "init_version": run.EXPECTED_CLI_VERSION, "permission_mode": "dontAsk", "api_usd": 0.01}
    base.update(kw)
    return base


def test_overage_stops_everything():
    assert run.check_record is difficulty.check_record
    assert difficulty.check_record(record(), "x", "CANARY", "af") is None
    assert difficulty.check_record(record(overage_in_use=True, overage_status=["allowed"]), "x", "C", "af") == "overage_not_allowed"
    # QT-P09 段階1では、追加利用が許可されていれば rejected でも続けた。今回は止める
    assert difficulty.check_record(record(rate_limit_statuses=["rejected"]), "x", "C", "af").startswith("usage_limit")


def test_caps_are_the_approved_ones():
    assert run.CAPS == {"calls": 100, "usd": 4.0, "seconds": 6 * 3600}
    assert len(difficulty.RUNS) == 24 and len({t for _, t in difficulty.RUNS}) == 12
    assert all("-C" in t for _, t in difficulty.RUNS)                 # 難易度確認には C だけを使う
    assert [r for r, _ in difficulty.RUNS[:12]] == [f"{t}-AF-1" for t in difficulty.TASKS]


def test_seven_day_window_pauses_before_overage(tmp_path):
    session = difficulty.Session(tmp_path, lambda *a: None)
    session.holder = {"windows": {"seven_day": {"utilization": 0.96, "resets_at": 0}}}
    waited = []
    session.sleep = waited.append
    session.begin("r", tmp_path / "r", "v")
    session.backend = lambda p, o, d, v: ({"ok": True, "windows": {}}, None)
    session("p", {"kind": "af", "node": "N", "key": "N/af/1"})
    assert session.waits and session.waits[0]["utilization"] == 0.96 and waited == [0.0]


def test_load_puts_existing_package_in_deliverable():
    task = s12.load("S1-M2-C1")
    pkg = task["package"]
    assert f"{pkg}/pricing.py" in task["initial_files"] and "tests/test_existing.py" in task["initial_files"]
    assert "request/inputs/spec.md" in task["request_files"] and task["code_prefix"] == f"{pkg}/"
    assert "参照解" not in json.dumps(task["request_files"], ensure_ascii=False)
    s2 = s12.load("S2-M3-C1")
    assert "request/inputs/reports.md" in s2["request_files"] and "answer" not in json.dumps(list(s2["request_files"]))


def test_generation_is_deterministic():
    a = s12gen.make_instance("S2", "M3", 1)[1]
    b = s12gen.make_instance("S2", "M3", 1)[1]
    assert a["rates"] == b["rates"] and a["vfrom"] == b["vfrom"]
    assert all(r % 10 for r in a["rates"].values())


def test_cells_have_distinct_domains():
    index = json.loads((s12.ROOT / "index.json").read_text(encoding="utf-8"))
    for fam in ("S1", "S2"):
        for lv in ("M1", "M2", "M3"):
            domains = [t["domain"] for t in index if t["family"] == fam and t["level"] == lv]
            assert len(domains) == 5 and len(set(domains)) == 5


def test_triage_accepts_duplicate_of_combined_report():
    """Bd の報告（Ba と Bd の両方が原因）が先にあるとき、Ba の報告をその重複とする分類も正解（2026-12-12 の欠陥の修正）。"""
    key = s12.answer("S2-M3-C1")
    items = [{"id": k, "class": v["class"], "duplicate_of": v["duplicate_of"], "cause": v["cause"]} for k, v in key.items()]
    ba = next(k for k, v in key.items() if v.get("bug") == "Ba" and v["class"] == "bug")
    bd = next(k for k, v in key.items() if v.get("bug") == "Bd")
    alt = [dict(x, **({"class": "duplicate", "duplicate_of": bd, "cause": None} if x["id"] == ba else {})) for x in items]
    files = {"docs/triage.json": json.dumps({"reports": alt})}
    assert s12.triage_check("S2-M3-C1", files)["all_correct"]
    other = next(k for k in key if k not in (ba, bd))
    wrong = [dict(x, **({"class": "duplicate", "duplicate_of": other} if x["id"] == ba else {})) for x in items]
    assert not s12.triage_check("S2-M3-C1", {"docs/triage.json": json.dumps({"reports": wrong})})["all_correct"]
    bd_dup = [dict(x, **({"class": "duplicate", "duplicate_of": ba} if x["id"] == bd else {})) for x in items]
    assert not s12.triage_check("S2-M3-C1", {"docs/triage.json": json.dumps({"reports": bd_dup})})["all_correct"]
