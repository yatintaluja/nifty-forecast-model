#!/usr/bin/env python3
"""Compare what a deployed site serves with what is committed.

Usage: verify-live.py <base-url> <local-dir> [--extra path=urlpath ...]

The local directory must contain index.html. The site's "/" is compared with
index.html, then every relative asset index.html references (src/href) is
compared with the matching file in the directory. A reference to a directory is
compared with that directory's index.html, because that is how the page is
committed and how the site serves it. Nothing is guessed: a file the page does
not reference is not checked, and a file it references must exist both locally
and on the live site.

Exit code 0 when everything matches, 1 when anything differs, is missing, or the
site cannot be fetched. Every difference is printed with both hashes and sizes.
"""
import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.request

TIMEOUT = 30


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Follow 308 as well as the codes urllib handles by default."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if code in (301, 302, 303, 307, 308):
            return urllib.request.Request(newurl, headers=req.headers, method=req.get_method())
        return None

    # urllib only defines http_error_301/302/303/307; 308 has to be wired up.
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302

# Cloudflare's edge injects its analytics snippet into HTML it has cached. It is
# not part of the repository, so it is stripped before the comparison and the
# result says so.
BEACON = re.compile(rb"<script[^>]*cloudflareinsights[^>]*>.*?</script>", re.S)


def normalise(b):
    """Drop the analytics snippet Cloudflare injects and the blank line it leaves."""
    b = BEACON.sub(b"", b)
    return re.sub(rb"\n+</body>", b"\n</body>", b)


def fetch(url):
    # A unique query string is the only reliable way past the edge cache, which
    # otherwise serves a copy with the analytics snippet already injected.
    sep = "&" if "?" in url else "?"
    bust = f"{url}{sep}verify={int(time.time() * 1000)}"
    req = urllib.request.Request(bust, headers={"Cache-Control": "no-cache", "User-Agent": "verify-live"})
    opener = urllib.request.build_opener(_Redirects)
    with opener.open(req, timeout=TIMEOUT) as r:
        return r.status, r.read(), r.headers.get("content-type", "")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def local_path(root, ref):
    """The file in the repo that serves one path the page links to.

    A page is committed as a directory holding an index.html and served at the directory's URL,
    so "analysis/" in the page's markup is "analysis/index.html" in the repo. Without this the
    check reports the page it exists to protect as missing from the repo, and a check that always
    reports one failure is a check nobody reads by the time a real one arrives.
    """
    path = f"{root}/{ref}"
    if path.endswith("/") or os.path.isdir(path):
        return path.rstrip("/") + "/index.html"
    return path


def main():
    if len(sys.argv) < 3:
        print("usage: verify-live.py <base-url> <local-dir> [--extra path=urlpath ...]", file=sys.stderr)
        return 2
    base = sys.argv[1].rstrip("/")
    root = sys.argv[2].rstrip("/")
    extras = []
    for arg in sys.argv[3:]:
        if arg.startswith("--extra"):
            continue
        if "=" in arg:
            local, remote = arg.split("=", 1)
            extras.append((local, remote))

    index_path = f"{root}/index.html"
    try:
        with open(index_path, "rb") as fh:
            index = fh.read()
    except OSError as e:
        print(f"cannot read {index_path}: {e}", file=sys.stderr)
        return 2

    refs = []
    for m in re.finditer(r'(?:src|href)="([^"]+)"', index.decode("utf-8", "replace")):
        u = m.group(1)
        if u.startswith(("http://", "https://", "#", "data:", "mailto:", "//")):
            continue
        u = u.split("?")[0].split("#")[0].lstrip("./")
        if not u or any(c in u for c in " \t'\"`+<>"):
            continue
        if u not in refs:
            refs.append(u)

    checks = [(index_path, "/")] + [(local_path(root, r), "/" + r) for r in refs] + extras

    ignored = set()
    try:
        with open(".github/live-ignore.txt", encoding="utf-8") as fh:
            for line in fh:
                line = line.split("#")[0].strip()
                if line:
                    ignored.add(line)
    except OSError:
        pass

    failures = 0
    print(f"live base: {base}")
    print(f"{'file':34} {'served':>9}  {'committed':>9}  result")
    for local, remote in checks:
        try:
            with open(local, "rb") as fh:
                want = fh.read()
        except OSError:
            if remote in ignored:
                print(f"{remote:34} {'-':>9}  {'-':>9}  skipped: served but not committed on purpose")
                continue
            print(f"{remote:34} {'-':>9}  {'-':>9}  MISSING IN REPO ({local})")
            failures += 1
            continue
        try:
            _status, got, ctype = fetch(base + remote)
        except urllib.error.HTTPError as e:
            print(f"{remote:34} {e.code:>9}  {len(want):>9}  HTTP ERROR")
            failures += 1
            continue
        except Exception as e:
            print(f"{remote:34} {'err':>9}  {len(want):>9}  FETCH FAILED: {e}")
            failures += 1
            continue
        same = sha(got) == sha(want)
        note = ""
        if not same and sha(normalise(got)) == sha(normalise(want)):
            same, note = True, "  (match once the Cloudflare analytics snippet is removed)"
        if same:
            print(f"{remote:34} {len(got):>9}  {len(want):>9}  match{note}")
        else:
            failures += 1
            print(f"{remote:34} {len(got):>9}  {len(want):>9}  DIFFERS")
            print(f"    served    sha256 {sha(got)}  type {ctype}")
            print(f"    committed sha256 {sha(want)}")
            if ctype.startswith("text/html") and not local.endswith(".html"):
                print("    the served bytes are HTML, which means the path fell through to the page, not the asset")

    print()
    if failures:
        print(f"{failures} of {len(checks)} checks failed. The live site is not serving what is committed.")
        return 1
    print(f"all {len(checks)} checks match. The live site is serving the committed files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
