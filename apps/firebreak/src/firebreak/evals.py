"""Reading the eval runner's report, for `/agent/evals/latest` and the evals page.

The runner writes `evals/results/<stamp>.json` and copies the newest to `latest.json`. This
module only reads: nothing in the service computes a score, because a number the UI derived
and a number the committed report derived would eventually differ, and the one on screen is
the one people would quote.
"""

from __future__ import annotations

import json
import logging
import pathlib
from typing import Any

from firebreak import config

logger = logging.getLogger(__name__)

RESULTS = pathlib.Path(config.EVAL_RESULTS_DIR)


def latest() -> dict[str, Any] | None:
    """The newest report, or None if the suite has never run here."""
    path = RESULTS / "latest.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        # A half-written or hand-edited report is a missing report, not a 500: this endpoint
        # is read by a page that has a perfectly good empty state.
        logger.warning("could not read %s", path, exc_info=True)
        return None


def count() -> int:
    """How many reports this deployment holds, for `/health`."""
    if not RESULTS.exists():
        return 0
    return len([p for p in RESULTS.glob("*.json") if p.name != "latest.json"])
