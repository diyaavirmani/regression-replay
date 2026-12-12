"""Serve the repository root the way the README says and follow every relative link from the evidence pages."""
import re
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import urlopen

import pytest

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"""(?:href|src)=["']([^"'#]+)""")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(ROOT)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def pages():
    out = [ROOT / "evidence" / "index.html"]
    out += sorted((ROOT / "evidence" / "v2").glob("*/*/report.html"))
    return [p for p in out if p.exists()]


@pytest.mark.parametrize("page", pages(), ids=lambda p: str(p.relative_to(ROOT)))
def test_every_relative_link_resolves_when_served_from_the_repository_root(server, page):
    url = f"{server}/{page.relative_to(ROOT).as_posix()}"
    body = urlopen(url, timeout=10).read().decode()
    broken = []
    for target in sorted(set(LINK.findall(body))):
        if urlsplit(target).scheme in ("http", "https", "mailto", "data"):
            continue
        full = urljoin(url, target)
        path = ROOT / unquote(urlsplit(full).path).lstrip("/")
        if not path.exists():
            broken.append(target)
            continue
        with urlopen(full, timeout=10) as fh:
            if fh.status != 200:
                broken.append(target)
    assert not broken, f"{page.name}: broken links {broken[:5]}"


def test_readme_serving_instruction_matches_the_links():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "python -m http.server -d evidence" not in readme
    assert "http://localhost:8000/evidence/" in readme
