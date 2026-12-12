"""How the investigated reports relate to each other and to fixes, as typed data with provenance.

Per report (``report_signals``): fix claims, persistence statements that contradict them, maintainer disputes and
confirmations, duplicate statements, issue and PR links, closures, reopenings, "marked as duplicate" events and later
pull requests in the same repository that reference it. Every entry keeps who said it (reporter, maintainer, other
user), when, the URL and the exact quote. Duplicate statements are followed into chains (with a depth bound and cycle
detection) and grouped into families around a canonical report, so distinct regressions are counted separately from
duplicate mentions while each report keeps its own evidence. Nothing here decides an outcome; the recommendation
logic reads these fields.
"""
from __future__ import annotations

MAX_CHAIN = 5
ROLE_RANK = {"maintainer": 0, "reporter": 1, "other_user": 2}


def report_signals(number: int, stances: list[dict], events: list[dict], reporter: str, pr_number: int | None,
                   pr_merged_at: str | None, repository: str, explicit: dict | None = None) -> dict:
    """Everything one report's thread and timeline say about its status, each entry with provenance."""
    def who(st: dict) -> dict:
        return {"author": st["author"], "author_role": st.get("author_role"), "url": st["url"], "created_at": st.get("created_at")}
    out = {"issue": number, "reporter": reporter, "fix_claims": [], "contradictions": [], "disputes": [], "confirmations": [],
           "duplicate_claims": [], "references": [], "closures": [], "reopenings": [], "marked_as_duplicate": [],
           "later_prs": [], "linked_by_investigated_pr": sorted((explicit or {}).get(number, []) or [])}
    for st in stances:
        for c in st.get("fix_claims", []):
            out["fix_claims"].append({**who(st), "pr": c["pr"], "version": c["version"], "quote": c["quote"]})
        if st.get("contradicts_fix_claim"):
            earlier = any((c["created_at"] or "") <= (st.get("created_at") or "") for c in out["fix_claims"])
            out["contradictions"].append({**who(st), "quote": st.get("contradiction_quote"), "after_fix_claim": earlier})
        if st.get("maintainer") and st.get("disputes_expected"):
            out["disputes"].append({**who(st), "quote": st.get("dispute_quote")})
        if st.get("confirms_bug"):
            out["confirmations"].append({**who(st), "quote": st.get("confirmation_quote")})
        for d in st.get("duplicate_claims", []):
            out["duplicate_claims"].append({**who(st), "number": d["number"], "quote": d["quote"]})
    for ev in events:
        kind, at, actor = ev.get("event"), ev.get("created_at", ""), ev.get("actor", "")
        if kind == "closed":
            out["closures"].append({"created_at": at, "actor": actor, "by_reporter": bool(reporter and actor == reporter),
                                    "commit_id": ev.get("commit_id")})
        elif kind == "reopened":
            out["reopenings"].append({"created_at": at, "actor": actor})
        elif kind == "marked_as_duplicate":
            out["marked_as_duplicate"].append({"created_at": at, "actor": actor,
                                               "note": "GitHub's REST timeline does not say which issue is the duplicate"})
        elif kind in ("cross-referenced", "connected", "referenced"):
            same = ev.get("source_repo") in (None, repository)
            ref = {"event": kind, "created_at": at, "actor": actor, "number": ev.get("source_number"),
                   "is_pr": bool(ev.get("source_is_pr")), "repository": ev.get("source_repo"), "commit_id": ev.get("commit_id")}
            out["references"].append(ref)
            if kind == "cross-referenced" and ref["is_pr"] and same and ref["number"] not in (None, pr_number) and \
                    pr_merged_at and at > pr_merged_at:
                out["later_prs"].append(ref)
    return out


def _best_claim(claims: list[dict]) -> dict:
    return sorted(claims, key=lambda c: (ROLE_RANK.get(c.get("author_role"), 3), c.get("created_at") or ""))[0]


def duplicate_chains(signals: dict[int, dict], max_depth: int = MAX_CHAIN) -> list[dict]:
    """Follow each report's strongest duplicate statement (a maintainer's, then the reporter's own, then another
    user's; the earliest on a tie) to its canonical report. Stops at a cycle or after ``max_depth`` hops."""
    target: dict[int, dict] = {}
    for n, sig in signals.items():
        claims = [c for c in sig["duplicate_claims"] if c["number"] != n]
        if claims:
            target[n] = _best_claim(claims)
    out = []
    for n in sorted(target):
        path, evidence, cycle, current = [n], [], False, n
        while current in target and len(path) <= max_depth:
            claim = target[current]
            evidence.append({"from": current, "to": claim["number"], **{k: claim.get(k) for k in
                             ("author", "author_role", "url", "created_at", "quote")}})
            if claim["number"] in path:
                cycle = True
                break
            path.append(claim["number"])
            current = claim["number"]
        truncated = not cycle and current in target and len(path) > max_depth
        out.append({"report": n, "canonical": None if cycle else path[-1], "path": path, "cycle": cycle,
                    "truncated": truncated, "canonical_investigated": path[-1] in signals, "evidence": evidence,
                    "strength": evidence[0]["author_role"] if evidence else None})
    return out


def families(signals: dict[int, dict], chains: list[dict], fixed_by_pr: dict[int, list[str]] | None = None) -> dict:
    """Reports grouped by canonical report. ``distinct`` counts canonical reports (each a distinct regression as far
    as the threads say); ``duplicate_mentions`` counts reports that point to another one. Reports in a cycle stay
    on their own and are listed for review."""
    fixed_by_pr = fixed_by_pr or {}
    canonical_of = {c["report"]: c["canonical"] for c in chains if c["canonical"] is not None}
    groups: dict[int, list[int]] = {}
    for n in signals:
        groups.setdefault(canonical_of.get(n, n), []).append(n)
    for c in chains:
        if c["canonical"] is not None:
            groups.setdefault(c["canonical"], [])
    rows = []
    for canon, members in sorted(groups.items()):
        dups = sorted(m for m in members if m != canon)
        rows.append({"canonical": canon, "members": sorted(set(members) | {canon}), "duplicates": dups,
                     "canonical_investigated": canon in signals,
                     "linked_by_investigated_pr": {str(m): fixed_by_pr[m] for m in sorted(set(members) | {canon}) if m in fixed_by_pr}})
    return {"families": rows, "distinct": len(rows), "duplicate_mentions": sum(len(r["duplicates"]) for r in rows),
            "in_cycles": sorted(c["report"] for c in chains if c["cycle"])}
