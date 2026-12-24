"""`python -m remediation`: the container's entrypoint."""

from __future__ import annotations

import sys

import uvicorn

from . import config
from .policy import PolicyInvalid


def main() -> int:
    try:
        from .app import create_app

        app = create_app()
    except PolicyInvalid as exc:
        # The one fatal condition. See app.py's docstring for why this does not degrade.
        print(f"remediation: refusing to start: {exc}", file=sys.stderr)
        return 1
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_config=None, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
