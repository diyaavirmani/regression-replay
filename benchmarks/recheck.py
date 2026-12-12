"""Independently re-check every recorded test replay from committed evidence. No keys, Docker or upstream clones.

    python benchmarks/recheck.py           # check: recompute everything, compare, exit 1 on any mismatch
    python benchmarks/recheck.py --write   # also regenerate benchmarks/results/recheck.json

For every attempt registered in benchmarks/runs.json it:
  1. verifies the evidence: each JUnit XML against its recorded SHA-256, the test source (evidence/sources/) against the
     recorded test_file_sha256, the claim fingerprint recomputed from the stored claim, the approved scope against the
     recorded approval digest and the plan, and the attempt record against the plan;
  2. reproduces the recorded verdict with the rules it was recorded under (src/regression_replay/rules_v1.py) from the
     stored records, so a tampered stored verdict or flag is caught;
  3. recomputes the verdict with the current rules from the re-parsed XML and the approved source, against the
     approved attempt (same code path as the live runner), and lists every changed verdict with its reason;
  4. compares the verifier with a plain red-to-green check on the labelled controls, as recorded and as recomputed.
Then it prints the four-cell #231 diagnostic and the synthetic one (retrospective re-analyses of saved observations,
not new executions) and fails if any cell differs from benchmarks/diagnostics.json. The committed
benchmarks/results/recheck.json must equal a fresh computation. Original evidence and benchmarks/results/metrics.json
are never modified.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "benchmarks"))
sys.path.insert(0, str(ROOT / "benchmarks" / "challenge"))

import evaluate  # noqa: E402
import evidence_manifest  # noqa: E402
import synthetic  # noqa: E402

from regression_replay import rules_v1, rules_v2  # noqa: E402
from regression_replay.models import Claim, SideRun  # noqa: E402
from regression_replay.recheck import SourceStore, recheck_attempt  # noqa: E402
from regression_replay.verify import RULES  # noqa: E402

OUT = ROOT / "benchmarks" / "results" / "recheck.json"
SCHEMA = "regression-replay/recheck/1"
RULE_CHANGES = [
    "a condition is matched only in evidence tied to the failing assertion: its whole statement, its message, the "
    "values recorded for that invocation and the inputs it builds; never elsewhere in the test method or file",
    "a missing exception or a failed value check with no condition, or with only generic single words such as "
    "'null' or 'warn', is UNVERIFIED with the missing evidence named (v1 accepted an empty condition list)",
    "claims may state structured input and observable conditions, each fragment quoted from the report",
    "decide recomputes every match from the parsed evidence; stored failure_match flags are only compared",
    "runs are checked against the approved attempt: revisions, selector, test file and hash, overlay digest, image "
    "and the plan's repeat count; mixed present and missing overlay digests and duplicate or unexpected repeat ids "
    "are rejected",
    "the claim fingerprint is recomputed from the claim and bound into the approval scope",
]
RULE_CHANGES_V3 = [
    "a positive verdict needs a typed proof chain at one invocation and parameter instance: the reported callable "
    "with the reported argument (position or keyword) and typed value, the baseline symptom at that call, and the "
    "candidate outcome from an observation or an executed assertion that entails the claim's typed predicate",
    "values are compared by type and content, never as whitespace-squashed text; a value in a message, test or "
    "parameter name, expected operand or adjacent call never establishes the input",
    "a claim without typed conditions abstains unless its triggering_input is one call with literal arguments and its "
    "observable names one exception type",
    "every repeat must agree on the observed result; the approved test source must hash to the approved digest",
]
RECHECKED = [
    "every recorded evidence file and benchmarks/runs.json checked byte for byte against benchmarks/evidence.sha256 "
    "(the bytes of the original submission; new evidence only adds lines)",
    "each attempt's JUnit XML re-parsed after checking its recorded SHA-256 (saved parsed outcomes are only compared)",
    "the failing statement read from the approved test source, stored by SHA-256 in evidence/sources/",
    "claim fingerprints recomputed; approved scopes matched to recorded approval digests and to the plan",
    "recorded verdicts reproduced with the rules they were recorded under (rules v1)",
    "verdicts recomputed with rules v2 against the approved attempt (the recomputed_verdict column)",
    "verdicts recomputed with rules v3 (typed proof chain) against the approved attempt (the v3 column)",
]


def load_claim(path: Path) -> Claim:
    return Claim.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


def query_claims() -> dict[str, Path]:
    return {q["id"]: ROOT / q["claim"] for c in evaluate.cases() for q in c["queries"]}


def recheck_registry(store: SourceStore) -> tuple[list[dict], list[str]]:
    failures: list[str] = []
    rows = []
    claims = query_claims()
    for entry in json.loads((ROOT / "benchmarks" / "runs.json").read_text(encoding="utf-8"))["runs"]:
        run_dir = ROOT / "evidence" / entry["run_id"]
        try:
            meta = {r["attempt_number"]: r for r in evaluate.evidence_rows(entry)}
        except (ValueError, KeyError, OSError) as exc:  # evidence_rows reproduces each recorded verdict with rules v1
            failures.append(f"{entry['run_id']}: {exc}")
            meta = {}
        plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
        current = claims.get(entry["query_id"])
        recorded_verdicts = []
        for path in sorted(run_dir.glob("attempt-*/attempt.json"), key=lambda p: int(p.parent.name.split("-")[1])):
            number = int(path.parent.name.split("-")[1])
            record = json.loads(path.read_text(encoding="utf-8"))
            stored_runs = [SideRun.model_validate(r) for r in record["runs"]]
            recorded_verdicts.append(record["decision"]["verdict"])
            reproduced = rules_v1.decide(Claim.model_validate(plan["claim"]), stored_runs).verdict
            if reproduced != record["decision"]["verdict"]:
                failures.append(f"{entry['run_id']} attempt {number}: recorded {record['decision']['verdict']} is not "
                                f"reproduced by the rules it was recorded under ({reproduced})")
            r = recheck_attempt(run_dir, number, store, profiles=ROOT / "profiles", rules=rules_v2.RULES)
            r3 = recheck_attempt(run_dir, number, store, profiles=ROOT / "profiles")
            failures += [f"{entry['run_id']} attempt {number}: {p}" for p in r.integrity]
            m = meta.get(number, {})
            retro = None
            if current is not None and current.exists():
                claim = load_claim(current)
                if claim.fingerprint() != plan["claim_fingerprint"]:
                    x = recheck_attempt(run_dir, number, store, claim=claim, profiles=ROOT / "profiles",
                                        rules=rules_v2.RULES)
                    x3 = recheck_attempt(run_dir, number, store, claim=claim, profiles=ROOT / "profiles")
                    retro = {"claim": current.relative_to(ROOT).as_posix(), "claim_fingerprint": claim.fingerprint(),
                             "verdict": x.verdict, "reasons": x.decision.reasons, "verdict_v3": x3.verdict,
                             "reasons_v3": x3.decision.reasons}
            rows.append({
                "run_id": entry["run_id"], "attempt": number, "query_id": entry["query_id"],
                "selection": "reviewer (guided)" if m.get("ranking_strategy") == "reviewer" else m.get("ranking_strategy"),
                "mode": entry["mode"], "role": m.get("role"), "retry": number > 1, "control": m.get("control"),
                "acceptable_test": m.get("selection_hit"), "selected_test": record["attempt"]["selector"],
                "evidence_path": f"evidence/{entry['run_id']}/attempt-{number}",
                "approved_claim_fingerprint": plan["claim_fingerprint"],
                "recorded_verdict": record["decision"]["verdict"], "recorded_reproduced_by_rules_v1": reproduced == record["decision"]["verdict"],
                "red_to_green_verdict": m.get("red_to_green_verdict"),
                "recomputed_verdict": r.verdict, "changed": r.verdict != record["decision"]["verdict"],
                "reasons": r.decision.reasons, "missing_evidence": r.decision.missing_evidence,
                "next_action": r.decision.next_action, "provenance": r.provenance, "integrity": r.integrity,
                "test_source": f"evidence/sources/{r.source}" if r.source else None,
                "distinct_key": list(evaluate.distinct_key(m)) if m else None,
                "retrospective_under_current_claim": retro,
                "v3": {"verdict": r3.verdict, "reasons": r3.decision.reasons,
                       "missing_evidence": r3.decision.missing_evidence, "next_action": r3.decision.next_action,
                       "proves": r3.decision.proves, "proof": r3.decision.proof}})
        failures += report_agrees(run_dir, entry["run_id"], recorded_verdicts)
    return rows, failures


def report_agrees(run_dir: Path, run_id: str, recorded: list[str]) -> list[str]:
    """report.json feeds the evidence index and the dashboard's run verdicts, so its verdicts must be the ones the
    attempt records hold (the byte manifest catches any other change to it)."""
    path = run_dir / "report.json"
    if not path.exists():
        return []
    rep = json.loads(path.read_text(encoding="utf-8"))
    shown = [(a.get("decision") or {}).get("verdict") for a in rep.get("attempts", [])]
    problems = []
    if shown != recorded:
        problems.append(f"{run_id}: report.json shows attempt verdicts {shown}, the attempt records hold {recorded}")
    if recorded and rep.get("final_verdict") != recorded[-1]:
        problems.append(f"{run_id}: report.json final_verdict {rep.get('final_verdict')} is not the last recorded "
                        f"attempt verdict {recorded[-1]}")
    return problems


def acceptance(rows: list[dict], key: str) -> dict:
    """Test-level outcomes against the labels: acceptable tests should verify, controls should not."""
    return {"correct_acceptances": sum(r[key] == "VERIFIED" for r in rows if r["acceptable_test"]),
            "abstentions_on_acceptable_tests": sum(r[key] != "VERIFIED" for r in rows if r["acceptable_test"]),
            "false_acceptances_on_controls": sum(r[key] == "VERIFIED" for r in rows if r["control"]),
            "correct_rejections_on_controls": sum(r[key] != "VERIFIED" for r in rows if r["control"]),
            "acceptable_attempts": sum(bool(r["acceptable_test"]) for r in rows),
            "control_attempts": sum(bool(r["control"]) for r in rows)}


def distinct_fixes(rows: list[dict]) -> dict:
    """Distinct acceptable tests (one per claim query, test and revisions) with any VERIFIED attempt."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        if r["acceptable_test"]:
            groups.setdefault(tuple(r["distinct_key"]), []).append(r)
    cases = lambda key: sorted({m["query_id"].split("/")[0] for k, ms in groups.items() for m in ms  # noqa: E731
                                if any(x[key] == "VERIFIED" for x in ms)})
    return {"of": len(groups), "cases": sorted({k[0].split("/")[0] for k in groups}),
            "verified_recorded": cases("recorded_verdict"), "verified_recomputed": cases("recomputed_verdict")}


