"""The SQLite history is an index of run directories, not a second source of truth."""
from regression_replay.history import list_runs, record


def test_record_and_list_runs(tmp_path):
    run = tmp_path / "r1"
    run.mkdir()
    summary = {"run_id": "r1", "state": "VERIFIED", "final_verdict": "VERIFIED",
               "plan": {"repository": "x/y", "baseline": "a" * 40, "candidate": "b" * 40, "primary_strategy": "bm25",
                        "claim": {"observable_assertion": "boom"}, "attempts": [{"selector": "t::a"}]},
               "attempts": [{"attempt": {"selector": "t::a"}}], "events": [{"timestamp": "2026-12-04T00:00:00Z"}]}
    record(run, summary)
    record(run, summary)  # idempotent per run_id
    rows = list_runs(tmp_path)
    assert len(rows) == 1 and rows[0]["verdict"] == "VERIFIED" and rows[0]["selected"] == "t::a"


def test_missing_history_is_empty(tmp_path):
    assert list_runs(tmp_path) == []
