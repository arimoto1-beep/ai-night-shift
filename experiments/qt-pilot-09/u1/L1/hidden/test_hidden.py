"""QT-P09 U1 L1 の隠しテスト（採点用。実験用AIには見せない）。REQUIREMENTS は試験 → 要件ID。"""

import pytest

from dupfinder import find_duplicates, load_recordings, normalize_title, render_list

REQUIREMENTS = {
    "test_api_importable": ["R1"],
    "test_record_fields": ["R2"],
    "test_values_are_stripped": ["R2"],
    "test_records_keep_input_order": ["R2"],
    "test_skip_blank_and_comment_lines": ["R3"],
    "test_header_mismatch_raises": ["R3"],
    "test_missing_header_raises": ["R3"],
    "test_crlf_input": ["R3"],
    "test_column_count": ["R4"],
    "test_duplicate_and_empty_id": ["R4"],
    "test_duplicate_id_ignores_invalid_rows": ["R4"],
    "test_bad_size": ["R4"],
    "test_bad_duration": ["R4"],
    "test_bad_datetime": ["R4"],
    "test_empty_title": ["R4"],
    "test_first_reason_wins": ["R4"],
    "test_line_numbers_count_skipped_lines": ["R4"],
    "test_normalize_fullwidth": ["R5"],
    "test_normalize_rerun": ["R5"],
    "test_normalize_episode_patterns": ["R5"],
    "test_normalize_first_episode_only": ["R5"],
    "test_normalize_tags": ["R5"],
    "test_normalize_whitespace_and_case": ["R5"],
    "test_basic_duplicate": ["R6"],
    "test_tolerance_boundary": ["R6"],
    "test_episode_must_match": ["R6"],
    "test_transitive_grouping": ["R6"],
    "test_custom_tolerance": ["R6"],
    "test_normalized_titles_are_compared": ["R5", "R6"],
    "test_result_order_and_ids": ["R7"],
    "test_result_invalid_and_exclusion": ["R4", "R7"],
    "test_stats": ["R8"],
    "test_render_list": ["R9"],
    "test_render_list_empty": ["R9"],
}

HEAD = "file_id\tfile_name\tsize_mb\tduration_sec\trecorded_at\tchannel\ttitle"


def row(fid, title="番組", duration=1800, size="1000", at="2026-01-05 21:00", channel="NHK", name=None):
    return "\t".join([fid, name if name is not None else f"{fid}.ts", str(size), str(duration), at, channel, title])


def tsv(*rows):
    return "\n".join([HEAD, *rows]) + "\n"


def ids(result):
    return [g["file_ids"] for g in result["groups"]]


def test_api_importable():
    import dupfinder
    for name in ("load_recordings", "normalize_title", "find_duplicates", "render_list"):
        assert callable(getattr(dupfinder, name))


def test_record_fields():
    out = load_recordings(tsv(row("F001", "ニュース", 1800, "1234.5", name="news.ts")))
    assert out == {"records": [{"file_id": "F001", "file_name": "news.ts", "size_mb": 1234.5, "duration_sec": 1800,
                                "recorded_at": "2026-01-05 21:00", "channel": "NHK", "title": "ニュース"}],
                   "invalid": []}
    assert isinstance(out["records"][0]["size_mb"], float)
    assert isinstance(out["records"][0]["duration_sec"], int)


def test_values_are_stripped():
    line = "\t".join([" F002 ", " a.ts ", " 700 ", " 1500 ", " 2026-01-05 21:00 ", " BS1 ", "  ドラマ  "])
    rec = load_recordings(tsv(line))["records"][0]
    assert rec == {"file_id": "F002", "file_name": "a.ts", "size_mb": 700.0, "duration_sec": 1500,
                   "recorded_at": "2026-01-05 21:00", "channel": "BS1", "title": "ドラマ"}


def test_records_keep_input_order():
    out = load_recordings(tsv(row("F003"), row("F001"), row("F002")))
    assert [r["file_id"] for r in out["records"]] == ["F003", "F001", "F002"]


def test_skip_blank_and_comment_lines():
    text = "# 先頭のコメント\n\n" + HEAD + "\n  \n" + row("F001") + "\n   # 途中のコメント\n" + row("F002") + "\n"
    out = load_recordings(text)
    assert [r["file_id"] for r in out["records"]] == ["F001", "F002"]
    assert out["invalid"] == []