def controls(rows: list[dict]) -> dict:
    ctl = [r for r in rows if r["control"]]
    distinct: dict[tuple, list[dict]] = {}
    for r in ctl:
        distinct.setdefault(tuple(r["distinct_key"]), []).append(r)

    def any_verified(members, key):
        return any(m[key] == "VERIFIED" for m in members)
    return {
        "attempt_level": {"of": len(ctl),
                          "regression_replay_recorded": sum(r["recorded_verdict"] == "VERIFIED" for r in ctl),
                          "regression_replay_recomputed": sum(r["recomputed_verdict"] == "VERIFIED" for r in ctl),
                          "red_to_green": sum(r["red_to_green_verdict"] == "VERIFIED" for r in ctl)},
        "distinct_level": {"of": len(distinct),
                           "regression_replay_recorded": sum(any_verified(m, "recorded_verdict") for m in distinct.values()),
                           "regression_replay_recomputed": sum(any_verified(m, "recomputed_verdict") for m in distinct.values()),
                           "red_to_green": sum(any_verified(m, "red_to_green_verdict") for m in distinct.values())},
        "note": "false verifications on labelled controls; small sample, descriptive only"}


def _claim_view(claim: Claim) -> dict:
    return {"fingerprint": claim.fingerprint(), "observable": claim.expected_failure.observable,
            "conditions": [c.model_dump() for c in claim.expected_failure.all_conditions()],
            "observable_assertion": claim.observable_assertion}


