"""QT-P09 U1 L2 の隠しテスト（採点用。実験用AIには見せない）。REQUIREMENTS は試験 → 要件ID。"""

import pytest

from dupfinder import find_duplicates, load_recordings, normalize_title, render_summary, validate_config

REQUIREMENTS = {
    "test_api_importable": ["R1"],
    "test_record_fields": ["R2"],
    "test_values_are_stripped": ["R2"],
    "test_records_keep_input_order": ["R2"],
    "test_skip_blank_and_comment_lines": ["R3"],
    "test_header_mismatch_raises": ["R3"],
    "test_missing_header_raises": ["R3"],
    "test_column_count": ["R4"],
    "test_duplicate_id_rules": ["R4"],
    "test_bad_size_duration_datetime": ["R4"],
    "test_empty_title": ["R4"],
    "test_bad_fingerprint": ["R4"],
    "test_bad_protected": ["R4"],
    "test_first_reason_wins": ["R4"],
    "test_normalize_title": ["R5"],
    "test_normalize_first_episode_and_tags": ["R5"],
    "test_title_duplicate_and_tolerance": ["R6"],
    "test_title_episode_must_match": ["R6"],
    "test_fingerprint_duplicate": ["R7"],
    "test_fingerprint_threshold_boundary": ["R7"],
    "test_fingerprint_min_segments": ["R7"],
    "test_fingerprint_uses_sets": ["R7"],
    "test_transitive_merge_across_kinds": ["R8"],
    "test_reasons": ["R8"],
    "test_keeper_prefer_channels": ["R9"],
    "test_keeper_duration_then_size": ["R9"],
    "test_keeper_rerun_then_time_then_id": ["R9"],
    "test_protected_kept": ["R10"],
    "test_protected_still_grouped": ["R10"],
    "test_result_shape_and_order": ["R11"],
    "test_result_invalid": ["R11"],
    "test_stats": ["R12"],
    "test_delete_mb_rounding": ["R12"],
    "test_render_summary": ["R13"],
    "test_render_summary_no_delete_and_empty": ["R13"],
    "test_render_summary_matches_result": ["R13"],
    "test_validate_config_ok": ["R14"],
    "test_validate_config_errors": ["R14"],
    "test_validate_config_not_dict": ["R14"],
    "test_find_duplicates_rejects_bad_config": ["R15"],
    "test_find_duplicates_defaults": ["R15"],
}

HEAD = "file_id\tfile_name\tsize_mb\tduration_sec\trecorded_at\tchannel\ttitle\tfingerprint\tprotected"


def row(fid, title="番組", duration=1800, size="1000", at="2026-01-05 21:00", channel="NHK", fp="", protected="",
        name=None):
    return "\t".join([fid, name if name is not None else f"{fid}.ts", str(size), str(duration), at, channel, title,
                      fp, protected])


def tsv(*rows):
    return "\n".join([HEAD, *rows]) + "\n"


def ids(result):
    return [g["file_ids"] for g in result["groups"]]


def group(result, n=0):
    return result["groups"][n]


FP = "aaaa:bbbb:cccc:dddd:eeee"


def test_api_importable():
    import dupfinder
    for name in ("load_recordings", "normalize_title", "find_duplicates", "validate_config", "render_summary"):
        assert callable(getattr(dupfinder, name))


def test_record_fields():
    out = load_recordings(tsv(row("F001", "ニュース", 1800, "1234.5", fp="A1F3:09c2", protected="1", name="n.ts"),
                              row("F002", protected="0"), row("F003")))
    assert out["invalid"] == []
    assert out["records"][0] == {"file_id": "F001", "file_name": "n.ts", "size_mb": 1234.5, "duration_sec": 1800,
                                 "recorded_at": "2026-01-05 21:00", "channel": "NHK", "title": "ニュース",
                                 "fingerprint": ["a1f3", "09c2"], "protected": True}
    assert [r["protected"] for r in out["records"]] == [True, False, False]
    assert out["records"][1]["fingerprint"] == []


