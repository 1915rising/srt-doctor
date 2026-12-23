# srt-doctor

A stdlib-only Python CLI that sanity-checks SubRip (.srt) subtitle files.

Subtitle files fail quietly: a renumbered cue, a timestamp typed with the
wrong separator, two cues that overlap by a frame. Players and editors
each react differently, and the problem usually surfaces far from where
it was introduced. srt-doctor reads an .srt file and reports the
structural problems up front, with cue numbers, before anything tries
to play it.

## What it checks

Errors (fail the run):

- File is empty, or a cue block has fewer than 2 lines
- First line of a block is not a cue number, or cue numbers are not
  sequential starting at 1
- Second line of a block is not a `start --> end` timing line
- Start or end timestamp does not match `HH:MM:SS,mmm`
  (a `.` separator and 1 to 3 fraction digits are also accepted)
- End time is not after the start time
- A cue starts before the previous cue starts, or overlaps it
- A cue has no text

Warnings (fail only under `--strict`):

- Cue duration under 300 ms or over 10000 ms
- A text line longer than 42 characters
- A cue with more than 2 text lines

## Usage

```
python3 srt_doctor.py movie.srt
python3 srt_doctor.py --strict movie.srt other.srt
python3 srt_doctor.py --format json movie.srt
```

Sample output:

```
movie.srt: error: cue 4: cue overlaps the previous cue
movie.srt: warning: cue 7: cue duration is 120 ms, under 300 ms
movie.srt: 12 cues, 1 errors, 1 warnings
```

## Exit codes

- `0`: no errors (warnings may still print)
- `1`: errors found in a readable file, or warnings under `--strict`
- `2`: an input file is missing, empty, or unreadable

## Tested envelope and limitations

- Pure Python 3 standard library. No dependencies for the tool itself.
  The test suite uses pytest.
- Tested against synthetic fixtures built by the test suite: one clean
  multi-cue file plus one case per defect class listed above, the CLI
  exit codes, strict mode, and JSON output. It has not been run against
  a large catalogue of real-world subtitle files.
- It checks timing and structure only. It does not check spelling,
  translation quality, HTML or styling tags inside cue text, WebVTT
  files, or other subtitle formats.
- Position metadata after the end timestamp on a timing line
  (for example `X1:10 X2:600`) is accepted and ignored.
- Files are decoded as UTF-8 (a byte order mark is fine), falling back
  to Latin-1, matching how most .srt files in the wild are stored.
- It reads files only. It does not modify, renumber, retime, or repair
  subtitle files.

## Tests

```
python3 -m pytest tests
```

## License

MIT. See LICENSE.