def kestra_diagnostic(spec: dict, store: SourceStore) -> tuple[dict, list[str]]:
    failures = []
    claims = {k: load_claim(ROOT / v["path"]) for k, v in spec["claims"].items()}
    frozen = {k: load_claim(ROOT / v["frozen_path"]) for k, v in spec["claims"].items()}
    recordings = {}
    for k, rec in spec["recordings"].items():
        r = recheck_attempt(ROOT / "evidence" / rec["run_id"], rec["attempt"], store, profiles=ROOT / "profiles")
        recordings[k] = {**rec, "selected_test": json.loads((ROOT / "evidence" / rec["run_id"] / f"attempt-{rec['attempt']}" /
                                                              "attempt.json").read_text(encoding="utf-8"))["attempt"]["selector"],
                         "evidence_path": f"evidence/{rec['run_id']}/attempt-{rec['attempt']}",
                         "test_source": f"evidence/sources/{r.source}" if r.source else None,
                         "assertion": r.assertion, "runs": [{k2: x[k2] for k2 in ("side", "repeat", "status")} for x in r.runs],
                         "provenance": r.provenance}
    cells, frozen_cells, cells_v3 = [], [], []
    for ck, claim in claims.items():
        for rk, rec in spec["recordings"].items():
            key = f"{ck}/{rk}"
            r = recheck_attempt(ROOT / "evidence" / rec["run_id"], rec["attempt"], store, claim=claim, profiles=ROOT / "profiles",
                                rules=rules_v2.RULES)
            f = recheck_attempt(ROOT / "evidence" / rec["run_id"], rec["attempt"], store, claim=frozen[ck], profiles=ROOT / "profiles",
                                rules=rules_v2.RULES)
            r3 = recheck_attempt(ROOT / "evidence" / rec["run_id"], rec["attempt"], store, claim=claim, profiles=ROOT / "profiles")
            cells_v3.append({"claim": ck, "recording": rk, "verdict": r3.verdict, "required": spec["required_v3"][key],
                             "approved_claim": r3.approved_claim, "kind": r3.kind, "analysis_id": r3.analysis_id,
                             "reasons": r3.decision.reasons, "missing_evidence": r3.decision.missing_evidence})
            if r3.verdict != spec["required_v3"][key]:
                failures.append(f"#231 diagnostic (rules v3) {key}: {r3.verdict}, required {spec['required_v3'][key]}")
            cells.append({"claim": ck, "recording": rk, "verdict": r.verdict, "required": spec["required"][key],
                          "before_fix": spec["before_fix"][key], "reasons": r.decision.reasons,
                          "missing_evidence": r.decision.missing_evidence, "next_action": r.decision.next_action,
                          "approved_claim": r.approved_claim})
            frozen_cells.append({"claim": ck, "recording": rk, "verdict": f.verdict, "reasons": f.decision.reasons,
                                 "missing_evidence": f.decision.missing_evidence})
            if r.verdict != spec["required"][key]:
                failures.append(f"#231 diagnostic {key}: {r.verdict}, required {spec['required'][key]}")
    return {"title": spec["title"], "order": list(spec["claims"]),
            "kind": "retrospective re-analysis of two recorded attempts; not four new executions",
            "before_fix_source": spec["before_fix_source"],
            "claims": {k: {**{x: spec["claims"][k][x] for x in ("label", "example", "path")}, **_claim_view(c),
                           "frozen_path": spec["claims"][k]["frozen_path"], "frozen": _claim_view(frozen[k])}
                       for k, c in claims.items()},
            "recordings": recordings, "cells": cells, "frozen_claim_cells": frozen_cells, "cells_v3": cells_v3}, failures


