"""Merge several result files into one comparison of record.

    uv run --with pydantic --with pyyaml python evals/runner/merge.py \
        evals/results/20261229T111230Z.json evals/results/20261229T120439Z.json \
        --out evals/results/comparison-20261229

A suite does not always run in one go: a scenario can be re-run after a harness fault is
fixed, as `product-catalog-lock-contention` was on 2026-12-29 once the runner stopped leaving
its own revert in the change feed. The later row for a (scenario, variant) pair wins, because
the later row is the one taken against the fixed harness. Nothing is recomputed from the
runs themselves: these are the rows as they were scored, re-aggregated.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import report as reporting
from score import aggregate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=pathlib.Path)
    parser.add_argument("--out", type=pathlib.Path, required=True, help="path without suffix")
    args = parser.parse_args()

    latest: dict[tuple[str, str], dict] = {}
    started = None
    for path in args.files:
        payload = json.loads(path.read_text())
        at = payload.get("startedAt")
        started = min(started, at) if started and at else (started or at)
        for row in payload.get("rows", []):
            latest[(row.get("scenario", ""), row.get("variant", ""))] = row

    rows = [latest[key] for key in sorted(latest)]
    variants = sorted({row.get("variant", "") for row in rows})
    summary = {v: aggregate([r for r in rows if r.get("variant") == v]) for v in variants}
    when = dt.datetime.fromisoformat(started) if started else dt.datetime.now(dt.UTC)

    markdown = reporting.markdown(rows, summary, when)
    args.out.with_suffix(".md").write_text(markdown)
    payload = (
        json.dumps(
            {
                "startedAt": started,
                "merged_from": [str(f) for f in args.files],
                "summary": summary,
                "rows": rows,
            },
            indent=2,
            default=str,
        )
        + "\n"
    )
    args.out.with_suffix(".json").write_text(payload)
    # The merged file is the comparison *of record*, so it becomes `latest.json` as well.
    # Without this, `latest.json` is whatever invocation ran last -- and on 2026-12-29 that was a
    # two-scenario diagnostic re-run whose only scorable scenario was the one both arms got
    # wrong. The eval gate read 0% top-1 from it and failed the build on a number that was never
    # the result of anything.
    (args.out.parent / "latest.json").write_text(payload)
    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
