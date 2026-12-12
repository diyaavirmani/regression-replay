"""Turn GitHub API records into an investigation's inputs, with provenance and time perspective.

``at_merge``     only what existed when the PR merged (or before an explicit cutoff): documents, comments and
                 issues created later are excluded, so a historical evaluation cannot see the future. Issue state and
                 title are reconstructed from timeline events (closed/reopened/renamed) where GitHub provides them and
                 are marked ``unknown`` where it does not. Text edits cannot be undone: the REST API has no edit
                 history, so bodies and comments are the current text, and comments edited after the cutoff are listed.
``after_merge``  everything retrieved, with each item marked as before or after the merge.
All text is untrusted data: it is parsed, never executed.
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field

from .github import GitHub, GitHubError
from .models import Source

CLOSING = re.compile(r"(?i)\b(close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+(?:https://github\.com/[\w.-]+/[\w.-]+/issues/|#)(\d+)")
MENTION = re.compile(r"(?<![\w/&])#(\d{1,7})\b|https://github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)")
PERMALINK = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/blob/([0-9a-f]{7,40})/([\w./-]+?)#L(\d+)(?:-L(\d+))?")
DEF_LINE = re.compile(r"^[+-]\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)|^[+-].*?\b(?:public|private|protected)\s+[\w<>\[\], ]+\s+(\w+)\s*\(")
HUNK = re.compile(r"^@@ [^@]* @@\s*(?:.*?\b(?:def|class)\s+([A-Za-z_]\w*)|.*?\s(\w+)\s*\()")
IDENT = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b|\b[a-z]+[A-Z]\w+\b")


@dataclass
class Document:
    source: Source
    text: str
    title: str = ""


@dataclass
class PullRecord:
    owner: str
    repo: str
    number: int
    url: str
    title: str
    body: str
    author: str
    created_at: str
    merged_at: str | None
    base_sha: str
    head_sha: str
    merge_sha: str | None
    base_ref: str
    files: list[dict] = field(default_factory=list)
    symbols: list[str] = field(default_factory=list)
    explicit: dict[int, list[str]] = field(default_factory=dict)  # issue number -> how it was referenced
    documents: list[Document] = field(default_factory=list)
    timeline_refs: list[dict] = field(default_factory=list)


def _source(kind: str, item: dict, number: int | None, retrieved: str) -> Source:
    return Source(url=item.get("html_url") or item.get("url") or "", kind=kind, number=number,
                  author=(item.get("user") or {}).get("login", ""), author_association=item.get("author_association", ""),
                  created_at=item.get("created_at", ""), retrieved_at=retrieved)


def visible(created_at: str, cutoff: str | None) -> bool:
    return cutoff is None or (bool(created_at) and created_at <= cutoff)


def changed_symbols(files: list[dict], limit: int = 12) -> list[str]:
    """Functions, classes and distinctive identifiers touched by the diff (production files first)."""
    counts: dict[str, int] = {}
    for f in files:
        weight = 1 if "test" in f.get("filename", "").lower() else 3
        for line in (f.get("patch") or "").splitlines():
            for m in (DEF_LINE.match(line), HUNK.match(line)):
                if m:
                    name = next(g for g in m.groups() if g) if any(m.groups()) else None
                    if name and not name.startswith("test"):
                        counts[name] = counts.get(name, 0) + 2 * weight
            if line[:1] in "+-" and not line.startswith(("+++", "---")):
                for ident in IDENT.findall(line):
                    counts[ident] = counts.get(ident, 0) + weight
    return [k for k, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))][:limit]


def explicit_references(text: str, owner: str, repo: str) -> dict[int, str]:
    found: dict[int, str] = {}
    for m in CLOSING.finditer(text or ""):
        found[int(m.group(2))] = "closing keyword"
    for m in MENTION.finditer(text or ""):
        if m.group(1):
            found.setdefault(int(m.group(1)), "mention")
        elif m.group(2) == owner and m.group(3) == repo:
            found.setdefault(int(m.group(4)), "mention")
    return found


def ingest_pr(gh: GitHub, owner: str, repo: str, number: int, cutoff: str | None, retrieved: str) -> PullRecord:
    pr = gh.pull(owner, repo, number)
    files = gh.pull_files(owner, repo, number)
    record = PullRecord(owner=owner, repo=repo, number=number, url=pr.get("html_url", ""), title=pr.get("title", ""),
                        body=pr.get("body") or "", author=(pr.get("user") or {}).get("login", ""),
                        created_at=pr.get("created_at", ""), merged_at=pr.get("merged_at"),
                        base_sha=pr["base"]["sha"], head_sha=pr["head"]["sha"], merge_sha=pr.get("merge_commit_sha"),
                        base_ref=pr["base"].get("ref", ""),
                        files=[{"filename": f["filename"], "status": f.get("status"), "additions": f.get("additions"),
                                "deletions": f.get("deletions"), "patch": (f.get("patch") or "")[:20000]} for f in files])
    record.symbols = changed_symbols(record.files)
    record.documents.append(Document(_source("pr", pr, number, retrieved), record.body, record.title))
    refs: dict[int, set[str]] = {}
    for n, how in explicit_references(record.title + "\n" + record.body, owner, repo).items():
        refs.setdefault(n, set()).add(f"PR description ({how})")
    for c in gh.pull_commits(owner, repo, number):
        msg = (c.get("commit") or {}).get("message", "")
        for n, how in explicit_references(msg, owner, repo).items():
            refs.setdefault(n, set()).add(f"commit message ({how})")
    for c in gh.issue_comments(owner, repo, number) + gh.review_comments(owner, repo, number):
        if not visible(c.get("created_at", ""), cutoff):
            continue
        kind = "review_comment" if "pull_request_review_id" in c else "pr_comment"
        record.documents.append(Document(_source(kind, c, number, retrieved), c.get("body") or ""))
    for ev in gh.timeline(owner, repo, number):
        if ev.get("event") != "cross-referenced":
            continue
        src = (ev.get("source") or {}).get("issue") or {}
        same_repo = f"/repos/{owner}/{repo}/" in (src.get("url") or "")
        if not same_repo or "pull_request" in src or not visible(ev.get("created_at", ""), cutoff):
            continue
        refs.setdefault(src["number"], set()).add("cross-referenced from the issue")
        record.timeline_refs.append({"number": src["number"], "created_at": ev.get("created_at", "")})
    refs.pop(number, None)
    record.explicit = {n: sorted(v) for n, v in sorted(refs.items())}
    return record


TIMELINE_EVENTS = ("marked_as_duplicate", "transferred", "closed", "reopened", "cross-referenced", "connected", "referenced")
COMMENT_PAGES = 3  # issue_comments reads up to this many pages of 100


def ingest_issue(gh: GitHub, owner: str, repo: str, number: int, cutoff: str | None, retrieved: str,
                 max_comments: int = 60, diagnostics: list | None = None) -> tuple[dict, list[Document], list[dict]]:
    """The issue, its visible comments (as documents) and its timeline events of interest.

    Visibility is applied before the comment limit, so comments after the cutoff never take the place of earlier
    ones. Every limit that drops something is reported in ``diagnostics`` (kind ``comments_truncated``,
    ``comments_after_cutoff``, ``comment_pages_exhausted``, ``timeline_unavailable``)."""
    issue = gh.issue(owner, repo, number)
    docs = [Document(_source("issue", issue, number, retrieved), issue.get("body") or "", issue.get("title", ""))]
    comments = gh.issue_comments(owner, repo, number)
    shown = [c for c in comments if visible(c.get("created_at", ""), cutoff)]
    if diagnostics is not None:
        if len(comments) >= COMMENT_PAGES * 100:
            diagnostics.append({"kind": "comment_pages_exhausted", "issue": number, "message":
                                f"#{number}: {len(comments)} comments were read, the most the reader fetches; later comments "
                                "may exist and were not read"})
        if len(shown) < len(comments):
            diagnostics.append({"kind": "comments_after_cutoff", "issue": number, "count": len(comments) - len(shown),
                                "message": f"#{number}: {len(comments) - len(shown)} comment(s) created after the cutoff "
                                           "were not read"})
        if len(shown) > max_comments:
            diagnostics.append({"kind": "comments_truncated", "issue": number, "count": len(shown) - max_comments,
                                "message": f"#{number}: only the first {max_comments} of {len(shown)} visible comments "
                                           "were read"})
    for c in shown[:max_comments]:
        docs.append(Document(_source("issue_comment", c, number, retrieved), c.get("body") or ""))
    events = []
    try:
        for ev in gh.timeline(owner, repo, number):
            if ev.get("event") in TIMELINE_EVENTS and visible(ev.get("created_at", ""), cutoff):
                src = (ev.get("source") or {}).get("issue") or {}
                m = re.search(r"/repos/([\w.-]+/[\w.-]+)/issues/", src.get("url") or "")
                events.append({"event": ev.get("event"), "created_at": ev.get("created_at", ""),
                               "actor": (ev.get("actor") or {}).get("login", ""), "source_number": src.get("number"),
                               "source_repo": m.group(1) if m else None, "source_is_pr": "pull_request" in src,
                               **({"commit_id": ev["commit_id"]} if ev.get("commit_id") else {})})
    except GitHubError:
        events.append({"event": "timeline unavailable"})
        if diagnostics is not None:
            diagnostics.append({"kind": "timeline_unavailable", "issue": number,
                                "message": f"#{number}: the timeline could not be read; links, closures and duplicates "
                                           "from it are missing"})
    return issue, docs, events


def historical_view(gh: GitHub, owner: str, repo: str, number: int, issue: dict, cutoff: str) -> dict:
    """What can be reconstructed about an issue as it was at ``cutoff`` from recorded timeline events.

    * state: the last ``closed``/``reopened`` event at or before the cutoff; ``open`` if there is none; ``unknown`` when
      the timeline cannot be read.
    * title: undone through ``renamed`` events after the cutoff (each records the previous title).
    * body and comment text: GitHub's REST API keeps no edit history, so the current text is used and labelled; comments
      whose ``updated_at`` is after the cutoff are listed as possibly edited later.
    Events after the cutoff are used only to undo later changes; their content is never read as evidence."""
    out = {"cutoff": cutoff, "state": "unknown", "state_basis": "timeline unavailable", "closed_at": None,
           "title": issue.get("title", ""), "title_basis": "current title (no rename recorded after the cutoff)",
           "body_basis": "current text; GitHub's REST API keeps no edit history, so edits cannot be undone",
           "comments_edited_after_cutoff": []}
    try:
        timeline = gh.timeline(owner, repo, number)
    except GitHubError:
        return out
    state, closed_at = "open", None
    renames = []
    for ev in timeline:
        at = ev.get("created_at") or ""
        if ev.get("event") in ("closed", "reopened") and visible(at, cutoff):
            state, closed_at = ("closed", at) if ev["event"] == "closed" else ("open", None)
        elif ev.get("event") == "renamed" and at and not visible(at, cutoff):
            renames.append((at, (ev.get("rename") or {}).get("from")))
    out.update(state=state, closed_at=closed_at, state_basis="closed/reopened timeline events up to the cutoff")
    if renames:
        earliest = min(renames)[1]
        if isinstance(earliest, str) and earliest:
            out.update(title=earliest, title_basis="renamed after the cutoff; the title before the first later rename")
        else:
            out.update(title_basis="renamed after the cutoff, but the earlier title is not recorded (unknown)")
    try:
        comments = gh.issue_comments(owner, repo, number)
    except GitHubError:
        comments = []
    out["comments_edited_after_cutoff"] = [c.get("html_url", "") for c in comments
                                           if visible(c.get("created_at", ""), cutoff)
                                           and not visible(c.get("updated_at") or c.get("created_at", ""), cutoff)][:20]
    return out


def permalinks(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0) for m in PERMALINK.finditer(text or "")))


def _balanced_end(lines: list[str], start: int, end: int, max_lines: int) -> int:
    """Extend a linked range until the parentheses opened in it are closed (a one-line link to the
    first line of a decorator call then covers the whole call). Bounded by ``max_lines``."""
    depth, i = 0, start - 1
    while i < len(lines) and i < start - 1 + max_lines:
        depth += lines[i].count("(") - lines[i].count(")")
        if i + 1 >= end and depth <= 0:
            return i + 1
        i += 1
    return end


def fetch_permalink(gh: GitHub, url: str, retrieved: str, max_lines: int = 40, public=None,
                    home: tuple[str, str] | None = None) -> Document | None:
    """Read the source lines a report links to with a commit permalink.

    Links into the investigated repository itself use the read-only GitHub contents API. Links into any other
    repository go through ``public`` (an anonymous, public-only reader, see public_refs.py) and never through ``gh``,
    so the operator's credentials are never used for them; without ``public`` they are skipped."""
    m = PERMALINK.match(url)
    if not m:
        return None
    owner, repo, sha, path, start, end = m.groups()
    start_i, end_i = int(start), int(end or start)
    if end_i < start_i or end_i - start_i > max_lines:
        if public is not None and home and (owner.lower(), repo.lower()) != (home[0].lower(), home[1].lower()):
            public.records.append({"url": url, "status": "skipped", "reason": f"line range longer than {max_lines} lines",
                                   "access": "anonymous"})
        return None
    external = home is not None and (owner.lower(), repo.lower()) != (home[0].lower(), home[1].lower())
    if external:
        if public is None:
            return None
        text = public.read(url, owner, repo, sha, path)
        if text is None:
            return None
        lines = text.splitlines()
    else:
        try:
            blob = gh.get(f"repos/{owner}/{repo}/contents/{path}", {"ref": sha})
        except GitHubError:
            return None
        if not isinstance(blob, dict) or blob.get("encoding") != "base64":
            return None
        lines = base64.b64decode(blob.get("content", "")).decode(errors="replace").splitlines()
    end_i = _balanced_end(lines, start_i, end_i, max_lines)
    excerpt = "\n".join(lines[start_i - 1:end_i])
    return Document(Source(url=url, kind="commit", author=f"{owner}/{repo}", retrieved_at=retrieved),
                    "```python\n" + excerpt + "\n```", f"{owner}/{repo} {path} lines {start_i}-{end_i}")