def humanize_diagnostic(spec: dict, store: SourceStore) -> tuple[dict, list[str]]:
    """Rules v3 on the saved #479 date run under the approved date claim and an alternative infinity claim."""
    failures, cells = [], []
    for ck, path in spec["claims"].items():
        claim = load_claim(ROOT / path)
        for rk, rec in spec["recordings"].items():
            key = f"{ck}/{rk}"
            r = recheck_attempt(ROOT / "evidence" / rec["run_id"], rec["attempt"], store, claim=claim,
                                profiles=ROOT / "profiles")
            cells.append({"claim": ck, "claim_path": path, "recording": rk, "verdict": r.verdict,
                          "required": spec["required_v3"][key], "approved_claim": r.approved_claim, "kind": r.kind,
                          "analysis_id": r.analysis_id, "reasons": r.decision.reasons, "proves": r.decision.proves})
            if r.verdict != spec["required_v3"][key] or r.approved_claim != spec["approved"][key]:
                failures.append(f"humanize diagnostic {key}: {r.verdict} (approved {r.approved_claim}), required "
                                f"{spec['required_v3'][key]} (approved {spec['approved'][key]})")
    return {"title": spec["title"], "kind": "rules v3 on saved evidence; the infinity claim is a retrospective "
                                            "re-analysis, never an approved run", "cells": cells}, failures


