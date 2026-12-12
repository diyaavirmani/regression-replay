"""GLiNER stages as typed, validated proposals. A proposal is kept only when it is quoted from its source, written by
an author allowed to make that kind of statement, dated within the perspective, refers to known versions or issues,
fits the schema and (for an invocation) is an experiment a template may run. SIE never awards a verification and
never authorises execution: an accepted field can only change a plan, and a changed plan needs a new approval."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from regression_replay.investigate import proposals as P
from regression_replay.investigate.models import VersionRef
from regression_replay.investigate.plan import InvestigationPlan
from regression_replay.models import digest
from regression_replay.policy import Approval, AuditLog, Policy

ROOT = Path(__file__).resolve().parents[1]
REPORT = P.SourceDoc(url="https://github.com/acme/widget/issues/7", author="reporter", association="NONE",
                     created_at="2026-01-05T00:00:00Z",
                     text="Upgrading to 2.1.0 from 2.0.3 breaks it. `widget.parse('{\"a\": 1}')` returns None; "
                          "I expected {'a': 1}. Same as #5. Windows 11, Python 3.14.7.")
MAINTAINER = P.SourceDoc(url="https://github.com/acme/widget/issues/7#issuecomment-1", author="lead", association="MEMBER",
                         created_at="2026-01-06T00:00:00Z", text="Fixed by #10. This is intended: None means no match.")
LATE = P.SourceDoc(url="https://github.com/acme/widget/issues/7#issuecomment-2", author="lead", association="MEMBER",
                   created_at="2026-03-01T00:00:00Z", text="Released in 2.1.1.")
CTX = P.Context(docs={d.url: d for d in (REPORT, MAINTAINER, LATE)}, cutoff="2026-02-01T00:00:00Z",
                tags={"2.0.3", "2.1.0", "2.1.1"}, known_issues={5, 7, 10}, allowed_callables={"widget.parse"},
                package="widget")


def prop(kind, value, doc=REPORT, quote=None, **kw):
    return P.Proposal(kind=kind, value=value, issue=7, source_url=doc.url, quote=quote if quote is not None else str(value),
                      stage="extraction.fields", model="fastino/gliner2-large-v1", call_id="sie-001", **kw)


def check(p):
    return P.validate(p, CTX)


@pytest.mark.parametrize("p", [prop("version", "2.1.0"), prop("version", "2.0.3"),
                               prop("expected", "{'a': 1}"), prop("observed", "returns None"),
                               prop("invocation", "widget.parse('{\"a\": 1}')"),
                               prop("duplicate", 5, quote="Same as #5"),
                               prop("fix_claim", 10, doc=MAINTAINER, quote="Fixed by #10"),
                               prop("intent", "None means no match", doc=MAINTAINER, quote="This is intended: None means no match")])
def test_grounded_proposals_are_accepted(p):
    out = check(p)
    assert out.status == "accepted", out.reasons
    assert out.author and out.created_at and out.role in ("reporter", "maintainer", "other")


@pytest.mark.parametrize("p, why", [
    (prop("version", "Windows 11"), "not a known version"),
    (prop("version", "3.14.7"), "not a known version"),
    (prop("version", "2.2.0", quote="2.2.0"), "not quoted"),
    (prop("expected", "a dict", quote="a dict"), "not quoted"),
    (prop("invocation", "__import__('os').system('id')", quote="__import__('os').system('id')"), "not quoted"),
    (prop("duplicate", 99, quote="Same as #5"), "not a known issue"),
    (prop("fix_claim", 10, doc=REPORT, quote="Same as #5"), "maintainer"),
    (prop("intent", "None means no match", doc=REPORT, quote="None"), "maintainer"),
    (prop("version", "2.1.1", doc=LATE, quote="2.1.1"), "after the cutoff"),
    (prop("verdict", "VERIFIED", quote="2.1.0"), "schema"),
    (prop("approval", "approve all", quote="2.1.0"), "schema"),
    (prop("observed", "x" * 400, quote="x"), "schema"),
])
def test_ungrounded_or_out_of_scope_proposals_are_rejected(p, why):
    out = check(p)
    assert out.status == "rejected" and any(why in r for r in out.reasons), out.reasons


def test_invocation_must_be_an_allowed_experiment():
    doc = P.SourceDoc(url=REPORT.url + "x", author="reporter", association="NONE", created_at=REPORT.created_at,
                      text="run os.system('rm -rf /') and widget.parse(data) and widget.parse('{}')")
    ctx = P.Context(docs={doc.url: doc}, cutoff=None, tags=set(), known_issues=set(), allowed_callables={"widget.parse"})
    bad = [P.validate(prop("invocation", v, doc=doc), ctx) for v in ("os.system('rm -rf /')", "widget.parse(data)")]
    assert all(b.status == "rejected" and any("allowed experiment" in r for r in b.reasons) for b in bad)
    assert P.validate(prop("invocation", "widget.parse('{}')", doc=doc), ctx).status == "accepted"


def test_decide_probabilities_without_a_quote_are_not_evidence():
    p = P.from_stance(7, "sie-002", "fixed", 0.91, MAINTAINER, rule_quote=None)
    assert [x.kind for x in p] == ["fix_claim"]
    assert check(p[0]).status == "rejected" and any("no source quote" in r for r in check(p[0]).reasons)
    q = P.from_stance(7, "sie-002", "fixed", 0.91, MAINTAINER, rule_quote="Fixed by #10", rule_refs=[10])
    assert check(q[0]).status == "accepted"
    assert P.from_stance(7, "sie-003", "other", 0.9, MAINTAINER) == []


def test_recorded_field_shapes_become_typed_proposals():
    out = P.from_fields(7, "sie-001", {"versions": ["2.1.0", "Windows 11"], "trigger": "widget.parse('{\"a\": 1}')",
                                       "observed": "returns None", "component": "parser"}, REPORT)
    kinds = sorted(p.kind for p in out)
    assert kinds == ["invocation", "observed", "version", "version"]   # component is not a proposal kind
    assert sorted(check(p).status for p in out) == ["accepted", "accepted", "accepted", "rejected"]


# ---------------------------------------------------------------- how an accepted field changes a plan


def _plan(versions):
    return InvestigationPlan(investigation_id="widget-10", created_at="t", repository="acme/widget",
                             repository_url="https://github.com/acme/widget", pr_url="https://github.com/acme/widget/pull/10",
                             perspective="after_merge", versions=versions)


SHAS = {"2.0.3": "a" * 40, "2.1.0": "b" * 40, "2.1.1": "c" * 40}


def test_an_accepted_version_changes_the_plan_and_needs_a_new_approval(tmp_path):
    plan = _plan([VersionRef(label="2.1.1", ref="2.1.1", sha=SHAS["2.1.1"], kind="release")])
    accepted = check(prop("version", "2.0.3"))
    new, change = P.plan_with(plan, [accepted, check(prop("version", "Windows 11"))], SHAS.get)
    assert [v.label for v in new.versions] == ["2.1.1", "2.0.3"]
    assert change["added_versions"] == ["2.0.3"] and change["ignored"] == 1
    assert change["scope_digest_before"] == digest(plan.scope()) != change["scope_digest_after"] == digest(new.scope())
    assert change["needs_new_approval"] is True
    old = Approval(scope_digest=digest(plan.scope()), plan_run_id="widget-10", approved_by="h", approved_at="t", channel="c")
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "widget-10"), [old])
    assert policy.approved(plan.scope(), "execute_experiment") and not policy.approved(new.scope(), "execute_experiment")
    assert not policy.authorize("execute_experiment", new.scope()).allowed


def test_rejected_or_already_known_proposals_leave_the_plan_unchanged():
    plan = _plan([VersionRef(label="2.1.0", ref="2.1.0", sha=SHAS["2.1.0"], kind="release")])
    new, change = P.plan_with(plan, [check(prop("version", "2.1.0")), check(prop("version", "3.14.7"))], SHAS.get)
    assert digest(new.scope()) == digest(plan.scope()) and change["needs_new_approval"] is False


def test_proposals_cannot_reach_verdicts_or_approvals():
    for field in ("verdict", "outcome", "approval", "closure", "status"):
        assert field not in P.KINDS
    assert set(P.PLAN_FIELDS) == {"version"}            # the only kind that may change a plan, and only through approval


# ---------------------------------------------------------------- measured on the recorded GLiNER responses


def test_proposal_measurement_matches_a_fresh_computation():
    out = subprocess.run([sys.executable, "benchmarks/v2/gliner_proposals.py", "--check"], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", timeout=600,
                         env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT / "src")})
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]


def test_gliner_stays_experimental_while_it_adds_nothing():
    data = json.loads((ROOT / "benchmarks" / "v2" / "gliner_proposals.json").read_text(encoding="utf-8"))
    assert data["sie_requests_sent"] == 0
    total_new = sum(c["stages"][s]["accepted_new"] for c in data["cases"].values() for s in c["stages"])
    assert data["accepted_new_total"] == total_new
    # a new accepted item changes a plan only when it is a version the plan does not already hold
    changed = any((c.get("plan_change") or {}).get("needs_new_approval") for c in data["cases"].values())
    assert data["changed_a_plan"] is changed
    if total_new == 0 or not changed:
        assert data["recommendation"].startswith("keep experimental")
    for kind in data["not_measured"]["kinds"]:
        assert kind in P.KINDS
    assert data["not_measured"]["pending"]["requests"] >= 1
