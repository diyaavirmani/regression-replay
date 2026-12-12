"""Code links in reports that point at *other* repositories (for example a user's own Flask or MkDocs code).

Reports often link to the code that triggered a bug, and that code usually lives in another public project. Those
links are useful evidence, but reading them must not borrow the operator's access:

* They are read anonymously from ``raw.githubusercontent.com``: no ``gh``, no token, no cookies, no netrc, and
  redirects are refused. A private or missing file answers 404 and is skipped; there is never an authenticated retry.
* Only ``https://github.com/<owner>/<repo>/blob/<40-hex commit>/<path>#L<a>[-L<b>]`` is accepted, with validated owner,
  repository and path segments, a bounded line range, a size limit and a per-investigation limit.
* Each anonymous retrieval is stored as ``<store>/<key>.json`` with ``"access": "anonymous"`` and the content digest.
  Offline runs read only these records, so content once fetched with credentials (for example an older GitHub
  snapshot) is never reused as public evidence.
* Every reference, used or skipped, is listed with its reason in ``records`` for the audit trail.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ..models import digest

RAW_HOST = "https://raw.githubusercontent.com"
OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SEGMENT = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
MAX_BYTES = 512 * 1024
MAX_REFERENCES = 12
TIMEOUT_S = 15


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - urllib hook
        raise urllib.error.HTTPError(req.full_url, code, "redirects are not followed for public references", headers, fp)


def _anonymous_opener() -> urllib.request.OpenerDirector:
    # Built from scratch: no proxy credentials, no cookie jar, no auth handlers, no redirects.
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.HTTPSHandler(), urllib.request.HTTPErrorProcessor(), _NoRedirect(),
                    urllib.request.HTTPDefaultErrorHandler(), urllib.request.UnknownHandler()):
        opener.add_handler(handler)
    return opener


def validate(owner: str, repo: str, sha: str, path: str) -> str | None:
    """Why this reference is refused, or None when its structure is acceptable."""
    if not OWNER.match(owner or ""):
        return "invalid owner name"
    if not REPO.match(repo or "") or repo in (".", ".."):
        return "invalid repository name"
    if not SHA40.match(sha or ""):
        return "the link does not pin a full 40-character commit SHA"
    parts = (path or "").split("/")
    if not path or len(path) > 300 or len(parts) > 20 or any(p in ("", ".", "..") or not SEGMENT.match(p) for p in parts):
        return "invalid file path"
    return None


class PublicRefs:
    def __init__(self, store: Path | None, offline: bool = False, opener=None, now=None,
                 max_references: int = MAX_REFERENCES, max_bytes: int = MAX_BYTES):
        self.store = store
        self.offline = offline
        self._open = (opener or _anonymous_opener()).open
        self._now = now or (lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self.max_references = max_references
        self.max_bytes = max_bytes
        self.records: list[dict] = []
        self._used = 0

    def _skip(self, url: str, reason: str) -> None:
        self.records.append({"url": url, "status": "skipped", "reason": reason, "access": "anonymous"})

    def _path(self, url: str) -> Path | None:
        return self.store / f"{digest(url)[:24]}.json" if self.store else None

    def read(self, url: str, owner: str, repo: str, sha: str, path: str) -> str | None:
        """The file's text, or None (the reason is recorded). Never uses credentials and never falls back."""
        problem = validate(owner, repo, sha, path)
        if problem:
            self._skip(url, problem)
            return None
        if self._used >= self.max_references:
            self._skip(url, f"more than {self.max_references} external references in one investigation")
            return None
        raw_url = f"{RAW_HOST}/{owner}/{repo}/{sha}/{path}"
        stored = self._path(url)
        if stored is not None and stored.exists():
            try:
                rec = json.loads(stored.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rec = {}
            if rec.get("access") == "anonymous" and rec.get("url") == raw_url and isinstance(rec.get("text"), str) \
                    and digest(rec["text"]) == rec.get("sha256"):
                self._used += 1
                self.records.append({"url": url, "status": "used", "reason": "recorded anonymous retrieval",
                                     "access": "anonymous", "retrieved_at": rec.get("retrieved_at"),
                                     "sha256": rec["sha256"], "from": "snapshot"})
                return rec["text"]
            self._skip(url, "the stored copy is not a verified anonymous retrieval")
            return None
        if self.offline:
            self._skip(url, "offline and no recorded anonymous retrieval")
            return None
        request = urllib.request.Request(raw_url, headers={"User-Agent": "regression-replay", "Accept": "text/plain"})
        try:
            with self._open(request, timeout=TIMEOUT_S) as response:
                body = response.read(self.max_bytes + 1)
        except urllib.error.HTTPError as exc:
            self._skip(url, f"not publicly readable (HTTP {exc.code}); no authenticated retry")
            return None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            self._skip(url, f"anonymous retrieval failed ({type(exc).__name__}); no authenticated retry")
            return None
        if len(body) > self.max_bytes:
            self._skip(url, f"file is larger than {self.max_bytes // 1024} KiB")
            return None
        if b"\0" in body:
            self._skip(url, "binary file")
            return None
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            self._skip(url, "not UTF-8 text")
            return None
        retrieved = self._now()
        if stored is not None:
            stored.parent.mkdir(parents=True, exist_ok=True)
            stored.write_text(json.dumps({"url": raw_url, "link": url, "access": "anonymous", "retrieved_at": retrieved,
                                          "bytes": len(body), "sha256": digest(text), "text": text}, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
        self._used += 1
        self.records.append({"url": url, "status": "used", "reason": "anonymous public retrieval", "access": "anonymous",
                             "retrieved_at": retrieved, "sha256": digest(text), "from": "live"})
        return text