def synthetic_diagnostic(spec: dict) -> tuple[dict, list[str]]:
    failures, cells, cells_v3 = [], [], []
    with tempfile.TemporaryDirectory(prefix="rr-synthetic-") as tmp:
        built = synthetic.build(Path(tmp))
        store = SourceStore(built["sources"])
        for ck, claim in synthetic.claims().items():
            for rk, run_dir in built["runs"].items():
                r = recheck_attempt(run_dir, 1, store, claim=claim, rules=rules_v2.RULES)
                key = f"{ck}/{rk}"
                cells.append({"claim": ck, "recording": rk, "verdict": r.verdict, "required": spec["required"][key],
                              "reasons": r.decision.reasons})
                if r.verdict != spec["required"][key] or r.integrity:
                    failures.append(f"synthetic {key}: {r.verdict}, required {spec['required'][key]} {r.integrity}")
        for ck, claim in synthetic.typed_claims().items():
            for rk, run_dir in built["runs"].items():
                r = recheck_attempt(run_dir, 1, store, claim=claim)
                key = f"{ck}/{rk}"
                cells_v3.append({"claim": ck, "recording": rk, "verdict": r.verdict, "required": spec["required_v3"][key],
                                 "reasons": r.decision.reasons})
                if r.verdict != spec["required_v3"][key] or r.integrity:
                    failures.append(f"synthetic (rules v3) {key}: {r.verdict}, required {spec['required_v3'][key]}")
    return {"title": spec["title"], "kind": "synthetic fixture (no real execution)", "cells": cells,
            "cells_v3": cells_v3, "claims_v3": "synthetic.typed_claims(): the same report text with typed conditions"}, failures


def compute() -> tuple[dict, list[str]]:
    store = SourceStore(ROOT / "evidence" / "sources")
    failures = evidence_manifest.check(ROOT)
    rows, registry_failures = recheck_registry(store)
    failures += registry_failures
    spec = json.loads((ROOT / "benchmarks" / "diagnostics.json").read_text(encoding="utf-8"))
    kestra, f1 = kestra_diagnostic(spec["kestra-231"], store)
    synth, f2 = synthetic_diagnostic(spec["synthetic"])
    humanize, f3 = humanize_diagnostic(spec["humanize-479"], store)
    failures += f1 + f2 + f3
    retro = [r for r in rows if r["retrospective_under_current_claim"]]
    data = {
        "schema": SCHEMA, "rules": {"current": rules_v2.RULES, "recorded_under": rules_v1.RULES, "changes": RULE_CHANGES,
                                    "latest": RULES, "changes_v3": RULE_CHANGES_V3,
                                    "note": "recomputed_verdict and the diagnostics' cells use rules v2 (current for "
                                            "this column); the v3 fields use the latest rules"},
        "rechecked": RECHECKED,
        "scope": "test-level replay verdicts (V1). PR-level issue outcomes (V2 investigations) are reported separately "
                 "in benchmarks/v2/results.json and are not re-decided here.",
        "attempts": rows,
        "counts": {"attempts": len(rows),
                   "recorded": dict(sorted(Counter(r["recorded_verdict"] for r in rows).items())),
                   "recomputed": dict(sorted(Counter(r["recomputed_verdict"] for r in rows).items())),
                   "recomputed_v3": dict(sorted(Counter(r["v3"]["verdict"] for r in rows).items())),
                   "retrospective_under_current_claims": {
                       "attempts": len(retro), "note": "claims revised after the recordings; not approved executions",
                       "verdicts": dict(sorted(Counter(r["retrospective_under_current_claim"]["verdict"] for r in retro).items()))}},
        "acceptance": {"recorded": acceptance(rows, "recorded_verdict"), "recomputed": acceptance(rows, "recomputed_verdict")},
        "controls": controls(rows),
        "distinct_fixes": distinct_fixes(rows),
        "changed": [{"run_id": r["run_id"], "attempt": r["attempt"], "old": r["recorded_verdict"], "new": r["recomputed_verdict"],
                     "reason": r["reasons"][0], "evidence_path": r["evidence_path"]} for r in rows if r["changed"]],
        "diagnostics": {"kestra-231": kestra, "synthetic": synth, "humanize-479": humanize},
    }
    return data, failures


