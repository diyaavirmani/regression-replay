"""Read-only Git access. Snapshots are exported with ``git archive`` so no .git directory,
remote URL or credential helper ever reaches the execution container."""
from __future__ import annotations

import io
import re
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")


class GitError(RuntimeError):
    pass


@dataclass
class Repo:
    path: Path

    def _git(self, *args: str, binary: bool = False) -> str | bytes:
        # A hostile clone's own config could name external diff drivers or textconv filters; never run them.
        if args and args[0] in ("diff", "show", "log"):
            args = (args[0], "--no-ext-diff", "--no-textconv", *args[1:])
        proc = subprocess.run(["git", "-C", str(self.path), *args], capture_output=True)
        if proc.returncode != 0:
            command = next((a for a in args if not a.startswith("-") and "=" not in a), args[0] if args else "")
            raise GitError(f"git {command} failed: {proc.stderr.decode(errors='replace').strip()[:300]}")
        return proc.stdout if binary else proc.stdout.decode(errors="replace")

    def resolve(self, revision: str) -> str:
        """Resolve to a full commit SHA; moving names (branches, HEAD) are refused."""
        if not SHA.fullmatch(revision):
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

    def show_bytes(self, revision: str, path: str) -> bytes | None:
        """The file exactly as committed (no newline or encoding conversion), for hashing."""
        try:
            return self._git("show", f"{revision}:{path}", binary=True)
        except GitError:
            return None

    def changed_files(self, base: str, head: str) -> list[tuple[str, str]]:
        """(status, path) in Git's diff order. ``-z`` keeps non-ASCII and unusual names unquoted."""
        fields = [f for f in self._git("diff", "--name-status", "--no-renames", "-z", base, head).split("\0")]
        rows = []
        for status, path in zip(fields[0::2], fields[1::2], strict=False):
            if status and path:
                rows.append((status[:1], path))
        return rows

    def list_files(self, revision: str, prefix: str) -> list[str]:
        out = self._git("ls-tree", "-r", "-z", "--name-only", revision, "--", prefix)
        return [p for p in out.split("\0") if p]

    def diff(self, base: str, head: str, paths: list[str] | None = None) -> str:
        return self._git("diff", base, head, "--", *(paths or []))

    def export(self, revision: str, destination: Path) -> None:
        """Unpack ``git archive`` with Python's ``data`` filter: links that point outside the snapshot, absolute
        paths, device files and special permissions are refused, so later writes into the snapshot (overlays,
        driver files) can never follow a repository symlink onto the host."""
        destination.mkdir(parents=True, exist_ok=False)
        # The plan hashes Git's committed blobs, so the snapshot must hold those bytes on every machine: a user's own
        # line-ending settings (core.autocrlf=true is the Windows default) must not convert them on the way out.
        archive = self._git("-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "--format=tar", revision,
                            binary=True)
        try:
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
                tar.extractall(destination, filter="data")
        except (tarfile.TarError, OSError) as exc:
            raise GitError(f"refused to unpack the revision snapshot safely: {exc}") from None

    def commit_summary(self, revision: str) -> dict:
        fmt = "%H%x00%an%x00%aI%x00%s"
        sha, author, date, subject = self._git("show", "-s", f"--format={fmt}", revision).strip().split("\0", 3)
        return {"sha": sha, "author": author, "date": date, "subject": subject}


def contained(root: Path, relative: str) -> Path:
    """``root / relative``, refused when the path is absolute, climbs out, or resolves (through any link) outside root."""
    if not relative or relative.startswith(("/", "\\")) or ".." in Path(relative).parts:
        raise GitError(f"path {relative[:120]!r} is not a plain relative path inside the snapshot")
    base = root.resolve()
    target = (root / relative).resolve()
    if target != base and base not in target.parents:
        raise GitError(f"path {relative[:120]!r} resolves outside the snapshot")
    return root / relative


def write_into(root: Path, relative: str, data: bytes | str) -> Path:
    """Write a file inside a snapshot after checking containment of the target and its parent folders."""
    target = contained(root, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    contained(root, relative)  # a parent created above could not have been a link, but check again after mkdir
    if isinstance(data, str):
        target.write_text(data, encoding="utf-8", newline="\n")
    else:
        target.write_bytes(data)
    return target
