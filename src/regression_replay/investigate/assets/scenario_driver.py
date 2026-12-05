"""Regression Replay V2 scenario driver. Runs inside the disposable container only.

usage: scenario_driver.py <package> <test-file>

1. Install the revision under /work into a private target directory, offline, with the build backend
   that dependency preparation placed in the venv (no index, no network).
2. Record where <package> is imported from and the SHA-256 of every module file, so the host can prove
   that this revision's own source ran.
3. Run pytest on the generated, approved test file only, with JUnit XML output. The tests write their
   observations under /work/.rr-out/observations.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

OUT = Path("/work/.rr-out")
SITE = "/tmp/rr-site"


def main() -> int:
    package, test_file = sys.argv[1:3]
    OUT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    install = subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--no-build-isolation",
                              "--target", SITE, "/work"], capture_output=True, text=True, env=env)
    (OUT / "install.log").write_text(install.stdout[-4000:] + install.stderr[-4000:])
    if install.returncode != 0:
        print("rr: package installation failed", file=sys.stderr)
        return 70
    env["PYTHONPATH"] = SITE
    probe = ("import hashlib, importlib, json, pathlib, sys; m = importlib.import_module(sys.argv[1]); "
             "root = pathlib.Path(m.__file__).parent; "
             "print(json.dumps({'file': m.__file__, 'files': {str(p.relative_to(root)): "
             "hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob('*.py'))}}))")
    origin = subprocess.run([sys.executable, "-c", probe, package], capture_output=True, text=True, env=env, cwd="/tmp")
    (OUT / "origin.json").write_text(origin.stdout.strip() or json.dumps({"error": origin.stderr[-2000:]}))
    # -p no:cacheprovider keeps the snapshot clean; -c /dev/null ignores the project's pytest configuration
    # (for example filterwarnings=error), so the experiment observes the library, not the test settings.
    proc = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-c", "/dev/null",
                           "--rootdir", "/work", "-rA", f"--junitxml={OUT / 'junit.xml'}", "-o", "junit_family=xunit2",
                           test_file], env=env, cwd="/work")
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