def report(data: dict) -> str:
    lines = ["Recomputed from committed evidence: " + "; ".join(data["rechecked"]) + ".", ""]
    k = data["diagnostics"]["kestra-231"]
    labels = {key: v["label"] for key, v in k["claims"].items()}
    lines += [f"#231 diagnostic ({k['kind']})", f"{'claim':12} {'test exercised':16} {'before fix':12} {'now':12} required"]
    rank = {key: i for i, key in enumerate(k["order"])}
    for c in sorted(k["cells"], key=lambda x: (rank[x["claim"]], rank[x["recording"]])):
        lines.append(f"{labels[c['claim']]:12} {labels[c['recording']]:16} {c['before_fix']:12} {c['verdict']:12} {c['required']}")
    lines += ["", "Synthetic challenge, built offline with unrelated names and inputs (no real execution): " +
              ", ".join(f"{c['claim']}/{c['recording']}={c['verdict']}" for c in data["diagnostics"]["synthetic"]["cells"]), ""]
    ctl = data["controls"]
    for level in ("attempt_level", "distinct_level"):
        x = ctl[level]
        lines.append(f"Controls ({level.replace('_', ' ')}): Regression Replay {x['regression_replay_recorded']}/{x['of']} "
                     f"as recorded, {x['regression_replay_recomputed']}/{x['of']} recomputed; plain red-to-green "
                     f"{x['red_to_green']}/{x['of']} false verifications")
    c = data["counts"]
    lines += ["", f"Attempts {c['attempts']}: recorded {c['recorded']} -> recomputed {c['recomputed']}"]
    for ch in data["changed"]:
        lines.append(f"  changed {ch['run_id']} attempt {ch['attempt']}: {ch['old']} -> {ch['new']} ({ch['evidence_path']})")
    lines += ["", f"Rules v3: attempts {c['recomputed_v3']}"]
    lines += [f"  {r['run_id']} attempt {r['attempt']}: v1 {r['recorded_verdict']}, v2 {r['recomputed_verdict']}, "
              f"v3 {r['v3']['verdict']}" for r in data["attempts"]]
    lines += ["#231 diagnostic under rules v3: " + ", ".join(f"{x['claim']}/{x['recording']}={x['verdict']}"
                                                             for x in k["cells_v3"]),
              "Synthetic challenge under rules v3 (typed claims): " +
              ", ".join(f"{x['claim']}/{x['recording']}={x['verdict']}" for x in data["diagnostics"]["synthetic"]["cells_v3"]),
              "Humanize #479 saved run under rules v3: " +
              ", ".join(f"{x['claim']}/{x['recording']}={x['verdict']} ({'approved' if x['approved_claim'] else 'unapproved'})"
                        for x in data["diagnostics"]["humanize-479"]["cells"])]
    return "\n".join(lines)


README_MATRIX = ("<!-- recheck-matrix:start (generated by benchmarks/recheck.py --readme) -->",
                 "<!-- recheck-matrix:end -->")
README_RESULTS = ("<!-- recheck-results:start (generated by benchmarks/recheck.py --readme) -->",
                  "<!-- recheck-results:end -->")


def readme_matrix(data: dict) -> str:
    k = data["diagnostics"]["kestra-231"]
    label = {key: v["label"] for key, v in k["claims"].items()}
    cell = {(c["claim"], c["recording"]): c for c in k["cells"]}
    order = k["order"]
    lines = ["| Claim ↓ · test exercised → | " + " | ".join(f"{label[r]} test" for r in order) + " |",
             "|---|" + "---|" * len(order)]
    for c in order:
        parts = []
        for r in order:
            x = cell[(c, r)]
            note = f" (was {x['before_fix']} before the fix)" if x["before_fix"] != x["verdict"] else ""
            parts.append(f"**{x['verdict']}**{note}")
        lines.append(f"| {label[c]} `{k['claims'][c]['example']}` | " + " | ".join(parts) + " |")
    return "\n".join(lines)


