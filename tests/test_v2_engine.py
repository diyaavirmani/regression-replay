"""V2 outcomes, plans, policy, SIE layer, GitHub allow-list and recommendations."""

import pytest

from regression_replay.investigate.experiments import generate
from regression_replay.investigate.finalize import recommendations
from regression_replay.investigate.github import GitHub, GitHubError
from regression_replay.investigate.models import (
    Expectation, ExecutionRun, ExperimentSpec, Observation, Scenario, ScenarioOutcome, VersionRef,
)
from regression_replay.investigate.outcomes import contrast_finding, earliest_expected, scenario_outcome
from regression_replay.investigate.plan import InvestigationPlan
from regression_replay.investigate.sie import SieBudget, SieService
from regression_replay.models import digest
from regression_replay.policy import Approval, AuditLog, Policy
from regression_replay.ranking import RankingError

SHA = {k: (c * 40) for k, c in zip(["a", "b", "c", "d"], "abcd", strict=False)}
VERSIONS = [VersionRef(label="1.1.0", ref="t", sha=SHA["a"], kind="release", contains_fix=False),
            VersionRef(label="1.2.0", ref="t", sha=SHA["b"], kind="release", contains_fix=False),
            VersionRef(label="fix", ref="f", sha=SHA["c"], kind="fix", contains_fix=True),
            VersionRef(label="2.0.0", ref="t", sha=SHA["d"], kind="release", contains_fix=True)]


def spec(sym=None, exp=None, role="scenario", eid="e1"):
    return ExperimentSpec(id=eid, scenario_id="i1_s1", template="click_option", role=role,
                          params={"decls": ["--a"], "kwargs": {}, "argv": []}, symptom=sym, expected=exp)


def run(version, eid, value=None, typ="NoneType", exc=None, cls="other", repeat=1):
    return ExecutionRun(version=version, sha=SHA["a"], repeat=repeat, started_at="", finished_at="", duration_s=1, exit_code=0,
                        timed_out=False, image="i", test_file="t", test_file_sha256="x",
                        evidence_dir=f"executions/{version}/run-{repeat}",  # where execute.py writes it
                        observations=[Observation(experiment_id=eid, spec_digest="s", returned=repr(value), returned_type=typ,
                                                  returned_json=value, exception=exc, classification=cls)])


REL = lambda v: Expectation(kind="as_observed_on", version=v)  # noqa: E731


def test_relative_predicates_resolve_from_measurements():
    s = spec(REL("1.2.0"), REL("1.1.0"))
    runs = [run("1.1.0", "e1", None), run("1.2.0", "e1", "False", "str"), run("fix", "e1", None), run("2.0.0", "e1", None)]
    o = scenario_outcome(s, VERSIONS, runs)
    assert o.outcome == "RESOLVED_FOR_SCENARIO" and "resolved from 1.2.0" in " ".join(o.reasons)
    assert o.earliest_expected_tested == "fix"
    still = [run("1.1.0", "e1", None), run("1.2.0", "e1", "False", "str"), run("fix", "e1", "False", "str"), run("2.0.0", "e1", None)]
    assert scenario_outcome(s, VERSIONS, still).outcome == "STILL_REPRODUCIBLE"
    same = [run(v.label, "e1", None) for v in VERSIONS]
    assert scenario_outcome(s, VERSIONS, same).outcome == "NOT_REPRODUCED"


def test_disputed_or_undefined_expectation_needs_clarification():
    runs = [run(v.label, "e1", "False", "str") for v in VERSIONS]
    assert scenario_outcome(spec(REL("1.2.0"), None), VERSIONS, runs).outcome == "NEEDS_CLARIFICATION"


def test_synthetic_intermittent_incompatible_and_not_executed():
    """Synthetic runs (not a real project): repeats that disagree are INTERMITTENT, never resolved."""
    s = spec(Expectation(kind="raises", exception="E"), Expectation(kind="no_exception"))
    flaky = [run("fix", "e1", exc="E", repeat=1), run("fix", "e1", None, repeat=2)]
    assert scenario_outcome(s, VERSIONS, flaky).outcome == "INTERMITTENT"
    setup = run("1.1.0", "e1", cls="incompatible")
    o = scenario_outcome(s, VERSIONS, [setup])
    assert o.outcome == "INCOMPATIBLE" and "not 'unaffected'" not in " ".join(o.reasons[:1])
    assert scenario_outcome(s, VERSIONS, []).outcome == "NOT_EXECUTED"


