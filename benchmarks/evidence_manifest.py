"""Byte manifest of the recorded evidence: every file under evidence/ (except the regenerated/ folders, which
benchmarks/v2/regenerate.py rebuilds and checks) and benchmarks/runs.json, each with its SHA-256.

    python benchmarks/evidence_manifest.py               # check every listed file, and that nothing is unlisted
    python benchmarks/evidence_manifest.py --add DIR     # list new evidence; never changes a line already listed

The format is the one sha256sum and shasum read, so the same check needs no Python:

    shasum -a 256 -c benchmarks/evidence.sha256          # macOS; sha256sum -c on Linux

The first version lists the bytes of the original submission (commit 8873a48, 2026-12-09). Recorded evidence is
never rewritten, so an existing line never changes: new evidence only adds lines, and a mismatch means the file
changed, not the manifest. benchmarks/recheck.py and site/build.py --check run this check too.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path("benchmarks") / "evidence.sha256"
REGISTRY = "benchmarks/runs.json"
OS_METADATA = {".DS_Store", "Thumbs.db", "desktop.ini"}  # written by file browsers, never by rr
LINE = re.compile(r"([0-9a-f]{64})  (\S.*)")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _excluded(rel: str) -> bool:
    parts = rel.split("/")
    return "regenerated" in parts[:-1] or "__pycache__" in parts or parts[-1] in OS_METADATA


def recorded_files(root: Path = ROOT) -> list[str]:
    """Every file the manifest must cover, as POSIX paths relative to the repository root."""
    found = [p.relative_to(root).as_posix() for p in (root / "evidence").rglob("*") if p.is_file()]
    found = [rel for rel in found if not _excluded(rel)]
    if (root / REGISTRY).is_file():
        found.append(REGISTRY)
    return sorted(found)


def read(root: Path = ROOT) -> dict[str, str]:
    """path -> SHA-256. A malformed or repeated line is an error, never skipped."""
    listed: dict[str, str] = {}
    raw = (root / MANIFEST).read_bytes()
    if b"\r" in raw:
        raise ValueError(f"{MANIFEST.as_posix()} has a carriage return; it must use LF line endings")
    for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        m = LINE.fullmatch(line)
        if not m:
            raise ValueError(f"{MANIFEST.as_posix()} line {number} is not '<sha256>  <path>'")
        digest, rel = m.groups()
        if rel in listed:
            raise ValueError(f"{MANIFEST.as_posix()} lists {rel} twice")
        listed[rel] = digest
    return listed


def check(root: Path = ROOT) -> list[str]:
    """Problems with the recorded evidence: a listed file missing or changed, or a recorded file not listed."""
    if not (root / MANIFEST).is_file():
        return [f"{MANIFEST.as_posix()} is missing, so the recorded evidence cannot be checked byte for byte"]
    try:
        listed = read(root)
    except (ValueError, UnicodeDecodeError) as exc:
        return [str(exc)]
    problems = []
    for rel, digest in listed.items():
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel} is listed in {MANIFEST.as_posix()} but missing")
        elif _sha256(path) != digest:
            problems.append(f"{rel} does not match its SHA-256 in {MANIFEST.as_posix()}")
    problems += [f"{rel} is recorded evidence but not listed in {MANIFEST.as_posix()} (add it with "
                 f"python benchmarks/evidence_manifest.py --add)" for rel in recorded_files(root) if rel not in listed]
    return problems


def add(targets: list[str], root: Path = ROOT) -> list[str]:
    """Append the unlisted recorded files under each target. Refuses (and writes nothing) when a listed file changed."""
    listed = read(root) if (root / MANIFEST).is_file() else {}
    changed = [rel for rel, digest in listed.items() if (root / rel).is_file() and _sha256(root / rel) != digest]
    if changed:
        raise SystemExit("refusing to add: listed files changed, and a listed line is never rewritten:\n  "
                         + "\n  ".join(changed))
    prefixes = [(Path(t) if Path(t).is_absolute() else root / t).resolve().relative_to(root.resolve()).as_posix()
                for t in targets]  # a relative target is relative to the repository root
    new = [rel for rel in recorded_files(root) if rel not in listed
           and any(rel == p or rel.startswith(p.rstrip("/") + "/") or p == "." for p in prefixes)]
    lines = [f"{d}  {r}" for r, d in listed.items()] + [f"{_sha256(root / r)}  {r}" for r in new]
    (root / MANIFEST).write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return new


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--add", nargs="+", metavar="PATH", help="list the new recorded files under these paths")
    args = parser.parse_args()
    if args.add:
        new = add([str(Path(t).resolve()) for t in args.add])  # paths on the command line are relative to the cwd
        print(f"added {len(new)} file(s) to {MANIFEST.as_posix()}")
    problems = check()
    if problems:
        print("MISMATCH:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    print(f"{len(read())} recorded files match {MANIFEST.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