def test_header_mismatch_raises():
    with pytest.raises(ValueError):
        load_recordings("file_id\tfile_name\tduration_sec\tsize_mb\trecorded_at\tchannel\ttitle\n" + row("F001") + "\n")


def test_missing_header_raises():
    with pytest.raises(ValueError):
        load_recordings("# コメントだけ\n\n")


def test_crlf_input():
    out = load_recordings((HEAD + "\r\n" + row("F001") + "\r\n"))
    assert out["records"][0]["title"] == "番組" and out["invalid"] == []


def test_column_count():
    out = load_recordings(tsv(row("F001"), "F002\tb.ts\t100\t1800\t2026-01-05 21:00\tNHK"))
    assert out["invalid"] == [{"line": 3, "reason": "column_count"}]
    assert len(out["records"]) == 1


def test_duplicate_and_empty_id():
    out = load_recordings(tsv(row("F001"), row("F001"), row("")))
    assert out["invalid"] == [{"line": 3, "reason": "duplicate_id"}, {"line": 4, "reason": "duplicate_id"}]


def test_duplicate_id_ignores_invalid_rows():
    out = load_recordings(tsv(row("F001", size="abc"), row("F001")))
    assert out["invalid"] == [{"line": 2, "reason": "bad_size"}]
    assert [r["file_id"] for r in out["records"]] == ["F001"]


def test_bad_size():
    out = load_recordings(tsv(row("A", size="0"), row("B", size="-5"), row("C", size="abc"), row("D", size="inf"),
                              row("E", size="0.5")))
    assert out["invalid"] == [{"line": n, "reason": "bad_size"} for n in (2, 3, 4, 5)]
    assert out["records"][0]["size_mb"] == 0.5


def test_bad_duration():
    out = load_recordings(tsv(row("A", duration="12.5"), row("B", duration="0"), row("C", duration="x"),
                              row("D", duration="-30"), row("E", duration="45")))
    assert out["invalid"] == [{"line": n, "reason": "bad_duration"} for n in (2, 3, 4, 5)]
    assert out["records"][0]["duration_sec"] == 45


def test_bad_datetime():
    out = load_recordings(tsv(row("A", at="2026-02-30 21:00"), row("B", at="2026/01/05 21:00"),
                              row("C", at="2026-01-05 21:00:00"), row("D", at="2026-01-05 24:00"),
                              row("E", at="2028-02-29 23:59")))
    assert out["invalid"] == [{"line": n, "reason": "bad_datetime"} for n in (2, 3, 4, 5)]
    assert out["records"][0]["file_id"] == "E"


def test_empty_title():
    out = load_recordings(tsv(row("A", title="   "), row("B", title="x")))
    assert out["invalid"] == [{"line": 2, "reason": "empty_title"}]


def test_first_reason_wins():
    out = load_recordings(tsv(row("A"), row("A", size="0", duration="0", at="bad", title=" "),
                              row("B", size="0", duration="0", at="bad", title=" "),
                              row("C", duration="0", at="bad", title=" "), row("D", at="bad", title=" ")))
    assert [i["reason"] for i in out["invalid"]] == ["duplicate_id", "bad_size", "bad_duration", "bad_datetime"]


def test_line_numbers_count_skipped_lines():
    text = "# c\n" + HEAD + "\n\n# c2\n" + row("A", size="x") + "\n"
    assert load_recordings(text)["invalid"] == [{"line": 5, "reason": "bad_size"}]


def test_normalize_fullwidth():
    assert normalize_title("ＮＨＫ　スペシャル") == {"base": "nhk スペシャル", "episode": None, "rerun": False}


def test_normalize_rerun():
    for title in ("[再]ドラマ", "ドラマ（再）", "【再】ドラマ", "ドラマ［再］"):
        assert normalize_title(title) == {"base": "ドラマ", "episode": None, "rerun": True}, title
    assert normalize_title("再会")["rerun"] is False


def test_normalize_episode_patterns():
    assert normalize_title("ドラマ 第3話") == {"base": "ドラマ", "episode": 3, "rerun": False}
    assert normalize_title("ドラマ #12")["episode"] == 12
    assert normalize_title("Drama EP.4") == {"base": "drama", "episode": 4, "rerun": False}
    assert normalize_title("Drama ep7")["episode"] == 7
    assert normalize_title("ドラマ　第１２話")["episode"] == 12
    assert normalize_title("ドラマ第05話") == {"base": "ドラマ", "episode": 5, "rerun": False}


