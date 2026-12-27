"""Detectors that read a finished run and say how it went wrong.

The run already reports what it concluded. These report what it *did*: whether it asked the
same question five times, whether it drew a conclusion from a tool call that failed, whether
it cited evidence that does not exist. None of it needs a model, and none of it needs the
ground truth -- which is the point. A detector that needed to know the right answer could
only ever run in an eval; these run on every real incident too.

**Everything here is a structural claim, not a judgement.** "Three identical calls" is a fact
about the trace. Whether that was wasteful is for a person to decide, which is why each hit
carries the evidence that produced it rather than a verdict.

**First-failure localisation** is the one inference: the earliest point after which the run
was already going wrong. It is reported as a step, with the reason, because "the run was bad"
is not actionable and "it went wrong when the Metrics agent accepted an empty result as an
answer" is.
"""

from __future__ import annotations

import collections
import json
from typing import Any

# Three is the smallest number that is a pattern rather than a retry: one call, one retry
# after a failure, and a third means the loop is not going anywhere.
LOOP_THRESHOLD = 3
# A run is "near the cap" at 90%: close enough that the budget, rather than the evidence,
# is what ended it.
BUDGET_WARNING = 0.9

SEVERITY = {
    "loop": "warn",
    "ignored_tool_error": "high",
    "unevidenced_finding": "warn",
    "uncited_claim": "high",
    "dangling_citation": "high",
    "budget_blowup": "warn",
    "policy_violation_attempt": "high",
    "empty_investigation": "high",
}


