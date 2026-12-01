# CLAUDE.md – toolbox format
Project rules and tasks: `github.com/Fresing-nl/ToolBox` (`CLAUDE.md`, `TASKS.md`).

How tools on one PC find each other and hand files to each other. Read `README.md`, then `FORMAT.md`.
First users: **House Planner** (`smholte/house-planner` public, `smholte/house-planner-dev` private) and
**Fresing Render** (`Fresing-nl/CAD-render-animation`). The files they exchange are described by
`Fresing-nl/house-scene-format`; this repository only describes how files travel.

## Rules

- **`v0.1` is tagged** (18 Nov 2026, after the first review – FORMAT.md section 13). From here on: changes only by a
  task, on a branch, reviewed by the leads of the apps that use the format before they are merged and tagged, as in
  `house-scene-format`. `main` is always a reviewed version. Never move a tag.
- Licence: MIT (`LICENSE`). The apps copy code from here (Fresing Render is GPL-3.0-or-later); nothing with a
  licence that forbids that may come in.
- **Until 1.0** any minor version may change anything, and readers take only their own version (FORMAT.md 3.5).
  Say in `CHANGELOG.md` what an app has to change.
- **Every change** updates, in the same commit: `FORMAT.md`, the schemas, `types.json` when a type changes,
  `tools/make_samples.py` and the samples it writes (`python3 tools/make_samples.py`), `check.py` / `tbf/` and their
  tests (a new rule gets a broken-copy test), and `CHANGELOG.md`. `tbf/names.py` `VERSION` follows the format's.
- **Public and made up only.** No real house, machine, customer, path of a real PC or person. Samples come only from
  `tools/make_samples.py`. Workers here never attach `house-planner-dev`.
- Plain Python 3.11+ and PyPI (`requirements.txt`); no Blender, no Node in this repository's tests. The JavaScript
  (`web/toolbox-folder.js`, `trial/`) is one plain file without a build step and is tested in a real Chrome through
  Playwright for Python (`tests/test_web.py`), with the browser's private file system standing in for a picked folder.
- **Two copies must stay equal:** the type list (`types.json` and the `TYPES` block in `web/toolbox-folder.js`) and
  every rule both languages judge (names, times, patterns, rules, reading a zip, checking a job). A change to one
  side changes the other in the same commit; `tests/test_web.py` compares them case by case.
- The format must be writable by a web page (File System Access API), a Blender extension and a small program
  alike. A rule one of them cannot follow is a wrong rule.
- Owner: Sebastian – not a programmer. Plain language, short, results first, no code unless he asks.

## Tests

```bash
python3 tools/make_samples.py --check          # samples/ up to date
python3 check.py samples/Toolbox types.json    # samples valid
python3 -m pytest -q tests                     # the checker, the folder code, and the JavaScript in Chrome
```

On Linux run the last one under `xvfb-run -a` too: `tests/test_real_folder.py` needs Chrome with a window (skipped
without a screen).

GitHub runs the same at every push (`.github/workflows/check.yml`).

## Things learned

- Chrome refuses to give a web page `AppData` (Local and Roaming), `Program Files`, the home folder itself and
  `~/Library`; folders inside the home folder are fine. So the Toolbox folder is `C:\Users\<name>\Toolbox`, not
  `%LOCALAPPDATA%\Toolbox` (checked in Chromium's blocklist, 18 Nov 2026).
- A browser's `latin1` text decoder is really Windows-1252. Rules read the head of a file with every byte of 0x80
  and up as `?`, so JavaScript and Python see the same text.
- Python's `$` also matches before a final line break and JavaScript's does not; `(?…)` groups and `\b`-style escapes
  differ too. Patterns in rules are held to a small common part (FORMAT.md 5.2) and the checker refuses the rest.
- Python's `zipfile` and a hand-written reader disagree on damaged zips (which end record counts, bytes after the
  end, entry counts). Both sides now follow the same few written steps (FORMAT.md 5.2) instead of a library; several
  hundred damaged copies get the same answer in both.
