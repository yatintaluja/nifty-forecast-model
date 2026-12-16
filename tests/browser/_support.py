"""Shared plumbing for the browser tests: a throwaway static server and a page
opened against a chosen data file.

Every browser test serves a temporary copy of `web/`, so the data file can be swapped
for a fixture without touching the repository, and each test gets its own server on an
ephemeral port so they can run in any order.
"""

import functools
import http.server
import json
import shutil
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep the test output readable
        pass


class Site:
    """A temporary copy of web/ served over http on a free port."""

    def __init__(self, data=None, drop_data=False, raw=None):
        self.dir = Path(tempfile.mkdtemp(prefix="nifty-web-"))
        shutil.copytree(WEB, self.dir, dirs_exist_ok=True)
        target = self.dir / "data" / "nifty.json"
        if drop_data:
            target.unlink(missing_ok=True)
        elif raw is not None:
            target.write_text(raw)
        elif data is not None:
            target.write_text(json.dumps(data))
        handler = functools.partial(QuietHandler, directory=str(self.dir))
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/index.html"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        shutil.rmtree(self.dir, ignore_errors=True)


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def open_page(browser, url, now_ms=None, width=1440, height=900):
    """Open the page, optionally with the clock pinned to a fixed moment."""
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    if now_ms is not None:
        page.add_init_script(f"Date.now = () => {now_ms};")
    page.goto(url, wait_until="load")
    page.wait_for_function("() => document.getElementById('asof').textContent !== 'Loading the latest model output...'")
    return context, page