def test_values_are_stripped():
    line = "\t".join([" F002 ", " a.ts ", " 700 ", " 1500 ", " 2026-01-05 21:00 ", " BS1 ", "  ドラマ  ", " ab12 ", " 1 "])
    rec = load_recordings(tsv(line))["records"][0]
    assert (rec["file_id"], rec["title"], rec["fingerprint"], rec["protected"]) == ("F002", "ドラマ", ["ab12"], True)


def test_records_keep_input_order():
    assert [r["file_id"] for r in load_recordings(tsv(row("F3"), row("F1"), row("F2")))["records"]] == ["F3", "F1", "F2"]


def test_skip_blank_and_comment_lines():
    text = "# c\n\n" + HEAD + "\n  \n" + row("F001") + "\n  # c2\n" + row("F002") + "\r\n"
    out = load_recordings(text)
    assert [r["file_id"] for r in out["records"]] == ["F001", "F002"] and out["invalid"] == []


def test_header_mismatch_raises():
    with pytest.raises(ValueError):
        load_recordings("file_id\tfile_name\tsize_mb\tduration_sec\trecorded_at\tchannel\ttitle\n" + row("F001") + "\n")


def test_missing_header_raises():
    with pytest.raises(ValueError):
        load_recordings("")


def test_column_count():
    out = load_recordings(tsv(row("F001"), row("F002") + "\textra"))
    assert out["invalid"] == [{"line": 3, "reason": "column_count"}]


def test_duplicate_id_rules():
    out = load_recordings(tsv(row("A", size="x"), row("A"), row("A"), row("")))
    assert out["invalid"] == [{"line": 2, "reason": "bad_size"}, {"line": 4, "reason": "duplicate_id"},
                              {"line": 5, "reason": "duplicate_id"}]


def test_bad_size_duration_datetime():
    out = load_recordings(tsv(row("A", size="0"), row("B", size="inf"), row("C", duration="1.5"),
                              row("D", duration="0"), row("E", at="2026-02-30 21:00"), row("F", at="2026-01-05 9:00"),
                              row("G", size="0.5", duration="45", at="2028-02-29 23:59")))
    assert [i["reason"] for i in out["invalid"]] == ["bad_size", "bad_size", "bad_duration", "bad_duration",
                                                     "bad_datetime", "bad_datetime"]
    assert [r["file_id"] for r in out["records"]] == ["G"]


def test_empty_title():
    assert load_recordings(tsv(row("A", title="  ")))["invalid"] == [{"line": 2, "reason": "empty_title"}]


def test_bad_fingerprint():
    out = load_recordings(tsv(row("A", fp="abc"), row("B", fp="abcd:"), row("C", fp="abcg"), row("D", fp="abcd:12345"),
                              row("E", fp="ABCD:0000")))
    assert out["invalid"] == [{"line": n, "reason": "bad_fingerprint"} for n in (2, 3, 4, 5)]
    assert out["records"][0]["fingerprint"] == ["abcd", "0000"]


def test_bad_protected():
    out = load_recordings(tsv(row("A", protected="2"), row("B", protected="yes"), row("C", protected="1")))
    assert out["invalid"] == [{"line": 2, "reason": "bad_protected"}, {"line": 3, "reason": "bad_protected"}]


def test_first_reason_wins():
    out = load_recordings(tsv(row("A", title=" ", fp="zz", protected="9"), row("B", fp="zz", protected="9"),
                              row("C", protected="9")))
    assert [i["reason"] for i in out["invalid"]] == ["empty_title", "bad_fingerprint", "bad_protected"]


def test_normalize_title():
    assert normalize_title("ＮＨＫ　スペシャル") == {"base": "nhk スペシャル", "episode": None, "rerun": False}
    assert normalize_title("[再]ドラマ　第３話") == {"base": "ドラマ", "episode": 3, "rerun": True}
    assert normalize_title("ドラマ（再） #12") == {"base": "ドラマ", "episode": 12, "rerun": True}
    assert normalize_title("【再】Drama Ep.4") == {"base": "drama", "episode": 4, "rerun": True}
    assert normalize_title("drama EP07")["episode"] == 7


