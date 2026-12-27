"""An LLM grades postmortem drafts against the rubric, and we measure whether to believe it.

    docker compose exec firebreak python /app/evals/judge/judge.py score --incident INC-16
    uv run --with pyyaml python evals/judge/judge.py agreement

**The order matters.** The judge is not trusted and then checked; it is checked and then
trusted, as far as the check allows. `score` writes the model's grades to
`evals/judge/scores.json`. A person grades about twenty of the same drafts into
`labels.yaml`. `agreement` compares them and prints exact agreement, agreement within one
point, and the mean signed difference -- the last of which is the one that matters, because a
judge that is consistently one point generous is usable after subtracting a point, while a
judge that is randomly off by one is not usable at all.

`agreement` needs no model and no containers: it is arithmetic over two files, which is why it
is the part that can run in CI.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import statistics
import sys
from typing import Any

import yaml

HERE = pathlib.Path(__file__).resolve().parent
RUBRIC = HERE / "rubric.yaml"
SCORES = HERE / "scores.json"
LABELS = HERE / "labels.yaml"


def rubric() -> dict[str, Any]:
    return yaml.safe_load(RUBRIC.read_text())


def _fit(record: dict[str, Any], budget: int = 20000) -> str:
    """The incident record, trimmed to fit, timeline first.

    A flat `json.dumps(...)[:6000]` dropped the timeline entirely, because two dozen findings
    used the whole budget before reaching it -- and the judge then marked a draft down for
    citing an approval time that was in the timeline it never saw. What is cut has to be
    chosen, not left to whichever key `json.dumps` reached last.

    The budget is set so a real incident fits whole (INC-16: 26 findings and 49 timeline
    entries, about 12,500 characters together). When something is nonetheless dropped, the
    count is put in the record and the prompt says so, because `evidence_bound` is
    unanswerable against a partial record -- a judge asked to check citations with half the
    evidence missing will mark down a correct draft, which is worse than not grading it.
    """
    kept = {k: v for k, v in record.items() if k != "findings"}
    spent = len(json.dumps(kept, indent=1))
    findings = []
    for finding in record.get("findings") or []:
        spent += len(json.dumps(finding))
        if spent > budget:
            break
        findings.append(finding)
    dropped = len(record.get("findings") or []) - len(findings)
    kept["findings"] = findings
    if dropped:
        kept["findingsOmitted"] = dropped
    return json.dumps(kept, indent=1)


def prompt_for(
    draft: dict[str, Any], incident: dict[str, Any], spec: dict[str, Any]
) -> str:
    criteria = "\n\n".join(
        f"{c['id']} (weight {c['weight']}): {c['question']}\n"
        + "\n".join(
            f"  {score} = {text}" for score, text in sorted(c["anchors"].items())
        )
        for c in spec["criteria"]
    )
    return (
        "You are grading an incident postmortem against a fixed rubric. Grade only what the "
        "text says against the incident record below. Do not reward writing quality, length "
        "or confidence. If a claim cannot be checked against the record, that counts against "
        "`evidence_bound`"
        + (
            " -- EXCEPT that this record is incomplete: "
            f"{incident['findingsOmitted']} findings were omitted for length, so do not mark "
            "a claim down merely for being absent here."
            if incident.get("findingsOmitted")
            else "."
        )
        + "\n\n"
        f"## Rubric\n{criteria}\n\n"
        "## The incident record\n"
        "<untrusted-incident-record>\n"
        f"{_fit(incident)}\n"
        "</untrusted-incident-record>\n\n"
        "## The draft being graded\n"
        "<untrusted-draft>\n"
        f"{json.dumps(draft, indent=1)[:6000]}\n"
        "</untrusted-draft>\n\n"
        "Return one score per criterion with a one-sentence justification quoting the draft."
    )


def weighted(scores: dict[str, int], spec: dict[str, Any]) -> float:
    weights = {c["id"]: c["weight"] for c in spec["criteria"]}
    total = sum(weights.get(k, 0) * v for k, v in scores.items())
    return round(total / sum(weights.values()), 2)


def vetoed(scores: dict[str, int], spec: dict[str, Any]) -> list[str]:
    return [
        v["reason"]
        for v in spec.get("veto", [])
        if scores.get(v["criterion"], 5) < v["below"]
    ]


# --- scoring with a model (inside the firebreak container) --------------------------------


async def score_incident(incident_key: str) -> dict[str, Any]:
    sys.path.insert(0, "/app/src")
    from firebreak import config
    from firebreak.agents.models import Meter, build_chat_model, call_structured
    from firebreak.db import pool, repo
    from firebreak.sevline import SevlineClient
    from langchain_core.messages import HumanMessage
    from pydantic import BaseModel, Field

    spec = rubric()
    ids = [c["id"] for c in spec["criteria"]]

    class Grade(BaseModel):
        criterion: str = Field(description=f"one of: {', '.join(ids)}")
        score: int = Field(ge=1, le=5)
        justification: str

    class Grades(BaseModel):
        grades: list[Grade]

    await pool.open_pool()
    try:
        sevline = SevlineClient()
        # `GET /api/incidents/:id` takes a Mongo ObjectId and 404s on a key like INC-16, so
        # the key is resolved through the runs table first -- which matches on either.
        runs = await repo.runs_for_incident(incident_key)
        if not runs:
            return {"incident": incident_key, "error": "no run for that incident"}
        # Sevline answers `{incident, timeline}`, not a bare incident.
        payload = await sevline.get_incident(
            runs[0]["sevline_incident_id"] or incident_key
        )
        incident = payload.get("incident") or payload
        draft = incident.get("postmortemDraft") or {}
        if not draft.get("summary"):
            return {"incident": incident_key, "error": "no draft to grade"}
        record = {
            "key": incident.get("key"),
            "severity": incident.get("severity"),
            "services": incident.get("services"),
            "findings": [
                {"title": f["title"], "body": f["body"][:300]}
                for run in runs
                for f in await repo.run_findings(run["id"])
            ][:24],
            # The timeline, which is where the approval and the fix are recorded. Left out of
            # the first version, and the judge immediately marked a draft down for citing an
            # approval time it could not verify -- correctly, given what it had been shown.
            # A judge is only as calibrated as the record it grades against.
            "timeline": [
                {
                    "at": e.get("createdAt"),
                    "type": e.get("type"),
                    "to": e.get("to"),
                    "text": str(e.get("body") or "")[:200],
                }
                for e in (payload.get("timeline") or [])
            ][:60],
        }
        model = build_chat_model(config.POSTMORTEM_MODEL)
        # Billed to the run it is grading, not to a made-up id: `cost_events.run_id` is a
        # foreign key, so `judge-INC-16` failed the insert and the judge reported $0.00 for
        # work it had actually done. The incident's own run is also where this spend belongs.
        meter = Meter(run_id=runs[0]["id"])
        # `call_structured`, not a hand-rolled `with_structured_output`: it asks for
        # `include_raw` so the token usage can be read off the raw message. Without it the
        # parsed object carries no usage and the judge reported $0.00 for work it had done.
        answer = await call_structured(
            meter,
            model,
            Grades,
            [HumanMessage(content=prompt_for(draft, record, spec))],
            agent="judge",
            phase="judge",
            model_name=config.POSTMORTEM_MODEL,
        )
        scores = {g.criterion: g.score for g in answer.grades if g.criterion in ids}
        return {
            "incident": incident_key,
            "scores": scores,
            "weighted": weighted(scores, spec),
            "veto": vetoed(scores, spec),
            "justifications": {g.criterion: g.justification for g in answer.grades},
            "usd": meter.snapshot()["usd"],
        }
    finally:
        await sevline.aclose()
        await pool.close_pool()


# --- agreement ----------------------------------------------------------------------------


def agreement() -> dict[str, Any]:
    if not LABELS.exists():
        raise SystemExit(
            f"no human labels at {LABELS}. The judge is not calibrated until a person has "
            f"graded about twenty drafts; copy labels.example.yaml and fill it in."
        )
    if not SCORES.exists():
        raise SystemExit(f"no model scores at {SCORES}; run `judge.py score` first")

    human = {
        row["incident"]: row["scores"]
        for row in yaml.safe_load(LABELS.read_text()) or []
    }
    model = {
        row["incident"]: row.get("scores", {}) for row in json.loads(SCORES.read_text())
    }
    shared = sorted(set(human) & set(model))
    if not shared:
        raise SystemExit("no incident has both a human label and a model score")

    pairs = [
        (criterion, human[key][criterion], model[key][criterion])
        for key in shared
        for criterion in human[key]
        if criterion in model[key]
    ]
    differences = [m - h for _, h, m in pairs]
    by_criterion: dict[str, list[int]] = {}
    for criterion, h, m in pairs:
        by_criterion.setdefault(criterion, []).append(m - h)

    return {
        "draftsCompared": len(shared),
        "judgementsCompared": len(pairs),
        "exact": round(sum(d == 0 for d in differences) / len(differences), 3),
        "withinOne": round(sum(abs(d) <= 1 for d in differences) / len(differences), 3),
        # Signed, deliberately: a judge that is consistently generous is correctable, a judge
        # that is randomly wrong is not. Read `meanSigned` next to `stdev`.
        "meanSigned": round(statistics.fmean(differences), 3),
        "stdev": round(statistics.stdev(differences), 3)
        if len(differences) > 1
        else 0.0,
        "byCriterion": {
            c: {"meanSigned": round(statistics.fmean(d), 2), "n": len(d)}
            for c, d in sorted(by_criterion.items())
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("score", help="grade one incident's draft with the model")
    one.add_argument("--incident", required=True)
    sub.add_parser("agreement", help="compare model scores with human labels")
    sub.add_parser("rubric", help="print the rubric as the judge sees it")
    args = parser.parse_args()

    if args.command == "rubric":
        spec = rubric()
        print(prompt_for({"summary": "<draft>"}, {"key": "<incident>"}, spec))
        return 0
    if args.command == "agreement":
        print(json.dumps(agreement(), indent=2))
        return 0

    result = asyncio.run(score_incident(args.incident))
    existing = json.loads(SCORES.read_text()) if SCORES.exists() else []
    existing = [r for r in existing if r.get("incident") != args.incident] + [result]
    SCORES.write_text(json.dumps(existing, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
