import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from srt_doctor import check_file, check_text, main, parse_timestamp

GOOD = """1
00:00:01,000 --> 00:00:03,000
Hello there.

2
00:00:04,000 --> 00:00:06,500
Second cue, two lines
of subtitle text.
"""


def severities(problems):
    return [p.severity for p in problems]


def test_parse_timestamp_basic():
    assert parse_timestamp("00:00:01,000") == 1000
    assert parse_timestamp("01:02:03,500") == 3723500
    assert parse_timestamp("00:00:00,042") == 42


def test_parse_timestamp_dot_separator_and_short_fraction():
    assert parse_timestamp("00:00:01.5") == 1500
    assert parse_timestamp("00:00:01,25") == 1250


def test_parse_timestamp_rejects_garbage():
    assert parse_timestamp("00:00:61,000") is None
    assert parse_timestamp("aa:bb:cc,ddd") is None
    assert parse_timestamp("00:00:01") is None
    assert parse_timestamp("") is None


def test_clean_file_has_no_problems():
    problems, cues = check_text(GOOD)
    assert problems == []
    assert cues == 2


def test_bom_and_crlf_accepted():
    problems, cues = check_text("\ufeff" + GOOD.replace("\n", "\r\n"))
    assert problems == []
    assert cues == 2


def test_empty_text_is_error():
    problems, cues = check_text("   \n")
    assert cues == 0
    assert severities(problems) == ["error"]


def test_wrong_cue_number():
    bad = GOOD.replace("2\n00:00:04", "5\n00:00:04")
    problems, _ = check_text(bad)
    assert any("expected 2" in p.message for p in problems)


def test_non_numeric_index():
    bad = "one\n00:00:01,000 --> 00:00:03,000\nHi.\n"
    problems, _ = check_text(bad)
    assert any("not a cue number" in p.message for p in problems)


def test_missing_timing_line():
    bad = "1\nHello there.\n"
    problems, _ = check_text(bad)
    assert any("not a timing line" in p.message for p in problems)


def test_bad_timestamps():
    bad = "1\n00:00:99,000 --> soon\nHi.\n"
    problems, _ = check_text(bad)
    assert any("bad start timestamp" in p.message for p in problems)
    assert any("bad end timestamp" in p.message for p in problems)


def test_end_not_after_start():
    bad = "1\n00:00:03,000 --> 00:00:03,000\nHi.\n"
    problems, _ = check_text(bad)
    assert any("not after start" in p.message for p in problems)


def test_overlap_is_error():
    bad = ("1\n00:00:01,000 --> 00:00:05,000\nFirst.\n\n"
           "2\n00:00:04,000 --> 00:00:06,000\nSecond.\n")
    problems, _ = check_text(bad)
    assert any("overlaps" in p.message for p in problems)


def test_out_of_order_is_error():
    bad = ("1\n00:00:05,000 --> 00:00:07,000\nFirst.\n\n"
           "2\n00:00:01,000 --> 00:00:02,000\nSecond.\n")
    problems, _ = check_text(bad)
    assert any("before the previous cue starts" in p.message for p in problems)


def test_empty_cue_text_is_error():
    bad = "1\n00:00:01,000 --> 00:00:03,000\n"
    problems, _ = check_text(bad)
    assert any("no text" in p.message for p in problems)


def test_short_cue_warns():
    bad = "1\n00:00:01,000 --> 00:00:01,100\nHi.\n"
    problems, _ = check_text(bad)
    assert severities(problems) == ["warning"]
    assert any("duration" in p.message for p in problems)


def test_long_cue_warns():
    bad = "1\n00:00:01,000 --> 00:00:30,000\nHi.\n"
    problems, _ = check_text(bad)
    assert any("over 10000 ms" in p.message for p in problems)


def test_long_line_warns():
    bad = "1\n00:00:01,000 --> 00:00:03,000\n" + "x" * 60 + "\n"
    problems, _ = check_text(bad)
    assert any("characters" in p.message for p in problems)


def test_too_many_lines_warns():
    bad = ("1\n00:00:01,000 --> 00:00:03,000\n"
           "line one\nline two\nline three\n")
    problems, _ = check_text(bad)
    assert any("text lines" in p.message for p in problems)


def test_single_line_block_is_error():
    problems, _ = check_text("1\n")
    assert any("fewer than 2 lines" in p.message for p in problems)


def test_timing_line_with_position_suffix_ok():
    ok = "1\n00:00:01,000 --> 00:00:03,000 X1:10 X2:600\nHi.\n"
    problems, _ = check_text(ok)
    assert problems == []


def test_check_file_missing(tmp_path):
    problems, cues, fatal = check_file(str(tmp_path / "nope.srt"))
    assert fatal is not None
    assert cues == 0


def test_check_file_empty(tmp_path):
    p = tmp_path / "empty.srt"
    p.write_bytes(b"")
    _, _, fatal = check_file(str(p))
    assert fatal == "file is empty"


def test_check_file_good(tmp_path):
    p = tmp_path / "good.srt"
    p.write_text(GOOD, encoding="utf-8")
    problems, cues, fatal = check_file(str(p))
    assert fatal is None
    assert problems == []
    assert cues == 2


def test_cli_exit_zero_on_clean(tmp_path, capsys):
    p = tmp_path / "good.srt"
    p.write_text(GOOD, encoding="utf-8")
    assert main([str(p)]) == 0
    assert "2 cues, 0 errors, 0 warnings" in capsys.readouterr().out


def test_cli_exit_one_on_errors(tmp_path):
    p = tmp_path / "bad.srt"
    p.write_text("1\n00:00:03,000 --> 00:00:01,000\nHi.\n", encoding="utf-8")
    assert main([str(p)]) == 1


def test_cli_exit_two_on_missing(tmp_path):
    assert main([str(tmp_path / "nope.srt")]) == 2


def test_cli_warning_not_failure_without_strict(tmp_path):
    p = tmp_path / "warn.srt"
    p.write_text("1\n00:00:01,000 --> 00:00:01,100\nHi.\n", encoding="utf-8")
    assert main([str(p)]) == 0
    assert main(["--strict", str(p)]) == 1


def test_cli_json_output(tmp_path, capsys):
    p = tmp_path / "good.srt"
    p.write_text(GOOD, encoding="utf-8")
    assert main(["--format", "json", str(p)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["files"][0]["cues"] == 2
    assert data["files"][0]["problems"] == []


def test_cli_multiple_files_worst_exit_wins(tmp_path):
    good = tmp_path / "good.srt"
    good.write_text(GOOD, encoding="utf-8")
    bad = tmp_path / "bad.srt"
    bad.write_text("x\n", encoding="utf-8")
    assert main([str(good), str(bad)]) == 1
    assert main([str(good), str(tmp_path / "gone.srt")]) == 2