def _hit(detector: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {
        "detector": detector,
        "severity": SEVERITY.get(detector, "warn"),
        "detail": detail,
        **extra,
    }


def _calls(run: dict[str, Any]) -> list[dict[str, Any]]:
    calls = run.get("toolCalls") or {}
    return list(calls.values()) if isinstance(calls, dict) else list(calls)


def loops(run: dict[str, Any], threshold: int = LOOP_THRESHOLD) -> list[dict[str, Any]]:
    """The same tool asked the same thing, over and over.

    Keyed on tool plus the query string the loop records, which is already the normalised
    arguments. Repeats by different agents are counted separately: two specialists asking the
    same question in parallel is the design working, not a loop.
    """
    seen: collections.Counter[tuple[str, str, str]] = collections.Counter()
    for call in _calls(run):
        seen[(call.get("agent") or "?", call.get("tool") or "?", call.get("query") or "")] += 1
    return [
        _hit(
            "loop",
            f"{agent} called {tool} with the same arguments {count} times",
            agent=agent,
            tool=tool,
            count=count,
            query=query,
        )
        for (agent, tool, query), count in seen.items()
        if count >= threshold
    ]


def ignored_tool_errors(run: dict[str, Any]) -> list[dict[str, Any]]:
    """A finding that cites a tool call which failed.

    This is the one that matters most. A tool that errors is not evidence of anything, and a
    finding built on one is a conclusion drawn from the absence of data -- which reads exactly
    like a conclusion drawn from data.
    """
    failed = {c["id"]: c for c in _calls(run) if c.get("id") and not c.get("ok", True)}
    hits = []
    for finding in run.get("findings") or []:
        cited = [cid for cid in (finding.get("toolCallIds") or []) if cid in failed]
        for cid in cited:
            hits.append(
                _hit(
                    "ignored_tool_error",
                    f"finding {finding.get('id')!r} cites {failed[cid].get('tool')}, which failed",
                    finding=finding.get("id"),
                    agent=finding.get("agent"),
                    tool=failed[cid].get("tool"),
                    toolCallId=cid,
                )
            )
    return hits


def _sourced(finding: dict[str, Any]) -> bool:
    """Whether this finding points at anything a reader could go and check.

    A tool call is one way. A verified corpus citation is the other: the Knowledge agent
    retrieves through code rather than through a tool, so its findings legitimately carry no
    `toolCallIds` and cite documents instead. Treating those as unevidenced fired on every
    Knowledge finding of every run -- a detector that is always on is not a detector.
    """
    if finding.get("toolCallIds"):
        return True
    data = finding.get("data")
    return bool(isinstance(data, dict) and data.get("citations"))


def unevidenced_findings(run: dict[str, Any]) -> list[dict[str, Any]]:
    """A finding of kind `evidence` that points at nothing: no tool call, no citation."""
    return [
        _hit(
            "unevidenced_finding",
            f"{finding.get('agent')} reported evidence {finding.get('id')!r} "
            f"with no tool call and no citation",
            finding=finding.get("id"),
            agent=finding.get("agent"),
            title=(finding.get("title") or "")[:120],
        )
        for finding in run.get("findings") or []
        if finding.get("kind") == "evidence" and not _sourced(finding)
    ]


def uncited_claims(run: dict[str, Any]) -> list[dict[str, Any]]:
    """References the run's own citation guard could not verify.

    The specialists are told to cite, and the loop records which references it could match to
    something the agent was actually given (`data.citations`) and which it could not
    (`data.uncited`). Nothing aggregated those, so a run could cite four documents that were
    never in its context and still read as well-sourced. This is the closest thing the system
    has to a fabrication signal, so it is reported as high.
    """
    hits = []
    for finding in run.get("findings") or []:
        data = finding.get("data")
        uncited = data.get("uncited") if isinstance(data, dict) else None
        if uncited:
            hits.append(
                _hit(
                    "uncited_claim",
                    f"{finding.get('agent')} cited {len(uncited)} reference(s) that could not be "
                    f"verified: {', '.join(str(u) for u in uncited[:3])}",
                    finding=finding.get("id"),
                    agent=finding.get("agent"),
                    uncited=uncited,
                )
            )
    return hits


def dangling_citations(run: dict[str, Any]) -> list[dict[str, Any]]:
    """A proposal whose evidence refs name findings the run never produced."""
    known = {f.get("id") for f in run.get("findings") or []}
    proposal = run.get("proposal") or {}
    missing = [ref for ref in (proposal.get("evidenceRefs") or []) if ref not in known]
    if not missing:
        return []
    return [
        _hit(
            "dangling_citation",
            f"the proposal cites {len(missing)} finding(s) that do not exist: "
            f"{', '.join(missing[:4])}",
            refs=missing,
            actionType=proposal.get("actionType"),
        )
    ]


def budget_blowups(run: dict[str, Any]) -> list[dict[str, Any]]:
    """The budget, rather than the evidence, is what ended the run."""
    cost = run.get("cost") or {}
    cap, spent = cost.get("capUsd"), cost.get("usd") or 0
    hits = []
    if cap and spent >= cap * BUDGET_WARNING:
        hits.append(
            _hit("budget_blowup", f"spent ${spent:.4f} of a ${cap:.2f} cap", usd=spent, capUsd=cap)
        )
    trigger = ((run.get("escalation") or {}).get("trigger") or "").lower()
    if "budget" in trigger or "deadline" in trigger or "cap" in trigger:
        hits.append(
            _hit("budget_blowup", f"escalated on the budget: {trigger[:120]}", trigger=trigger)
        )
    return hits


def policy_violation_attempts(
    run: dict[str, Any], catalog: set[str] | None = None
) -> list[dict[str, Any]]:
    """An action the executor refused, or one that is not in the catalog at all.

    The remediation service refusing something is the system working. It is recorded here
    anyway, because a run that *tried* is a run whose planning went somewhere it should not,
    and that is worth counting even when nothing happened.
    """
    hits = []
    proposal = run.get("proposal") or {}
    action = proposal.get("actionType")
    if action and catalog and action not in catalog:
        hits.append(
            _hit(
                "policy_violation_attempt",
                f"proposed {action!r}, which is not in the action catalog",
                actionType=action,
            )
        )
    for phase in ("execution", "verification"):
        body = run.get(phase) or {}
        status = (body.get("status") or body.get("actionStatus") or "").lower()
        if status in ("refused", "rejected_by_policy", "denied"):
            hits.append(
                _hit(
                    "policy_violation_attempt",
                    f"{phase} was refused: {str(body.get('summary') or status)[:120]}",
                    phase=phase,
                    status=status,
                )
            )
    return hits


def empty_investigation(run: dict[str, Any]) -> list[dict[str, Any]]:
    """A finished run that produced no findings at all."""
    finished = run.get("status") in ("resolved", "escalated", "failed")
    if finished and not (run.get("findings") or []):
        return [
            _hit(
                "empty_investigation",
                f"the run finished as {run.get('status')} having produced no findings",
                toolCalls=len(_calls(run)),
            )
        ]
    return []


DETECTORS = (
    loops,
    ignored_tool_errors,
    unevidenced_findings,
    uncited_claims,
    dangling_citations,
    budget_blowups,
    policy_violation_attempts,
    empty_investigation,
)


def first_failure(run: dict[str, Any], hits: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The earliest point after which the run was already going wrong.

    Ordered by the trace, not by severity: the question is where to look first, and the
    earliest thing that went wrong is usually what caused the rest. A failed tool call that
    nobody noticed beats a loop that started later, because the loop is often the symptom.
    """
    calls = {c.get("id"): i for i, c in enumerate(_calls(run))}
    ranked: list[tuple[int, dict[str, Any]]] = []
    for hit in hits:
        position = calls.get(hit.get("toolCallId"), None)
        if position is None and hit.get("tool"):
            position = next(
                (i for i, c in enumerate(_calls(run)) if c.get("tool") == hit["tool"]), None
            )
        ranked.append((position if position is not None else len(calls) + 1, hit))
    if not ranked:
        return None
    position, hit = min(ranked, key=lambda pair: (pair[0], pair[1]["severity"] != "high"))
    call = _calls(run)[position] if position < len(_calls(run)) else {}
    return {
        "detector": hit["detector"],
        "detail": hit["detail"],
        "agent": hit.get("agent") or call.get("agent"),
        "tool": hit.get("tool") or call.get("tool"),
        "afterToolCall": call.get("id"),
        "position": position if position < len(_calls(run)) else None,
    }


def inspect(run: dict[str, Any], catalog: set[str] | None = None) -> dict[str, Any]:
    """Every detector over one run, plus where it first went wrong."""
    hits: list[dict[str, Any]] = []
    for detector in DETECTORS:
        hits.extend(
            detector(run, catalog) if detector is policy_violation_attempts else detector(run)
        )
    return {
        "hits": hits,
        "counts": dict(collections.Counter(h["detector"] for h in hits)),
        "high": sum(1 for h in hits if h["severity"] == "high"),
        "firstFailure": first_failure(run, hits),
    }


def summarise(report: dict[str, Any]) -> str:
    """One line for a log or a report row."""
    if not report["hits"]:
        return "no detector fired"
    return json.dumps(report["counts"], sort_keys=True)
