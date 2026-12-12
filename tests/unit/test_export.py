"""Exported evidence bundles hold only allow-listed files, no local paths and no history database."""
import json

from regression_replay import cli


def test_export_of_a_blocked_run(tmp_path, capsys):
    runs, dest = tmp_path / "runs", tmp_path / "evidence"
    assert cli.main(["demo-blocked", "--runs-dir", str(runs)]) == 0
    run = next(p for p in runs.iterdir() if p.is_dir())
    (run / "stray-private-notes.txt").write_text("not for export", encoding="utf-8", newline="\n")
    capsys.readouterr()
    assert cli.main(["export", str(run), "--dest", str(dest)]) == 0
    bundle = dest / run.name
    names = {p.name for p in bundle.rglob("*") if p.is_file()}
    assert {"events.jsonl", "audit.jsonl", "blocked.json", "report.html"} <= names
    assert "stray-private-notes.txt" not in names
    assert not list(dest.glob("*.sqlite"))
    for path in bundle.rglob("*"):
        if path.is_file():
            assert str(tmp_path) not in path.read_text(errors="replace", encoding="utf-8"), path.name
    assert json.loads((bundle / "blocked.json").read_text(encoding="utf-8"))["execution_launches"] == 0