def readme_results(data: dict) -> str:
    c, ctl, fx = data["counts"], data["controls"]["attempt_level"], data["distinct_fixes"]
    d = data["controls"]["distinct_level"]
    head = ("| Measure | As recorded (rules v1) | Re-checked (rules v2) | Plain red-to-green |\n"
            "|---|---:|---:|---:|")
    rows = [f"| False verifications on control attempts | **{ctl['regression_replay_recorded']} of {ctl['of']}** | "
            f"**{ctl['regression_replay_recomputed']} of {ctl['of']}** | {ctl['red_to_green']} of {ctl['of']} |",
            f"| Distinct control tests accepted | {d['regression_replay_recorded']} of {d['of']} | "
            f"{d['regression_replay_recomputed']} of {d['of']} | {d['red_to_green']} of {d['of']} |",
            f"| Distinct real fixes verified under the approved claim | {len(fx['verified_recorded'])} of {fx['of']} | "
            f"{len(fx['verified_recomputed'])} of {fx['of']} | n/a |",
            f"| Attempts VERIFIED / UNVERIFIED / NOT_DEMONSTRATED | {c['recorded'].get('VERIFIED', 0)} / "
            f"{c['recorded'].get('UNVERIFIED', 0)} / {c['recorded'].get('NOT_DEMONSTRATED', 0)} | "
            f"{c['recomputed'].get('VERIFIED', 0)} / {c['recomputed'].get('UNVERIFIED', 0)} / "
            f"{c['recomputed'].get('NOT_DEMONSTRATED', 0)} | n/a |"]
    changed = ["", "Verdicts that changed under rules v2 (originals unchanged in `evidence/`):", "",
               "| Run | Attempt | Recorded | Re-checked | Why |", "|---|---:|---|---|---|"]
    for ch in data["changed"]:
        why = ch["reason"].split("; ", 1)[-1].rstrip(".").removeprefix("but ")
        why = why[:150].rsplit(" ", 1)[0] + "..." if len(why) > 150 else why
        changed.append(f"| [`{ch['run_id']}`]({ch['evidence_path']}/attempt.json) | {ch['attempt']} | {ch['old']} | "
                       f"{ch['new']} | {why} |")
    return "\n".join([head, *rows, *changed])


def _replace(text: str, markers: tuple[str, str], body: str) -> str:
    start, end = markers
    if start not in text or end not in text:
        raise SystemExit(f"README is missing the markers {start} ... {end}")
    before, rest = text.split(start, 1)
    return before + start + "\n" + body + "\n" + end + rest.split(end, 1)[1]


def results_match(path: Path, text: str) -> bool:
    """The committed results equal a fresh computation byte for byte: a changed line ending is a change."""
    return path.exists() and path.read_bytes() == text.encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--write", action="store_true", help="regenerate benchmarks/results/recheck.json")
    parser.add_argument("--readme", action="store_true", help="regenerate the README blocks drawn from it")
    args = parser.parse_args()
    data, failures = compute()
    print(report(data))
    if args.readme:
        readme = ROOT / "README.md"
        text = _replace(_replace(readme.read_text(encoding="utf-8"), README_MATRIX, readme_matrix(data)), README_RESULTS, readme_results(data))
        readme.write_text(text, encoding="utf-8", newline="\n")
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if args.write:
        OUT.write_text(text, encoding="utf-8", newline="\n")
        print(f"\nwrote {OUT.relative_to(ROOT).as_posix()}")
    elif not results_match(OUT, text):
        failures.append(f"{OUT.relative_to(ROOT).as_posix()} is missing or differs from a fresh recomputation "
                        "(run: python benchmarks/recheck.py --write, and review the diff)")
    if failures:
        print("\nMISMATCH:\n  " + "\n  ".join(failures), file=sys.stderr)
        return 1
    print("\nOK: every check above was recomputed from committed evidence and matches.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