def test_normalize_first_episode_and_tags():
    assert normalize_title("ドラマ 第3話 #5")["base"] == "ドラマ #5"
    assert normalize_title("[字]ニュース【終】")["base"] == "ニュース"
    assert normalize_title("[字幕版]ドラマ")["base"] == "[字幕版]ドラマ"


def test_title_duplicate_and_tolerance():
    assert ids(find_duplicates(tsv(row("A", "x", 1800), row("B", "x", 1920), row("C", "x", 2041)))) == [["A", "B"]]
    assert ids(find_duplicates(tsv(row("A", "x", 1800), row("B", "x", 1900), row("C", "x", 2000)))) == [["A", "B", "C"]]
    assert ids(find_duplicates(tsv(row("A", "x", 1800), row("B", "x", 1860)), {"tolerance_sec": 59})) == []


def test_title_episode_must_match():
    assert ids(find_duplicates(tsv(row("A", "ドラマ 第1話"), row("B", "ドラマ #2"), row("C", "ドラマ")))) == []
    assert ids(find_duplicates(tsv(row("A", "[再]ドラマ 第1話"), row("B", "ドラマ #1[字]")))) == [["A", "B"]]


def test_fingerprint_duplicate():
    result = find_duplicates(tsv(row("A", "x", 1800, fp=FP), row("B", "全然違う", 3600, fp=FP)))
    assert ids(result) == [["A", "B"]] and group(result)["reasons"] == ["fingerprint"]


def test_fingerprint_threshold_boundary():
    a = "aaaa:bbbb:cccc:dddd:eeee"
    b = "aaaa:bbbb:cccc:1111:2222"  # 3/5 = 0.6
    assert ids(find_duplicates(tsv(row("A", "x", fp=a), row("B", "y", fp=b)))) == [["A", "B"]]
    assert ids(find_duplicates(tsv(row("A", "x", fp=a), row("B", "y", fp=b)), {"fingerprint_threshold": 0.61})) == []


def test_fingerprint_min_segments():
    small = "aaaa:bbbb"
    assert ids(find_duplicates(tsv(row("A", "x", fp=small), row("B", "y", fp=small)))) == []
    assert ids(find_duplicates(tsv(row("A", "x", fp=small), row("B", "y", fp=small)), {"min_segments": 2})) == [["A", "B"]]
    assert ids(find_duplicates(tsv(row("A", "x", fp=""), row("B", "y", fp="")), {"min_segments": 1})) == []


def test_fingerprint_uses_sets():
    a = "aaaa:bbbb:cccc"
    b = "aaaa:aaaa:aaaa:1111:2222:3333"  # 集合 {aaaa,1111,2222,3333}: 共通1 / min(3,4) = 0.33
    assert ids(find_duplicates(tsv(row("A", "x", fp=a), row("B", "y", fp=b)))) == []
    c = "aaaa:bbbb:bbbb:cccc"  # 集合3要素: 共通3/3
    assert ids(find_duplicates(tsv(row("A", "x", fp=a), row("C", "y", fp=c)))) == [["A", "C"]]
    d = "aaaa:bbbb:9999:8888:7777:6666"  # 共通2 / min(3,6) = 0.67
    assert ids(find_duplicates(tsv(row("A", "x", fp=a), row("D", "y", fp=d)))) == [["A", "D"]]


def test_transitive_merge_across_kinds():
    result = find_duplicates(tsv(row("A", "ドラマ", 1800), row("B", "ドラマ", 1850, fp=FP), row("C", "別名", 3000, fp=FP),
                                 row("D", "別名", 9000)))
    assert ids(result) == [["A", "B", "C"]]
    assert group(result)["reasons"] == ["title", "fingerprint"]


def test_reasons():
    both = find_duplicates(tsv(row("A", "x", fp=FP), row("B", "x", fp=FP)))
    assert group(both)["reasons"] == ["title", "fingerprint"]
    title = find_duplicates(tsv(row("A", "x"), row("B", "x")))
    assert group(title)["reasons"] == ["title"]


