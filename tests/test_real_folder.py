"""web/toolbox-folder.js on a real folder on disk (not the browser's private file system), while a Python program
holds status.json open (round 3 of format 0.2, point 7: round 2's open point 2).

Chrome writes a picked or dropped folder the way it writes on the user's PC: beside the file (`.crswap`), then moved
over it when the writer closes. Windows refuses that move while another program has the file open. The test lets
Chrome open a real folder without a click: the folder is dropped on the page (DevTools' drag events), and the
profile already holds "Allow on every visit" for it, as after a user's click. That works only in a Chrome with a
window – a headless one refuses – so on Linux it needs a screen (`xvfb-run`); the test is skipped without one.

What happened is written to the test's output (a warning in the summary) so the report can say it."""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tbf import folder as F  # noqa: E402
from tbf.check import check  # noqa: E402

sync_api = pytest.importorskip("playwright.sync_api")
SAMPLES = ROOT / "samples"
RENDER, JOB2 = "nl.fresing.render", "20261118-203000-c81e55"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


DROP = """() => { window._dropped = new Promise((ok) => {
  document.addEventListener('dragover', (e) => e.preventDefault());
  document.addEventListener('drop', (e) => {
    e.preventDefault();
    e.dataTransfer.items[0].getAsFileSystemHandle().then((h) => { window._root = h; ok(); });
  }, { once: true });
}); }"""


@pytest.fixture
def real_folder_page(tmp_path):
    """(page, folder): a Chrome window that holds a handle to the real folder `folder` as window._root, with
    permission to write it"""
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        pytest.skip("Chrome gives a real folder only with a window; run under xvfb-run")
    base = tmp_path
    if os.name == "nt":                         # Chrome refuses folders in AppData, where tmp_path lies (CLAUDE.md)
        base = Path(tempfile.mkdtemp(prefix="tbf-test-", dir=Path.home()))
    folder = base / "Toolbox"
    shutil.copytree(SAMPLES / "Toolbox", folder)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    profile = Path(tempfile.mkdtemp(prefix="tbf-chrome-"))
    (profile / "Default").mkdir()
    grant = {"display-name": folder.name, "is-directory": True, "path": str(folder), "writable": True}
    (profile / "Default" / "Preferences").write_text(json.dumps({"profile": {"content_settings": {"exceptions": {
        "file_system_access_chooser_data": {f"{origin},*": {"setting": {"chosen-objects": [grant]}}},
        "file_system_access_extended_permission": {f"{origin},*": {"setting": 1}},     # "Allow on every visit"
    }}}}), "utf-8")
    with sync_api.sync_playwright() as p:
        ctx = None
        for how in ({"channel": "chrome"}, {}):
            try:
                ctx = p.chromium.launch_persistent_context(str(profile), headless=False, timeout=60000, **how)
                break
            except Exception:
                continue
        if ctx is None:
            pytest.skip("no Chrome with a window on this machine")
        try:
            page = ctx.new_page()
            page.goto(f"{origin}/tests/web_harness.html")
            page.evaluate(DROP)
            cdp = ctx.new_cdp_session(page)
            data = {"items": [], "files": [str(folder)], "dragOperationsMask": 1}
            for kind in ("dragEnter", "dragOver", "drop"):
                cdp.send("Input.dispatchDragEvent", {"type": kind, "x": 20, "y": 20, "data": data})
            page.evaluate("() => window._dropped")
            state = page.evaluate("() => window._root.queryPermission({ mode: 'readwrite' })")
            if state != "granted":
                pytest.skip(f"this Chrome did not keep the stored permission for the folder ({state})")
            yield page, folder
        finally:
            ctx.close()
            server.shutdown()
            shutil.rmtree(profile, ignore_errors=True)
            if base != tmp_path:
                shutil.rmtree(base, ignore_errors=True)


def hold_open(path: Path):
    """open the file and keep it open (as a slow reader does) until the returned function is called"""
    opened, stop = threading.Event(), threading.Event()

    def run():
        with open(path, "rb"):
            opened.set()
            stop.wait(60)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert opened.wait(10)

    def release():
        stop.set()
        t.join()
    return release


WRITE = """async ([me, id]) => {
  const box = await ToolboxFolder.open(window._root, me), folder = await box._job(me, id), out = {};
  const w = await (await folder.getFileHandle('status.json')).createWritable();
  try { await w.write('{}'); await w.close(); out.raw = 'written'; }   // what Chrome itself does
  catch (e) { out.raw = e.name; try { await w.abort(); } catch (e2) { /* closed already */ } }
  try { out.working = await box.writeStatus(id, 'working', { fraction: 0.5, text: 'while held' }); }   // the rule: never throws
  catch (e) { out.working = 'threw ' + e.name; }
  ToolboxFolder.settings.finalPatience = 1;
  try { out.done = await box.writeStatus(id, 'done', { text: 'Baked' }); } catch (e) { out.done = 'threw ' + e.name; }
  ToolboxFolder.settings.finalPatience = 2;
  return out;
}"""


def test_r7_chrome_writes_status_json_while_python_holds_it(real_folder_page):
    page, folder = real_folder_page
    job = folder / "tools" / RENDER / "inbox" / JOB2
    (job / "cancel.json").unlink()
    status = job / "status.json"
    before = status.read_bytes()
    release = hold_open(status)
    try:
        out = page.evaluate(WRITE, [RENDER, JOB2])
        held = status.read_bytes()
    finally:
        release()
    refused = out["raw"] != "written"
    warnings.warn(f"R7 on {sys.platform}: while Python held status.json, Chrome's own write was "
                  f"{'refused (' + out['raw'] + ')' if refused else 'not refused'}; writeStatus('working') gave "
                  f"{out['working']}, writeStatus('done') gave {out['done']}")
    # the rule (section 2, W3), either way:
    assert out["working"] in (True, False), out                       # not final: never throws
    if refused:
        assert out["raw"] in ("NoModificationAllowedError", "InvalidModificationError", "InvalidStateError",
                              "UnknownError"), out                    # a name the web code takes as "refused"
        assert out["working"] is False and held == before, out       # not written now, the old status whole
        assert out["done"] in (False, "threw " + out["raw"]), out    # final: tried, then thrown – next look
    if out["done"] is not True:                                       # the next look, nobody holding it now
        done = page.evaluate("async ([me, id]) => (await ToolboxFolder.open(window._root, me)).writeStatus(id, 'done', { text: 'Baked' })",
                             [RENDER, JOB2])
        assert done is True
    st = F.read_status(folder, RENDER, JOB2)
    assert st["state"] == "done", st
    assert not check(folder).errors, check(folder).text()
    assert not [p.name for p in job.iterdir() if p.name.endswith(".crswap")]   # nothing left beside it
