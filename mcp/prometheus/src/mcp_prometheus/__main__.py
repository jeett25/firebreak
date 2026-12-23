"""`python -m mcp_prometheus` starts the server over streamable HTTP."""

from .config import HOST, PORT
from .server import create_server, transport_security


def main() -> None:
    create_server().run(
        transport="streamable-http",
        host=HOST,
        port=PORT,
        transport_security=transport_security(HOST, PORT),
    )


if __name__ == "__main__":
    main()
