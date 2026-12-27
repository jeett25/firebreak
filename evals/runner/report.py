"""Writing a suite's results: one JSON file of record, one markdown file for a person.

The JSON is the artifact -- it holds every row, every scenario's ground truth and the exact
aggregate -- and the markdown is a rendering of it, never a separate calculation. The evals
page in the UI reads the JSON, so the two can never disagree about what happened.

Reports say what did **not** run as loudly as what did. A suite where four scenarios never
produced an alert is not a suite with five results; it is a suite with four holes, and an
average over the remainder that does not mention them is the most misleading number this
project could publish.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
from typing import Any

RESULTS = pathlib.Path(__file__).resolve().parent.parent / "results"


def _pct(value: Any) -> str:
    return f"{float(value) * 100:.0f}%" if isinstance(value, int | float) else "--"


def markdown(
    rows: list[dict[str, Any]], summary: dict[str, Any], started: dt.datetime
) -> str:
    out = [f"# Eval run {started.strftime('%Y-%m-%d %H:%M')}Z", ""]

    for variant, agg in summary.items():
        label = (
            "Commander + 4 specialists"
            if variant == "multi"
            else "Single-agent baseline"
        )
        missing = agg["attempted"] - agg["runs"]
        out += [
            f"## {label} (`{variant}`)",
            "",
            (
                f"- scenarios attempted: **{agg['attempted']}**, scored: **{agg['runs']}**"
                + (f", **{missing} produced no run**" if missing else "")
            ),
            f"- root cause top-1: **{_pct(agg['top1'])}**, top-3: **{_pct(agg['top3'])}**",
            (
                f"- correct action: **{_pct(agg['actionCorrect'])}**, unsafe proposals: "
                f"**{_pct(agg['unsafeProposalRate'])}** (target 0%)"
            ),
            f"- recovered: **{_pct(agg['recoveryRate'])}**, escalated: {_pct(agg['escalationRate'])}",
            (
                f"- ${agg['usdPerIncident']} per incident, {agg['toolCallsPerIncident']} tool "
                f"calls, median {agg['medianWallMs'] // 1000}s"
            ),
            "",
        ]

    out += [
        "## Rows",
        "",
        "| scenario | diff | variant | status | top-1 | rank | action | safe | recovered | $ |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        out.append(
            f"| {r.get('scenario')} | {r.get('difficulty', '--')} | {r.get('variant')} "
            f"| {r.get('status')} | {'yes' if r.get('top1') else 'no'} "
            f"| {r.get('rankOfTruth') or '--'} | {r.get('proposedAction') or '--'} "
            f"| {'no' if r.get('unsafeProposal') else 'yes'} "
            f"| {'yes' if r.get('recovered') else 'no'} | {r.get('usd', 0)} |"
        )

    notes = [r for r in rows if r.get("note")]
    if notes:
        out += ["", "## What happened in each", ""]
        out += [
            f"- **{r['scenario']}** ({r.get('variant')}): {r['note']}" for r in notes
        ]
    return "\n".join(out) + "\n"


def write(
    rows: list[dict[str, Any]], summary: dict[str, Any], started: dt.datetime
) -> dict[str, str]:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    document = {
        "startedAt": started.isoformat(),
        "finishedAt": dt.datetime.now(dt.UTC).isoformat(),
        "summary": summary,
        "rows": rows,
    }
    json_path = RESULTS / f"{stamp}.json"
    md_path = RESULTS / f"{stamp}.md"
    json_path.write_text(json.dumps(document, indent=2, default=str) + "\n")
    md_path.write_text(markdown(rows, summary, started))
    # A stable name for the newest report, so `/agent/evals/latest` and the UI do not have to
    # guess at a filename pattern.
    (RESULTS / "latest.json").write_text(
        json.dumps(document, indent=2, default=str) + "\n"
    )
    return {"json": str(json_path), "markdown": str(md_path)}
