#!/usr/bin/env python3
"""srt-doctor: sanity-check SubRip (.srt) subtitle files.

Checks cue numbering, timestamp syntax, cue ordering, overlaps,
empty cue text, cue durations, and line lengths. Standard library
only. Reads files, never modifies them.

Exit codes:
  0  no errors (warnings may still print)
  1  errors found in a readable file (or warnings under --strict)
  2  input missing, empty, or unreadable
"""

import argparse
import json
import re
import sys

TIMESTAMP_RE = re.compile(
    r"^(\d{1,3}):([0-5]\d):([0-5]\d)[,.](\d{1,3})$"
)
TIMING_LINE_RE = re.compile(r"^(\S+)\s+-->\s+(\S+)(.*)$")

MIN_DURATION_MS = 300
MAX_DURATION_MS = 10000
MAX_LINE_CHARS = 42
MAX_LINES_PER_CUE = 2


class Problem:
    def __init__(self, severity, cue, message):
        self.severity = severity  # "error" or "warning"
        self.cue = cue  # 1-based block position, or None for file level
        self.message = message

    def to_dict(self):
        return {"severity": self.severity, "cue": self.cue,
                "message": self.message}

    def __str__(self):
        where = f"cue {self.cue}" if self.cue is not None else "file"
        return f"{self.severity}: {where}: {self.message}"


def parse_timestamp(text):
    """Return milliseconds for an SRT timestamp, or None if invalid."""
    m = TIMESTAMP_RE.match(text.strip())
    if not m:
        return None
    hours, minutes, seconds, frac = m.groups()
    millis = int(frac.ljust(3, "0"))
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + millis


def split_blocks(text):
    """Split file text into cue blocks separated by blank lines."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = []
    current = []
    for line in text.split("\n"):
        if line.strip() == "":
            if current:
                blocks.append(current)
                current = []
        else:
            current.append(line)
    if current:
        blocks.append(current)
    return blocks


def check_text(text):
    """Check SRT content given as a string. Returns (problems, cue_count)."""
    problems = []
    if text.startswith("\ufeff"):
        text = text[1:]
    if not text.strip():
        problems.append(Problem("error", None, "file is empty"))
        return problems, 0

    blocks = split_blocks(text)
    prev_end = None
    prev_start = None
    for pos, block in enumerate(blocks, start=1):
        if len(block) < 2:
            problems.append(Problem(
                "error", pos,
                "block has fewer than 2 lines (needs an index and a timing line)"))
            continue

        index_line = block[0].strip()
        if not index_line.isdigit():
            problems.append(Problem(
                "error", pos,
                f"first line is not a cue number: {index_line!r}"))
        elif int(index_line) != pos:
            problems.append(Problem(
                "error", pos,
                f"cue number is {int(index_line)}, expected {pos}"))

        timing = TIMING_LINE_RE.match(block[1].strip())
        if not timing:
            problems.append(Problem(
                "error", pos,
                f"second line is not a timing line: {block[1].strip()!r}"))
            continue
        start = parse_timestamp(timing.group(1))
        end = parse_timestamp(timing.group(2))
        if start is None:
            problems.append(Problem(
                "error", pos,
                f"bad start timestamp: {timing.group(1)!r}"))
        if end is None:
            problems.append(Problem(
                "error", pos, f"bad end timestamp: {timing.group(2)!r}"))
        if start is None or end is None:
            continue

        if end <= start:
            problems.append(Problem(
                "error", pos,
                f"end time is not after start time ({timing.group(1)} --> {timing.group(2)})"))
        else:
            duration = end - start
            if duration < MIN_DURATION_MS:
                problems.append(Problem(
                    "warning", pos,
                    f"cue duration is {duration} ms, under {MIN_DURATION_MS} ms"))
            if duration > MAX_DURATION_MS:
                problems.append(Problem(
                    "warning", pos,
                    f"cue duration is {duration} ms, over {MAX_DURATION_MS} ms"))

        if prev_start is not None and start < prev_start:
            problems.append(Problem(
                "error", pos, "cue starts before the previous cue starts"))
        if prev_end is not None and start < prev_end:
            problems.append(Problem(
                "error", pos, "cue overlaps the previous cue"))
        prev_start = start
        if end > start:
            prev_end = end

        text_lines = block[2:]
        if not text_lines or all(not line.strip() for line in text_lines):
            problems.append(Problem("error", pos, "cue has no text"))
        else:
            if len(text_lines) > MAX_LINES_PER_CUE:
                problems.append(Problem(
                    "warning", pos,
                    f"cue has {len(text_lines)} text lines, over {MAX_LINES_PER_CUE}"))
            for line in text_lines:
                if len(line) > MAX_LINE_CHARS:
                    problems.append(Problem(
                        "warning", pos,
                        f"text line is {len(line)} characters, over {MAX_LINE_CHARS}"))

    return problems, len(blocks)


def check_file(path):
    """Check one file. Returns (problems, cue_count, fatal) where fatal
    is a string describing an unreadable input, or None."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        return [], 0, f"cannot read file: {exc.strerror or exc}"
    if not raw:
        return [], 0, "file is empty"
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("latin-1")
        except UnicodeDecodeError:
            return [], 0, "file is not decodable text"
    problems, cues = check_text(text)
    return problems, cues, None


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="srt-doctor",
        description="Sanity-check SubRip (.srt) subtitle files.")
    parser.add_argument("paths", nargs="+", help="SRT files to check")
    parser.add_argument("--strict", action="store_true",
                        help="treat warnings as failures")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="output format (default: text)")
    args = parser.parse_args(argv)

    results = []
    worst = 0
    for path in args.paths:
        problems, cues, fatal = check_file(path)
        if fatal is not None:
            results.append({"path": path, "fatal": fatal, "cues": 0,
                            "problems": []})
            worst = max(worst, 2)
            continue
        errors = sum(1 for p in problems if p.severity == "error")
        warnings = sum(1 for p in problems if p.severity == "warning")
        results.append({"path": path, "fatal": None, "cues": cues,
                        "errors": errors, "warnings": warnings,
                        "problems": [p.to_dict() for p in problems]})
        if errors:
            worst = max(worst, 1)
        elif warnings and args.strict:
            worst = max(worst, 1)

    if args.format == "json":
        print(json.dumps({"files": results}, indent=2))
    else:
        for r in results:
            if r["fatal"] is not None:
                print(f"{r['path']}: fatal: {r['fatal']}")
                continue
            for p in r["problems"]:
                prob = Problem(p["severity"], p["cue"], p["message"])
                print(f"{r['path']}: {prob}")
            print(f"{r['path']}: {r['cues']} cues, "
                  f"{r['errors']} errors, {r['warnings']} warnings")
    return worst


if __name__ == "__main__":
    sys.exit(main())