def test_control_preserved_and_contrast_finding():
    c = spec(None, REL("1.1.0"), role="control")
    assert scenario_outcome(c, VERSIONS, [run(v.label, "e1", True, "bool") for v in VERSIONS]).outcome == "PRESERVED"
    a, b = spec(eid="l"), spec(eid="r")
    runs = [run("2.0.0", "l", "False", "str"), run("2.0.0", "r", None)]
    changed, text = contrast_finding(a, b, [VERSIONS[3]], runs)
    assert changed is True and "2.0.0" in text


def test_earliest_expected_only_among_tested_versions():
    from regression_replay.investigate.models import VersionResult
    rows = [VersionResult(experiment_id="e", version=v, sha=SHA["a"], executions=1, symptom=0, expected=1, other=0,
                          incompatible=0, invalid=0, status=st) for v, st in
            [("1.1.0", "REPRODUCED"), ("1.2.0", "NOT_RUN"), ("fix", "EXPECTED"), ("2.0.0", "EXPECTED")]]
    assert earliest_expected(rows, VERSIONS) == "fix"


def plan(**kw):
    base = dict(investigation_id="x", created_at="t", repository="o/r", repository_url="u", pr_url="p", perspective="after_merge",
                package="pkg", versions=VERSIONS, experiments=[spec()], test_file="t", test_file_sha256="h", image="i", cache_volume="v")
    return InvestigationPlan(**{**base, **kw})


def test_plan_bounds_and_scope_changes(tmp_path):
    p = plan()
    assert p.max_executions == len(VERSIONS) * p.max_repeats
    with pytest.raises(ValueError):
        plan(repeats=3, max_repeats=2)
    with pytest.raises(ValueError):
        plan(max_executions=999)
    approved = Approval(scope_digest=digest(p.scope()), plan_run_id="x", approved_by="h", approved_at="t", channel="c")
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "x"), [approved])
    assert policy.authorize("execute_experiment", p.scope()).allowed
    changed = plan(repeats=1, max_repeats=1)
    assert not policy.authorize("execute_experiment", changed.scope()).allowed


def test_execute_refuses_unapproved_or_altered_test_file(tmp_path):
    from regression_replay.investigate.execute import ExecutionBlocked, execute
    p = plan(test_file_sha256=digest("approved"))
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "x"))
    with pytest.raises(ExecutionBlocked):
        execute(None, None, p, "altered", tmp_path, None, policy)
    with pytest.raises(ExecutionBlocked):
        execute(None, None, p, "approved", tmp_path, None, policy)  # no approval recorded


@pytest.mark.parametrize("tool", ["close_issue", "edit_labels", "post_draft_response", "comment_on_issue",
                                  "execute_reported_code", "modify_release_branch", "install_unapproved_dependency"])
def test_denied_tools_stay_denied_even_with_approvals(tmp_path, tool):
    approvals = [Approval(scope_digest=digest({}), plan_run_id="x", approved_by="h", approved_at="t", channel="c")]
    assert not Policy(AuditLog(tmp_path / "a.jsonl", "x"), approvals).authorize(tool, {}).allowed


