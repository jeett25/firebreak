"""`python -m mcp_changes` starts the server over streamable HTTP."""

import logging

from .config import HOST, PORT
from .server import create_server, transport_security


def main() -> None:
    # The watcher logs each row it writes; without this its INFO lines never reach docker logs.
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    create_server().run(
        transport="streamable-http",
        host=HOST,
        port=PORT,
        transport_security=transport_security(HOST, PORT),
    )


if __name__ == "__main__":
    main()