def test_keeper_prefer_channels():
    text = tsv(row("A", "x", 1800, channel="NHK"), row("B", "x", 1900, channel="BS1"), row("C", "x", 1850, channel="BSP"))
    assert group(find_duplicates(text, {"prefer_channels": ["BSP", "BS1"]}))["keep"] == ["C"]
    assert group(find_duplicates(text, {"prefer_channels": ["NHK"]}))["keep"] == ["A"]
    assert group(find_duplicates(text, {"prefer_channels": ["ETV"]}))["keep"] == ["B"]
    assert group(find_duplicates(text))["keep"] == ["B"]


def test_keeper_duration_then_size():
    text = tsv(row("A", "x", 1800, size="900"), row("B", "x", 1800, size="1000"), row("C", "x", 1790, size="5000"))
    g = group(find_duplicates(text))
    assert (g["keep"], g["delete"]) == (["B"], ["A", "C"])


def test_keeper_rerun_then_time_then_id():
    rerun = tsv(row("A", "[再]x", at="2026-01-01 10:00"), row("B", "x", at="2026-01-09 10:00"))
    assert group(find_duplicates(rerun))["keep"] == ["B"]
    time = tsv(row("A", "x", at="2026-01-09 10:00"), row("B", "x", at="2026-01-01 10:00"))
    assert group(find_duplicates(time))["keep"] == ["B"]
    same = tsv(row("F2", "x"), row("F10", "x"), row("F3", "x"))
    assert group(find_duplicates(same))["keep"] == ["F10"]


def test_protected_kept():
    text = tsv(row("A", "x", 1800, protected="1"), row("B", "x", 1900), row("C", "x", 1850, protected="1"),
               row("D", "x", 1700))
    g = group(find_duplicates(text))
    assert (g["keep"], g["delete"]) == (["A", "B", "C"], ["D"])


def test_protected_still_grouped():
    text = tsv(row("A", "x", 1800, protected="1"), row("B", "x", 1800, protected="1"))
    g = group(find_duplicates(text))
    assert g["file_ids"] == ["A", "B"] and g["keep"] == ["A", "B"] and g["delete"] == []


def test_result_shape_and_order():
    result = find_duplicates(tsv(row("F9", "b"), row("F5", "a"), row("F1", "b"), row("F7", "a"), row("F10", "a"),
                                 row("F3", "c")))
    assert result["groups"] == [
        {"group_id": "G1", "file_ids": ["F1", "F9"], "reasons": ["title"], "keep": ["F1"], "delete": ["F9"]},
        {"group_id": "G2", "file_ids": ["F10", "F5", "F7"], "reasons": ["title"], "keep": ["F10"],
         "delete": ["F5", "F7"]}]


def test_result_invalid():
    text = tsv(row("A", "x"), row("B", "x", fp="zz"), row("C", "y"))
    result = find_duplicates(text)
    assert result["invalid"] == load_recordings(text)["invalid"] == [{"line": 3, "reason": "bad_fingerprint"}]
    assert result["groups"] == []


def test_stats():
    text = tsv(row("A", "x", size="100.5"), row("B", "x", size="200.25", duration=1700), row("C", "x", size="50", protected="1"),
               row("D", "y", size="10"), row("E", "y", size="20"), row("F", "z"), row("G", "z", duration="0"))
    assert find_duplicates(text)["stats"] == {"records": 6, "invalid": 1, "groups": 2, "duplicate_files": 3,
                                              "delete_files": 2, "delete_mb": 210.2}


def test_delete_mb_rounding():
    text = tsv(row("A", "x", size="3000"), row("B", "x", size="0.04"), row("C", "x", size="0.03"))
    assert find_duplicates(text)["stats"]["delete_mb"] == 0.1


def test_render_summary():
    text = tsv(row("F1", "a", size="300"), row("F2", "b", fp=FP), row("F3", "a", size="200.5"), row("F4", "zz", fp=FP),
               row("F5", "a", size="100", protected="1"), row("F6", "q", size="0"))
    assert render_summary(find_duplicates(text)) == (
        "重複のまとまり: 2件\n削除候補: 2件（1200.5 MB）\n無効な行: 1件\n"
        "G1: 残す F1, F5 / 削除 F3（理由: title）\n"
        "G2: 残す F2 / 削除 F4（理由: fingerprint）\n")