- More places where the two languages differ, all now ruled out or pinned: a bare `.` (JavaScript's skips `\r`),
  `\s` on control characters (Python needs `re.ASCII`), `{,3}` (a count in Python, plain text in JavaScript), `a*+`
  (possessive in Python 3.11+, an error in JavaScript), and a time offset `+01:60` (Python reads it).
- Chrome's permission for a folder belongs to the site (`https://fresing-nl.github.io`), not to one page under it; a move of the Pages address loses it (1 Dec 2026).
- From the first review: a rule must be one **every kind of tool can follow**. A page cannot see where a folder is,
  cannot create a file exclusively, cannot write while it closes, cannot tell a link, and may ask for permission
  only from a click; Blender cannot write while a bake step runs; Windows will not replace a file that is open
  elsewhere. Each of these broke a rule of the draft.
- STEP and IFC files both start with `ISO-10303-21;` – only the `FILE_SCHEMA` line tells them apart.
- JSON-schema messages for "if this then not that" are unreadable; such rules are checked in `tbf/check.py` with a
  plain sentence instead.
- From `house-scene-format`: all the author's tests can pass while an independent reviewer still finds crashes. Give
  the checker to someone who did not write it before the first tag.
- From the first independent review (task 0001 of `smholte/ToolBox`, 18 Nov 2026): more places where the languages
  differ, all now pinned by tests in `tests/test_review.py` and `tests/test_web.py` ("review"). A browser's
  `TextDecoder('utf-8')` drops a byte-order mark at the start unless `ignoreBOM: true`. A plain JavaScript object
  answers `obj['constructor']` and `obj['toString']`: look keys up with `hasOwnProperty`. Python reads past the end
  of the bytes with an error, JavaScript with `undefined` (= 0 after `|`): bound every read. Python 3.11 and newer
  refuse to turn more than 4300 digits into an int (`ValueError`), JavaScript gives `Infinity`. `json.loads` in
  Python 3.12 reads JSON nested thousands deep, and a recursive walk over it then fails: walk without recursion.
  `json.loads` keeps a lone `\ud800` escape, which cannot be written back as UTF-8. Python's `\d` in a schema
  pattern takes Arabic digits too.
- From the owner's PC (task 0010, 20 Nov 2026, Windows 11 build 10.0.26200, Windows PowerShell 5.1, .NET file calls, a normal
  folder under the home folder; `tools/windows-checks.ps1`): all 14 names (`con .txt`, `COM0`, `LPT0`, `COM¹ ² ³`, `LPT¹ ² ³`
  `.txt`, `CONIN$`, `CONOUT$`, `CLOCK$`, `con.txt.txt`, `aux`) made a real file, listed and read back – no device was
  opened. This is what .NET did; other tools (Python, Blender, Edge) were not tried, so the rule stays "refuse these names".
  A 311-character path was written, read and deleted, with "long paths" switched on (`LongPathsEnabled` = 1); with the
  `\\?\` prefix too. Not tested with long paths switched off. `ſ`/`s`, `µ`/`μ`, `ı`/`I` and `é` as one character or `e`+accent
  are all different files on NTFS (two files each). The format still takes each pair as one name, on purpose (0.2, 3.3:
  stricter than Windows is safe).
- From format 0.2 (task 0011, 20 Nov 2026): Python's `upper()` and Chrome's `toUpperCase()` differ for about 55
  characters (Chrome 153 knows Unicode 16, Python 3.13 15.1, Python 3.11 14.0 – yet 3.11 to 3.13 agree with each other
  on every character). So "the same name" uses `capitals()`: only characters below U+0590 whose capital is below
  U+0590 too – the same in both for every character. NFC agrees on every character Python knows; it differs only for
  20 characters of four scripts new in Unicode 16 (above U+105C0). `tests/test_web.py` checks all 1.1 million.
- Taking a job over from another copy: "delete `status.json`, then create it exclusively" let 6 of 8 copies win
  (a slow copy deleted a status another had just written). "Move it aside with a rename" passed 1500 rounds of 8
  copies, yet an independent reviewer forced an order of steps where two copies held the job (the status was missing
  for a moment) and saw it leave a file behind on Windows. What holds: an exclusive lock file `.taking-up`, the
  status read once more, then written over – `status.json` is never missing. Force the worst order of steps in a
  test (monkeypatch), do not trust a stress loop alone.
- Any text a tool passes on (an error message as a status `text`) can hold a line break or a broken character; 3.4
  then makes the whole file unreadable. The reference code cleans such text before it writes (`one_line`).
- From round 2 of format 0.2 (21 Nov 2026): Windows refuses to replace a file another program has open for as long as
  it holds it (Fresing Render measured up to 0.5 s), so a status write may be refused at any time; a job must never
  stop for it (W3). In a browser the same refusal is a `NoModificationAllowedError` while another writer holds the
  file (`createWritable({mode: 'exclusive'})` makes one in a test). On Windows, `open(path, "xb")` on a folder gives
  `PermissionError`, not `FileExistsError` – found by the first run of the tests on `windows-latest`, which now runs
  them at every push (Python 3.11 and 3.13; Blender 5.2 runs 3.13).
- From the router's build on 0.2 (ToolBox task 0005, measured on Windows Server 2025): on NTFS, **Node's** writes and
  deletes are not refused by a program that reads the file (Node opens and renames with POSIX semantics). The refusals
  of section 2 come from **Python and .NET writers**; code in another language may never see one, and must still
  handle it.
- From round 3 of format 0.2 (29 Nov 2026): Chrome's `getFileHandle(name, {create: true})` puts an **empty file** on
  disk at once; `createWritable()` swaps the content in at `close()` (an existing file stays whole meanwhile). So a
  new `job.json` is seen empty first – "not there yet", never `bad-job`. A read error that passes through a
  `DecompressionStream` comes out as a plain `TypeError`, the same as broken data: read the bytes first, then
  inflate. A read error must never be swallowed into a verdict (`readDoc` turned it into "broken JSON"). Python's
  `seek()` far past the end is an `OSError` on Linux (from 2**62) – check an offset a file names before seeking.
- Testing the web code on a **real folder** (not the browser's private file system, which writes a new backing file
  at every write instead of replacing the old one, so it cannot show Windows' refusals): drop the folder on the page
  with DevTools' `Input.dispatchDragEvent` (`files: [path]`) and start Chrome **with a window** on a profile whose
  `Preferences` hold `file_system_access_chooser_data` (the path, writable) and `file_system_access_extended_permission`
  ("Allow on every visit") for the page's origin – then `queryPermission` says granted, no click. Headless Chrome
  refuses; neither the DevTools protocol nor a switch or policy grants it. Chrome refuses folders in `AppData`, so on
  Windows the test folder lies under the home folder. `tests/test_real_folder.py`.
