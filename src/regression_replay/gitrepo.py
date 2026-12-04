"""Read-only Git access. Snapshots are exported with ``git archive`` so no .git directory,
remote URL or credential helper ever reaches the execution container."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{40}$")


class GitError(RuntimeError):
    pass


@dataclass
class Repo:
    path: Path

    def _git(self, *args: str, binary: bool = False) -> str | bytes:
        proc = subprocess.run(["git", "-C", str(self.path), *args], capture_output=True)
        if proc.returncode != 0:
            raise GitError(f"git {args[0]} failed: {proc.stderr.decode(errors='replace').strip()[:300]}")
        return proc.stdout if binary else proc.stdout.decode(errors="replace")

    def resolve(self, revision: str) -> str:
        """Resolve to a full commit SHA; moving names (branches, HEAD) are refused."""
        if not SHA.match(revision):
            raise GitError(f"{revision[:60]!r} is not a full 40-character commit SHA; "
                           "short SHAs, branches and tags can move, so they are refused")
        kind = self._git("cat-file", "-t", revision).strip()
        if kind != "commit":
            raise GitError(f"{revision} is a {kind}, not a commit")
        return self._git("rev-parse", revision + "^{commit}").strip()

    def show(self, revision: str, path: str) -> str | None:
        try:
            return self._git("show", f"{revision}:{path}")
        except GitError:
            return None

    def exists(self, revision: str, path: str) -> bool:
        try:
            self._git("cat-file", "-e", f"{revision}:{path}")
            return True
        except GitError:
            return False

    def changed_files(self, base: str, head: str) -> list[tuple[str, str]]:
        """(status, path) in Git's diff order."""
        out = self._git("diff", "--name-status", "--no-renames", base, head)
        rows = []
        for line in out.splitlines():
            status, _, path = line.partition("\t")
            rows.append((status[:1], path))
        return rows

    def list_files(self, revision: str, prefix: str) -> list[str]:
        out = self._git("ls-tree", "-r", "--name-only", revision, "--", prefix)
        return [p for p in out.splitlines() if p]

    def diff(self, base: str, head: str, paths: list[str] | None = None) -> str:
        return self._git("diff", base, head, "--", *(paths or []))

    def export(self, revision: str, destination: Path) -> None:
        destination.mkdir(parents=True, exist_ok=False)
        archive = self._git("archive", "--format=tar", revision, binary=True)
        proc = subprocess.run(["tar", "-x", "-C", str(destination)], input=archive, capture_output=True)
        if proc.returncode != 0:
            raise GitError("could not extract the revision snapshot")

    def commit_summary(self, revision: str) -> dict:
        fmt = "%H%x00%an%x00%aI%x00%s"
        sha, author, date, subject = self._git("show", "-s", f"--format={fmt}", revision).strip().split("\0", 3)
        return {"sha": sha, "author": author, "date": date, "subject": subject}
