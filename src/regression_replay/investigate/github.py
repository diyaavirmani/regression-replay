"""Read-only GitHub access for investigations.

* Only ``GET`` requests to an allow-list of REST paths are possible; there is no code path that
  writes (no comments, labels, closures, PRs).
* Requests go through the authenticated GitHub CLI (``gh api``), so this module never sees a token.
* Every response is stored in a snapshot directory with its source URL and retrieval time. Offline mode
  reads only from a snapshot, so an investigation can be re-run without network access or credentials.
* Pagination, timeouts and rate-limit back-off are handled here.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from ..models import digest

API = "https://api.github.com"
_ALLOWED = re.compile(
    r"^(repos/[\w.-]+/[\w.-]+(/(pulls|issues)/\d+(/(comments|files|commits|timeline|reviews))?"
    r"|/(releases|tags|issues)|/commits/[0-9a-f]{7,40}|/git/refs/tags/[\w.-]+|/git/tags/[0-9a-f]{40}"
    r"|/contents/(?!.*\.\.)[\w.-]+(/[\w.-]+)*)?"
    r"|search/issues)$")
_PARAM_KEY = re.compile(r"^[a-z_]{1,20}$")
_PR_URL = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)/?$")
_RATE = re.compile(r"(?i)rate limit|secondary rate|abuse detection|HTTP 429")


class GitHubError(RuntimeError):
    pass


def parse_pr_url(url: str) -> tuple[str, str, int]:
    match = _PR_URL.fullmatch(url.strip())
    if not match:
        raise GitHubError("expected a pull request URL like https://github.com/owner/repo/pull/123")
    return match.group(1), match.group(2), int(match.group(3))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class GitHub:
    def __init__(self, snapshot_dir: Path | None = None, offline: bool = False, runner=subprocess.run,
                 gh: str = "gh", timeout_s: float = 30, retries: int = 2, sleep=time.sleep,
                 home: tuple[str, str] | None = None):
        if offline and snapshot_dir is None:
            raise GitHubError("offline mode needs a snapshot directory")
        # The repository under investigation. File contents of any other repository are never read through this
        # authenticated client (or from its snapshots); public_refs.py reads those anonymously.
        self.home = (home[0].lower(), home[1].lower()) if home else None
        self.snapshot_dir = snapshot_dir
        self.offline = offline
        self._run = runner
        self.gh = gh
        self.timeout_s = timeout_s
        self.retries = retries
        self._sleep = sleep
        self.requests: list[dict] = []  # what was read, for the audit trail

    # ------------------------------------------------------------------ core
    def _key(self, path: str, params: dict) -> str:
        return digest([path, sorted(params.items())])[:24]

    def _snapshot(self, key: str) -> Path | None:
        return self.snapshot_dir / f"{key}.json" if self.snapshot_dir else None

    def get(self, path: str, params: dict | None = None) -> dict | list:
        params = {k: str(v) for k, v in (params or {}).items()}
        if not _ALLOWED.fullmatch(path):
            raise GitHubError(f"GitHub path {path!r} is not on the read-only allow-list")
        contents = re.match(r"^repos/([\w.-]+)/([\w.-]+)/contents/", path)
        if contents and self.home and (contents.group(1).lower(), contents.group(2).lower()) != self.home:
            raise GitHubError("files in other repositories are read anonymously (public_refs), never with these credentials")
        for key in params:
            if not _PARAM_KEY.fullmatch(key):
                raise GitHubError(f"invalid query parameter {key!r}")
        query = urlencode(sorted(params.items()))
        url = f"{API}/{path}" + (f"?{query}" if query else "")
        key = self._key(path, params)
        snap = self._snapshot(key)
        if snap is not None and snap.exists():
            stored = json.loads(snap.read_text(encoding="utf-8"))
            self.requests.append({"url": url, "retrieved_at": stored["retrieved_at"], "from": "snapshot"})
            return stored["data"]
        if self.offline:
            raise GitHubError(f"{url} is not in the offline snapshot")
        data = self._fetch(path, query)
        retrieved = _now()
        if snap is not None:
            snap.parent.mkdir(parents=True, exist_ok=True)
            snap.write_text(json.dumps({"url": url, "retrieved_at": retrieved, "data": data}, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
        self.requests.append({"url": url, "retrieved_at": retrieved, "from": "live"})
        return data

    def _fetch(self, path: str, query: str):
        target = path + (f"?{query}" if query else "")
        args = [self.gh, "api", "--method", "GET", "-H", "Accept: application/vnd.github+json",
                "-H", "X-GitHub-Api-Version: 2022-11-28", target]
        for attempt in range(self.retries + 1):
            try:
                proc = self._run(args, capture_output=True, text=True, timeout=self.timeout_s)
            except subprocess.TimeoutExpired:
                if attempt == self.retries:
                    raise GitHubError(f"GitHub request timed out after {self.timeout_s}s: {path}") from None
                continue
            except FileNotFoundError:
                raise GitHubError("the GitHub CLI (gh) is not installed; use --offline with a snapshot") from None
            if proc.returncode == 0:
                try:
                    return json.loads(proc.stdout or "null")
                except json.JSONDecodeError:
                    raise GitHubError(f"GitHub returned a non-JSON body for {path}") from None
            err = (proc.stderr or "")[-300:]
            if _RATE.search(err) and attempt < self.retries:
                self._sleep(min(60, 10 * (attempt + 1)))
                continue
            if _RATE.search(err):
                raise GitHubError("GitHub rate limit reached; retry later or use --offline with a snapshot")
            raise GitHubError(f"GitHub request failed for {path}: {err.strip().splitlines()[-1] if err.strip() else proc.returncode}")
        raise GitHubError(f"GitHub request failed for {path}")

    def paginate(self, path: str, params: dict | None = None, max_pages: int = 10, per_page: int = 100) -> list:
        items: list = []
        for page in range(1, max_pages + 1):
            batch = self.get(path, {**(params or {}), "per_page": per_page, "page": page})
            if isinstance(batch, dict) and "items" in batch:  # search API
                batch = batch["items"]
            if not isinstance(batch, list):
                raise GitHubError(f"expected a list from {path}")
            items.extend(batch)
            if len(batch) < per_page:
                break
        return items

    # ------------------------------------------------------------------ typed reads
    def pull(self, owner: str, repo: str, number: int) -> dict:
        return self.get(f"repos/{owner}/{repo}/pulls/{number}")

    def pull_files(self, owner: str, repo: str, number: int) -> list:
        return self.paginate(f"repos/{owner}/{repo}/pulls/{number}/files", max_pages=5)

    def pull_commits(self, owner: str, repo: str, number: int) -> list:
        return self.paginate(f"repos/{owner}/{repo}/pulls/{number}/commits", max_pages=3)

    def review_comments(self, owner: str, repo: str, number: int) -> list:
        return self.paginate(f"repos/{owner}/{repo}/pulls/{number}/comments", max_pages=5)

    def issue(self, owner: str, repo: str, number: int) -> dict:
        return self.get(f"repos/{owner}/{repo}/issues/{number}")

    def issue_comments(self, owner: str, repo: str, number: int, max_pages: int = 3) -> list:
        return self.paginate(f"repos/{owner}/{repo}/issues/{number}/comments", max_pages=max_pages)

    def timeline(self, owner: str, repo: str, number: int) -> list:
        return self.paginate(f"repos/{owner}/{repo}/issues/{number}/timeline", max_pages=5)

    def releases(self, owner: str, repo: str) -> list:
        return self.paginate(f"repos/{owner}/{repo}/releases", max_pages=3)

    def search_issues(self, query: str, limit: int = 30) -> list:
        if len(query) > 250:
            raise GitHubError("search query too long")
        per_page = min(100, max(1, limit))
        return self.paginate("search/issues", {"q": query},  # GitHub's best-match order
                             max_pages=max(1, (limit + per_page - 1) // per_page), per_page=per_page)[:limit]
