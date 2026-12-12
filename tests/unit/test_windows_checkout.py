"""The offline proof on a Windows-style checkout: CRLF conversion, a path with spaces, no implicit text encoding.

A judge reported that `python benchmarks/recheck.py` failed on Windows. Two causes were reproduced:

* Git's ``core.autocrlf=true`` (the usual Windows default) rewrote archived JUnit XML to CRLF on checkout, so every
  recorded SHA-256 digest mismatched and all 11 attempts came back UNVERIFIED. ``.gitattributes`` now marks recorded
  evidence and generated results ``-text``, so Git never converts them.
* ``benchmarks/challenge/synthetic.py`` wrote generated XML in text mode after hashing it, which on Windows adds CR
  bytes. It now hashes and writes the same UTF-8 bytes.

These tests clone the committed tree (``HEAD``) with ``core.autocrlf=true`` into a directory whose path contains
spaces and run the proof there with implicit-encoding text I/O turned into an error, then flip one byte in a copied
JUnit file and require the proof to fail. Integrity is never relaxed: the same strict byte hashes are checked.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GIT = shutil.which("git")
# one archived JUnit report (humanize #354, attempt 1, first candidate-side run)
SAMPLE = "evidence/humanize-354-20261204T094750Z-4c84ae/attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml"


def _git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run([GIT, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout


def _is_checkout() -> bool:
    if GIT is None:
        return False
    try:
        return _git("rev-parse", "--show-toplevel").strip() != "" and (ROOT / "evidence").is_dir()
    except (subprocess.CalledProcessError, OSError):
        return False


pytestmark = pytest.mark.skipif(not _is_checkout(), reason="needs a Git checkout of the repository (not an sdist)")


def _proof(clone: Path) -> subprocess.CompletedProcess:
    """Run the one-command offline proof inside ``clone``, isolated from this checkout (-I) and with every text read
    or write that relies on the platform's default encoding raised as an error, as cp1252 would break it on Windows."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "SIE_"))}
    return subprocess.run([sys.executable, "-I", "-X", "warn_default_encoding", "-W", "error::EncodingWarning",
                           str(clone / "benchmarks" / "recheck.py")], cwd=clone, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, timeout=600)


@pytest.fixture(scope="module")
def crlf_clone():
    """A short base directory: the longest archived evidence path is 184 characters, and Windows refuses paths over
    260 unless long paths are enabled, so a clone under pytest's deep temporary tree would lose files there.
    The README's Windows quick start says the same (clone to a short path, or enable core.longpaths)."""
    head = _git("rev-parse", "HEAD").strip()
    base = Path(tempfile.mkdtemp(prefix="rr proof "))
    clone = base / "rr copy"
    try:
        # autocrlf is set before any file is materialised, as on a fresh Windows clone
        subprocess.run([GIT, "clone", "--quiet", "--no-checkout", "-c", "core.autocrlf=true", str(ROOT), str(clone)],
                       check=True, capture_output=True)
        _git("checkout", "--quiet", "--detach", head, cwd=clone)
        yield clone
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_recorded_evidence_is_never_converted_by_git():
    attrs = _git("check-attr", "text", "--", SAMPLE, "benchmarks/results/recheck.json", "README.md")
    assert f"{SAMPLE}: text: unset" in attrs
    assert "benchmarks/results/recheck.json: text: unset" in attrs
    assert "README.md: text: auto" in attrs


def test_crlf_checkout_keeps_every_evidence_byte(crlf_clone):
    rows = _git("ls-files", "--eol", "--", "evidence", "benchmarks/results", cwd=crlf_clone).splitlines()
    assert len(rows) > 1000
    changed = [r for r in rows if r.split()[0].removeprefix("i/") != r.split()[1].removeprefix("w/")]
    assert changed == []
    assert all("attr/-text" in r for r in rows)
    # the archived XML is byte-identical to the committed blob
    blob = subprocess.run([GIT, "cat-file", "blob", f"HEAD:{SAMPLE}"], cwd=crlf_clone, capture_output=True,
                          check=True).stdout
    assert b"\r\n" not in blob
    assert (crlf_clone / SAMPLE).read_bytes() == blob


def test_offline_proof_passes_on_a_crlf_checkout_in_a_path_with_spaces(crlf_clone):
    proc = _proof(crlf_clone)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    assert "OK: every check above was recomputed from committed evidence and matches" in proc.stdout
    assert "MISMATCH" not in proc.stdout + proc.stderr
    assert "Attempts 11:" in proc.stdout
    # regenerating the results changed nothing that is committed
    assert _git("status", "--porcelain", cwd=crlf_clone) == ""


def test_one_changed_byte_in_a_copied_junit_file_fails_the_proof(crlf_clone):
    copy = crlf_clone.parent / "negative copy"
    shutil.copytree(crlf_clone, copy, ignore=shutil.ignore_patterns(".git"))
    target = copy / SAMPLE
    data = bytearray(target.read_bytes())
    index = data.index(b"testcase")
    data[index] = ord("T")  # one byte, same length
    target.write_bytes(bytes(data))
    proc = _proof(copy)
    assert proc.returncode != 0, proc.stdout[-3000:]
    assert "MISMATCH:" in proc.stderr
    assert "humanize-354-20261204T094750Z-4c84ae attempt 1: candidate run 1: junit.xml does not match its recorded " \
           "SHA-256" in proc.stderr


@pytest.mark.parametrize("rel, old, new, message", [
    # report.json feeds the evidence index and the dashboard's run verdicts
    ("evidence/kestra-231-blind-bm25-20261204T101745Z-807013/report.json", b'"final_verdict": "UNVERIFIED"',
     b'"final_verdict": "VERIFIED"', "report.json does not match its SHA-256 in benchmarks/evidence.sha256"),
    # one LF replaced by CR in the committed results, invisible to a text-mode comparison
    ("benchmarks/results/recheck.json", b"\n", b"\r", "benchmarks/results/recheck.json is missing or differs"),
])
def test_a_changed_record_or_result_fails_the_proof(crlf_clone, rel, old, new, message):
    copy = crlf_clone.parent / f"negative copy {Path(rel).name}"
    shutil.copytree(crlf_clone, copy, ignore=shutil.ignore_patterns(".git"))
    target = copy / rel
    data = target.read_bytes()
    assert old in data
    target.write_bytes(data.replace(old, new, 1))
    proc = _proof(copy)
    assert proc.returncode != 0, proc.stdout[-3000:]
    assert message in proc.stderr