def test_render_summary_no_delete_and_empty():
    both = find_duplicates(tsv(row("A", "x", size="100", protected="1"), row("B", "x", size="10", protected="1")))
    assert render_summary(both) == "重複のまとまり: 1件\n削除候補: 0件（0.0 MB）\n無効な行: 0件\nG1: 残す A, B / 削除 なし（理由: title）\n"
    assert render_summary(find_duplicates(tsv(row("A")))) == "重複のまとまり: 0件\n削除候補: 0件（0.0 MB）\n無効な行: 0件\n"


def test_render_summary_matches_result():
    result = {"groups": [{"group_id": "G1", "file_ids": ["X", "Y"], "reasons": ["title", "fingerprint"],
                          "keep": ["Y"], "delete": ["X"]}],
              "invalid": [], "stats": {"records": 2, "invalid": 0, "groups": 1, "duplicate_files": 1,
                                       "delete_files": 1, "delete_mb": 1234.0}}
    assert render_summary(result) == ("重複のまとまり: 1件\n削除候補: 1件（1234.0 MB）\n無効な行: 0件\n"
                                      "G1: 残す Y / 削除 X（理由: title, fingerprint）\n")


def test_validate_config_ok():
    assert validate_config({}) == []
    assert validate_config({"tolerance_sec": 0, "fingerprint_threshold": 1, "min_segments": 1,
                            "prefer_channels": ["NHK", "BS1"]}) == []
    assert validate_config({"fingerprint_threshold": 0.5, "prefer_channels": []}) == []


def test_validate_config_errors():
    assert validate_config({"tolerance_sec": -1}) == ["tolerance_sec:invalid"]
    assert validate_config({"tolerance_sec": True}) == ["tolerance_sec:invalid"]
    assert validate_config({"tolerance_sec": 1.5}) == ["tolerance_sec:invalid"]
    assert validate_config({"fingerprint_threshold": 0}) == ["fingerprint_threshold:invalid"]
    assert validate_config({"fingerprint_threshold": 1.01}) == ["fingerprint_threshold:invalid"]
    assert validate_config({"fingerprint_threshold": False}) == ["fingerprint_threshold:invalid"]
    assert validate_config({"min_segments": 0}) == ["min_segments:invalid"]
    assert validate_config({"prefer_channels": "NHK"}) == ["prefer_channels:invalid"]
    assert validate_config({"prefer_channels": ["NHK", "NHK"]}) == ["prefer_channels:invalid"]
    assert validate_config({"prefer_channels": ["NHK", " "]}) == ["prefer_channels:invalid"]
    assert validate_config({"colour": 1, "min_segments": "3", "tolerance_sec": 5}) == ["unknown_key:colour",
                                                                                    "min_segments:invalid"]


def test_validate_config_not_dict():
    assert validate_config(["tolerance_sec"]) == ["config:not_dict"]
    assert validate_config(None) == ["config:not_dict"]


def test_find_duplicates_rejects_bad_config():
    with pytest.raises(ValueError, match="unknown_key:colour, tolerance_sec:invalid"):
        find_duplicates(tsv(row("A")), {"colour": 1, "tolerance_sec": -5})


def test_find_duplicates_defaults():
    text = tsv(row("A", "x", 1800, fp="aaaa:bbbb:cccc"), row("B", "x", 1920), row("C", "y", 5000, fp="aaaa:1111:9999"))
    assert ids(find_duplicates(text)) == [["A", "B"]]
    assert ids(find_duplicates(text, None)) == ids(find_duplicates(text, {})) == [["A", "B"]]
    assert ids(find_duplicates(text, {"fingerprint_threshold": 0.3})) == [["A", "B", "C"]]
    assert ids(find_duplicates(text, {"tolerance_sec": 119})) == []
    assert ids(find_duplicates(text, {"tolerance_sec": 119, "min_segments": 4, "fingerprint_threshold": 0.3})) == []
