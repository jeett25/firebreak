"""What Firebreak owes Sevline, and the dedupe key for each.

One function per kind of write, so the dedupe keys are decided in one place. The key is what
makes an enqueue idempotent: a node that runs twice after a resume enqueues the same key and
the second insert is dropped by the unique constraint, which means the graph never has to
reason about whether it has already told Sevline something.
"""

from __future__ import annotations

from typing import Any

from firebreak.db import repo


async def queue_finding(run_id: str, finding: dict[str, Any]) -> bool:
    """A specialist's finding, for the incident timeline."""
    return await repo.enqueue(
        run_id,
        "finding",
        f"finding:{finding['id']}",
        {
            "findingId": finding["id"],
            "kind": finding.get("kind", "evidence"),
            "title": finding["title"][:200],
            "body": finding.get("body", "")[:8000],
            "data": finding.get("data", {}),
            "confidence": finding.get("confidence"),
            "agent": finding.get("agent", "firebreak"),
        },
    )


async def queue_hypothesis(run_id: str, hypothesis: dict[str, Any], headline: str) -> bool:
    """The Commander's conclusion, written as a `hypothesis` finding.

    A responder reading Sevline without the AI panel open should still find the answer, and
    the answer is a finding of kind `hypothesis` that cites the evidence ids.
    """
    body = (
        f"{hypothesis.get('reasoning', '')}\n\n"
        f"Evidence: {', '.join(hypothesis.get('evidenceIds', [])) or 'none cited'}"
    )
    return await repo.enqueue(
        run_id,
        "finding",
        f"hypothesis:{hypothesis.get('id', 'h1')}",
        {
            "findingId": f"h-{hypothesis.get('id', 'h1')}",
            "kind": "hypothesis",
            "title": (headline or hypothesis.get("cause", "Leading hypothesis"))[:200],
            "body": body[:8000],
            "data": {
                "cause": hypothesis.get("cause", ""),
                "service": hypothesis.get("service", ""),
                "category": hypothesis.get("category", ""),
                "evidenceIds": hypothesis.get("evidenceIds", []),
            },
            "confidence": hypothesis.get("confidence"),
            "agent": "commander",
        },
    )


async def queue_escalation(run_id: str, escalation: dict[str, Any]) -> bool:
    """Why Firebreak stopped. A note, not a finding: it is about the run, not the incident."""
    checks = "\n".join(f"- {item}" for item in escalation.get("whatToCheck", []))
    body = (
        f"Firebreak escalated this incident to a human.\n\n"
        f"Reason: {escalation.get('reason', '')}\n"
        f"Trigger: {escalation.get('trigger', '')}\n\n"
        f"What is known: {escalation.get('whatIsKnown', '')}\n"
        + (f"\nWhat to check:\n{checks}" if checks else "")
    )
    return await repo.enqueue(run_id, "note", "escalation", {"body": body[:2000]})


async def queue_note(run_id: str, key: str, body: str) -> bool:
    return await repo.enqueue(run_id, "note", key, {"body": body[:2000]})