def test_github_allow_list_is_read_only(tmp_path):
    gh = GitHub(snapshot_dir=tmp_path, runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network")))
    for path in ["repos/o/r/issues/1/labels", "repos/o/r/pulls/1/merge", "user", "repos/o/r/contents/../secrets",
                 "repos/o/r/actions/secrets"]:
        with pytest.raises(GitHubError):
            gh.get(path)
    with pytest.raises(GitHubError):
        GitHub(snapshot_dir=None, offline=True)
    offline = GitHub(snapshot_dir=tmp_path, offline=True)
    with pytest.raises(GitHubError):
        offline.get("repos/o/r/issues/1")


class FakeClient:
    def __init__(self, payload=None, error=None):
        self.payload, self.error, self.calls = payload, error, 0

    def available(self):
        return True

    def post(self, path, body, method="POST"):
        self.calls += 1
        if self.error:
            raise RankingError(self.error)
        return self.payload, {"X-Trace-ID": "t-1", "Authorization": "Bearer secret"}


def budget(**kw):
    return SieBudget(**{"max_calls": 5, "max_input_chars": 10_000, "max_estimated_credits": 100,
                        "models": ["Qwen/Qwen3-Reranker-4B"], "stages": ["discovery"], **kw})


def approved_policy(tmp_path, b):
    return Policy(AuditLog(tmp_path / "a.jsonl", "x"),
                  [Approval(scope_digest=digest(b.scope()), plan_run_id="s", approved_by="h", approved_at="t", channel="c")])


def test_sie_modes_never_fabricate(tmp_path):
    items = [("1", "a"), ("2", "b")]
    for mode in ("off", "plan"):
        sie = SieService(mode, tmp_path)
        assert sie.score("discovery.rerank", "q", items, None, "p")[0] is None
    rec = SieService("recorded", tmp_path)
    scores, call = rec.score("discovery.rerank", "q", items, None, "p")
    assert scores is None and call.status == "missing_recording"
    nokey = SieService("live", tmp_path, client=None, policy=None, budget=budget())
    assert nokey.score("discovery.rerank", "q", items, None, "p")[1].status == "not_approved"
    unapproved = SieService("live", tmp_path, FakeClient(), Policy(AuditLog(tmp_path / "b.jsonl", "x")), budget())
    assert unapproved.score("discovery.rerank", "q", items, None, "p")[1].status == "not_approved"


def test_sie_live_records_and_replays_without_credentials(tmp_path):
    b = budget()
    payload = {"model": "m", "scores": [{"item_id": "2", "score": 0.9}, {"item_id": "1", "score": 0.1}], "usage": {"input_tokens": 9}}
    client = FakeClient(payload)
    live = SieService("live", tmp_path / "rec", client, approved_policy(tmp_path, b), b, ledger=tmp_path / "ledger.jsonl")
    scores, call = live.score("discovery.rerank", "q", [("1", "a"), ("2", "b")], None, "p")
    assert scores == {"2": 0.9, "1": 0.1} and call.mode == "live" and call.request_id == "t-1"
    stored = next((tmp_path / "rec").glob("*.json")).read_text(encoding="utf-8")
    assert "secret" not in stored and "Authorization" not in stored
    again = SieService("live", tmp_path / "rec", client, approved_policy(tmp_path, b), b)
    assert again.score("discovery.rerank", "q", [("1", "a"), ("2", "b")], None, "p")[1].mode == "recorded"
    assert client.calls == 1
    replay = SieService("recorded", tmp_path / "rec")
    assert replay.score("discovery.rerank", "q", [("1", "a"), ("2", "b")], None, "p")[1].mode == "recorded"


def test_sie_budget_and_ledger_limits(tmp_path):
    b = budget(max_calls=2)
    payload = {"scores": [{"item_id": "1", "score": 0.5}]}
    ledger = tmp_path / "ledger.jsonl"
    for i in range(2):
        s = SieService("live", tmp_path / "r", FakeClient(payload), approved_policy(tmp_path, b), b, ledger=ledger)
        assert s.score("discovery.rerank", f"q{i}", [("1", "a")], None, "p")[1].status == "ok"
    s = SieService("live", tmp_path / "r", FakeClient(payload), approved_policy(tmp_path, b), b, ledger=ledger)
    assert s.score("discovery.rerank", "q9", [("1", "a")], None, "p")[1].status == "budget_exceeded"
    wrong_stage = SieService("live", tmp_path / "r2", FakeClient(payload), approved_policy(tmp_path, budget()), budget())
    assert wrong_stage.score("classification.x", "q", [("1", "a")], None, "p")[1].status == "budget_exceeded"


@pytest.mark.parametrize("payload", [{"scores": [{"item_id": "zzz", "score": 1}]}, {"scores": []},
                                     {"scores": [{"item_id": "1", "score": float("nan")}]}, {"nope": 1}])
def test_sie_invalid_responses_are_rejected(tmp_path, payload):
    b = budget()
    s = SieService("live", tmp_path, FakeClient(payload), approved_policy(tmp_path, b), b)
    scores, call = s.score("discovery.rerank", "q", [("1", "a")], None, "p")
    assert scores is None and s.calls[-1].status == "invalid_response"


def test_sie_errors_fall_back(tmp_path):
    b = budget()
    s = SieService("live", tmp_path, FakeClient(error="SIE returned HTTP 500"), approved_policy(tmp_path, b), b)
    scores, call = s.score("discovery.rerank", "q", [("1", "a")], None, "p")
    assert scores is None and call.status == "error" and "500" in call.error


def scenario(sid, origin="report", disputed=False):
    return Scenario(id=sid, title="t", perspective="after_merge", sources=["u"],
                    extraction={"origin": origin, "disputed": disputed, "template": "click_option"})


def complete(record, specs, versions=None, runs=()):
    """The evidence ledger and run dicts when every experiment has a valid observation on every version in its one
    planned repeat. These tests are about the rules over outcomes; missing evidence is tested in test_decision_*.py."""
    from regression_replay.investigate import decision
    versions = PR_VERSIONS if versions is None else versions
    record = record | {"experiments": [s.model_dump() for s in specs.values()], "versions": [v.model_dump() for v in versions]}
    raw = [r.model_dump() for r in runs]
    seen = {(r["version"], o["experiment_id"]) for r in raw for o in r["observations"]}
    raw += [run(v.label, e).model_dump() for v in versions for e in specs if (v.label, e) not in seen]
    return decision.ledger(record, {"repeats": 1}, raw), raw


def test_closure_only_when_every_report_scenario_is_resolved():
    record = {"pr": {"number": 9}, "repository": "o/r", "related": [{"number": 1, "state": "open"}], "selected": [1],
              "scenarios": [scenario("i1_s1").model_dump(), scenario("i1_s2").model_dump()], "same_configuration": []}
    specs = {"a": spec(eid="a"), "b": spec(eid="b")}
    led = complete(record, specs)[0]
    ok = [ScenarioOutcome(scenario_id="i1_s1", experiment_id="a", outcome="RESOLVED_FOR_SCENARIO", reasons=[]),
          ScenarioOutcome(scenario_id="i1_s2", experiment_id="b", outcome="RESOLVED_FOR_SCENARIO", reasons=[])]
    assert recommendations(record, ok, specs, [], [], led)[0].action == "Evidence supports closure for the reported scenario"
    mixed = [ok[0], ok[1].model_copy(update={"outcome": "NOT_EXECUTED", "experiment_id": None})]
    assert recommendations(record, mixed, specs, [], [], led)[0].action != "Evidence supports closure for the reported scenario"
    still = [ok[0], ok[1].model_copy(update={"outcome": "STILL_REPRODUCIBLE"})]
    assert recommendations(record, still, specs, [], [], led)[0].action == "Keep open for further investigation"
    # the same evidence on an issue that was already closed asks for a review of the closure, never to keep it open
    closed = {**record, "related": [{"number": 1, "state": "closed"}]}
    rec = recommendations(closed, still, specs, [], [], led)[0]
    assert rec.action == "Review the closure decision"
    assert any("already closed" in r for r in rec.reasons)


def test_generated_experiments_drop_expectation_when_disputed():
    sc = scenario("i1_s1", disputed=True)
    sc = sc.model_copy(update={"extraction": {**sc.extraction, "option": {"decls": ["--a"], "kwargs": {"flag_value": "x", "default": False}},
                                              "bad_versions": ["1.2.0"], "good_versions": ["1.1.0"], "role": "scenario"},
                               "signature": {"template": "click_option"}})
    gen = generate([sc], {"1.1.0", "1.2.0"}, "click")
    main = next(s for s in gen.specs if s.role == "scenario")
    assert main.expected is None and main.symptom.relative


def test_rendered_tests_carry_the_approved_spec_fingerprint():
    from regression_replay.investigate.templates import render
    call = ExperimentSpec(id="c1", scenario_id="i1_s1", template="python_call",
                          params={"module": "pkg", "function": "f", "args": [{"float": "inf"}], "kwargs": {}},
                          symptom=Expectation(kind="raises", exception="OverflowError"))
    src = render([call, spec()], "pkg")
    assert call.fingerprint() in src and spec().fingerprint() in src


PR_VERSIONS = [VersionRef(label="1.2.0", ref="t", sha=SHA["a"], kind="release", contains_fix=False),
               VersionRef(label="pre-fix", ref="p", sha=SHA["b"], kind="pre_fix", contains_fix=False),
               VersionRef(label="fix", ref="f", sha=SHA["c"], kind="fix", contains_fix=True),
               VersionRef(label="2.0.0", ref="t", sha=SHA["d"], kind="release", contains_fix=True)]


def exited(version, eid):
    r = run(version, eid, exc="NoValueRecorded")
    o = r.observations[0].model_copy(update={"returned": None, "returned_type": None, "exit_code": 2,
                                             "output": "Error: Option '--a' requires an argument.\n"})
    return r.model_copy(update={"observations": [o]})


def test_control_that_changes_at_the_pr_is_named_and_blocks_closure():
    c = spec(None, REL("1.2.0"), role="control", eid="c")
    runs = [run("1.2.0", "c", "x", "str"), run("pre-fix", "c", "x", "str"), exited("fix", "c"), exited("2.0.0", "c")]
    o = scenario_outcome(c, PR_VERSIONS, runs)
    assert o.outcome == "INCONCLUSIVE" and o.changed_by_pr
    assert "pre-fix returned 'x' (str)" in o.changed_by_pr and "fix exited 2 before receiving a value: Error" in o.changed_by_pr
    steady = scenario_outcome(c, PR_VERSIONS, [run(v.label, "c", "x", "str") for v in PR_VERSIONS])
    assert steady.outcome == "PRESERVED" and steady.changed_by_pr is None

    record = {"pr": {"number": 9}, "repository": "o/r", "related": [{"number": 1, "state": "open"}], "selected": [1],
              "scenarios": [scenario("i1_s1").model_dump()], "same_configuration": []}
    specs = {"a": spec(eid="a"), "c": c}
    resolved = ScenarioOutcome(scenario_id="i1_s1", experiment_id="a", outcome="RESOLVED_FOR_SCENARIO", reasons=[])
    led = complete(record, specs, PR_VERSIONS, runs)[0]
    recs = recommendations(record, [resolved, o], specs, [], [], led)
    assert recs[0].action == "Keep open for further investigation"
    assert any(r.action == "Review a behaviour change introduced by the PR" for r in recs)
    texts, cov = drafts_for(record, [resolved, o], runs, specs, PR_VERSIONS)
    assert "did change at PR #9" in texts[1] and "found through a control, not by reproducing the report directly" in texts[1]
    assert "We reproduced" not in texts[1]
    assert cov["issues"][0]["flags"]["behaviour_changed"]
    assert recommendations(record, [resolved, steady], specs, [], [], led)[0].action == \
        "Evidence supports closure for the reported scenario"


def drafts_for(record, outcomes, runs, specs, versions):
    """Drafts the way finalize() writes them (finalize.decide: ledger, recommendations, decision record, drafts), from
    coverage, outcomes and the decision record rather than from the action text."""
    from regression_replay.investigate.finalize import decide
    record = record | {"experiments": [s.model_dump() for s in specs.values()], "not_executed": {},
                       "versions": [v.model_dump() for v in versions]}
    led, raw = complete(record, specs, versions, runs)
    d = decide(record, outcomes, [], [], {"repeats": 1}, raw, led)
    return {n: r["text"] for n, r in d["replies"].items()}, d["coverage"]


def test_not_reproduced_draft_does_not_claim_the_symptom_persists():
    record = {"pr": {"number": 9}, "repository": "o/r", "related": [{"number": 1, "state": "open"}], "selected": [1],
              "scenarios": [scenario("i1_s1").model_dump()], "same_configuration": []}
    a = spec(REL("1.2.0"), REL("1.1.0"), eid="a")
    runs = [run(v.label, "a", 1, "int") for v in VERSIONS]
    o = scenario_outcome(a, VERSIONS, runs)
    assert o.outcome == "NOT_REPRODUCED"
    rec = recommendations(record, [o], {"a": a}, [], [], complete(record, {"a": a}, VERSIONS, runs)[0])[0]
    assert rec.action == "Keep open for further investigation"
    texts, _ = drafts_for(record, [o], runs, {"a": a}, VERSIONS)
    assert "still" not in texts[1] and "We reproduced" not in texts[1]
    assert "did not reproduce the reported difference" in texts[1]
