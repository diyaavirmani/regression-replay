"""Smaller hardening points from the outside review, each with the input that used to get through."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from regression_replay.adapters import gradle
from regression_replay.investigate.github import GitHub, GitHubError
from regression_replay.plan import build_overlays
from regression_replay.ranking import RankingError, SieClient
from regression_replay.sandbox import ContainerSpec

# ------------------------------------------------------------------ validators accept no trailing newline


@pytest.mark.parametrize("spec", [
    {"volumes": {"rr-cache\n": "/cache"}},
    {"volumes": {"rr-cache": "/cache\n"}},
    {"env": {"PATH\n": "x"}},
    {"network": "rr-net-a\n"},
    {"copy_out": ["/work/out\n"]},
])
def test_container_spec_refuses_a_trailing_newline(spec):
    with pytest.raises(ValueError):
        ContainerSpec(image="img", command=["true"], **spec).validate()


def test_gradle_selector_refuses_a_trailing_newline():
    assert gradle.validate_selector("pkg.FooTest.bar") == "pkg.FooTest.bar"
    with pytest.raises(ValueError):
        gradle.validate_selector("pkg.FooTest.bar\n")


def test_github_allow_list_refuses_a_trailing_newline(tmp_path):
    client = GitHub(snapshot_dir=tmp_path, offline=True)
    with pytest.raises(GitHubError, match="allow-list"):
        client.get("repos/pallets/click/pulls/3030\n")


# ------------------------------------------------------------------------------- SIE endpoint and redirects

def test_sie_base_url_must_be_https_except_on_loopback():
    assert SieClient(api_key="k", base_url="https://sie.example").base_url == "https://sie.example"
    assert SieClient(api_key="k", base_url="http://127.0.0.1:8080").base_url == "http://127.0.0.1:8080"
    with pytest.raises(ValueError, match="https"):
        SieClient(api_key="k", base_url="http://sie.example")


def test_sie_redirect_is_not_followed_and_the_key_never_reaches_the_target():
    seen = []

    class Target(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            seen.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        do_GET = do_POST  # urllib turns a redirected POST into a GET and keeps the other headers

        def log_message(self, *a):
            pass

    target = HTTPServer(("127.0.0.1", 0), Target)

    class Redirect(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_address[1]}{self.path}")
            self.end_headers()

        def log_message(self, *a):
            pass

    source = HTTPServer(("127.0.0.1", 0), Redirect)
    for server in (target, source):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = SieClient(api_key="secret-test-key", base_url=f"http://127.0.0.1:{source.server_address[1]}",
                           max_wait_s=0, timeout_s=5)
        with pytest.raises(RankingError):
            client.post("/v1/score/m", {"q": 1})
        assert seen == []
    finally:
        source.shutdown()
        target.shutdown()


# ------------------------------------------------------------------------- helper overlays match imports


class _Repo:
    def __init__(self, head: dict[str, str], base: dict[str, str]):
        self.head, self.base = head, base

    def show(self, rev, path):
        return (self.head if rev == "h" else self.base).get(path)

    def changed_files(self, base, head):
        return [("M" if p in self.base else "A", p) for p in self.head if self.head[p] != self.base.get(p)]


def test_pytest_helper_overlays_follow_imports_not_substrings():
    test = "from tests.helpers import make\nimport utility_mod\n\n\ndef test_x():\n    assert make() == 1\n"
    repo = _Repo({"tests/test_x.py": test, "tests/helpers.py": "def make():\n    return 1\n",
                  "tests/util.py": "X = 2\n", "tests/utility_mod.py": "Y = 3\n"},
                 {"tests/helpers.py": "def make():\n    return 0\n", "tests/util.py": "X = 1\n",
                  "tests/utility_mod.py": "Y = 1\n"})
    candidate = SimpleNamespace(path="tests/test_x.py", framework="pytest")
    pool = SimpleNamespace(baseline="b", candidate="h")
    profile = SimpleNamespace(adapter=SimpleNamespace(test_roots=["tests"]), service_overlays=[])
    paths = {o.path for o in build_overlays(repo, profile, pool, candidate)}
    # util.py's stem is a substring of "utility_mod" but nothing imports it
    assert paths == {"tests/test_x.py", "tests/helpers.py", "tests/utility_mod.py"}