def test_normalize_first_episode_only():
    assert normalize_title("ドラマ 第3話 #5") == {"base": "ドラマ #5", "episode": 3, "rerun": False}


def test_normalize_tags():
    assert normalize_title("[字]ニュース[新]")["base"] == "ニュース"
    assert normalize_title("【終】ドラマ")["base"] == "ドラマ"
    assert normalize_title("[字幕版]ドラマ")["base"] == "[字幕版]ドラマ"
    assert normalize_title("ニュース[字]7")["base"] == "ニュース 7"


def test_normalize_whitespace_and_case():
    assert normalize_title("  Hello   World  ")["base"] == "hello world"


def test_basic_duplicate():
    result = find_duplicates(tsv(row("F001", "ドラマ", 1800), row("F002", "ドラマ", 1860), row("F003", "別", 1800)))
    assert ids(result) == [["F001", "F002"]]


def test_tolerance_boundary():
    assert ids(find_duplicates(tsv(row("A", "x", 1800), row("B", "x", 1920)))) == [["A", "B"]]
    assert ids(find_duplicates(tsv(row("A", "x", 1800), row("B", "x", 1921)))) == []


def test_episode_must_match():
    assert ids(find_duplicates(tsv(row("A", "ドラマ 第1話"), row("B", "ドラマ 第2話")))) == []
    assert ids(find_duplicates(tsv(row("A", "ドラマ 第1話"), row("B", "ドラマ")))) == []
    assert ids(find_duplicates(tsv(row("A", "映画"), row("B", "映画")))) == [["A", "B"]]


def test_transitive_grouping():
    result = find_duplicates(tsv(row("A", "x", 1800), row("B", "x", 1900), row("C", "x", 2000), row("D", "x", 2300)))
    assert ids(result) == [["A", "B", "C"]]


def test_custom_tolerance():
    text = tsv(row("A", "x", 1800), row("B", "x", 1860))
    assert ids(find_duplicates(text, {"tolerance_sec": 10})) == []
    assert ids(find_duplicates(text, {"tolerance_sec": 60})) == [["A", "B"]]
    assert ids(find_duplicates(text, {})) == [["A", "B"]]
    assert ids(find_duplicates(text, None)) == [["A", "B"]]


def test_normalized_titles_are_compared():
    result = find_duplicates(tsv(row("A", "[再]ドラマ 第3話"), row("B", "ドラマ　＃３"), row("C", "ＤＲＡＭＡ ep3"),
                                 row("D", "drama #3[字]")))
    assert ids(result) == [["A", "B"], ["C", "D"]]


def test_result_order_and_ids():
    result = find_duplicates(tsv(row("F9", "b"), row("F5", "a"), row("F1", "b"), row("F7", "a"), row("F3", "c"),
                                 row("F10", "a")))
    assert result["groups"] == [{"group_id": "G1", "file_ids": ["F1", "F9"]},
                                {"group_id": "G2", "file_ids": ["F10", "F5", "F7"]}]


def test_result_invalid_and_exclusion():
    text = tsv(row("A", "x"), row("B", "x", size="0"), row("C", "y"))
    result = find_duplicates(text)
    assert result["invalid"] == load_recordings(text)["invalid"] == [{"line": 3, "reason": "bad_size"}]
    assert result["groups"] == []


def test_stats():
    text = tsv(row("A", "x"), row("B", "x"), row("C", "x"), row("D", "y"), row("E", "y"), row("F", "z"),
               row("G", "z", duration="0"))
    assert find_duplicates(text)["stats"] == {"records": 6, "invalid": 1, "groups": 2, "duplicate_files": 3}


def test_render_list():
    result = find_duplicates(tsv(row("F1", "a"), row("F2", "b"), row("F3", "a"), row("F4", "b"), row("F5", "b")))
    assert render_list(result) == "重複のまとまり: 2件\nG1: F1, F3\nG2: F2, F4, F5\n"


def test_render_list_empty():
    assert render_list(find_duplicates(tsv(row("A", "a")))) == "重複のまとまり: 0件\n"
