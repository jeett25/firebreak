"""Loading the MCP tool servers as LangChain tools.

`langchain-mcp-adapters` does the conversion. What this module adds is which server each
agent is allowed to see, and a cache so the tool *list* is fetched once per process rather
than once per run -- the list is a `tools/list` round trip, and on a loaded laptop that is
not free.

The sessions themselves are not cached. The adapter opens a fresh streamable-HTTP session
per tool call when it is given a connection rather than a live session, and that is the
behaviour taken here on purpose: a long-lived session held across a run that pauses for a
human approval (Session 8) is a session that will be dead when the run resumes.

Note the asymmetry in `AGENT_SERVERS`: no agent is given `mcp-sevline`. The agents have no
write path into the record at all -- findings travel through the outbox. See firebreak/
sevline.py for why.
"""

from __future__ import annotations

import logging

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.sessions import StreamableHttpConnection

from firebreak import config
from firebreak.tools import cassette

logger = logging.getLogger(__name__)

# Which tool servers each agent may reach. An agent not listed gets no tools, which is the
# right answer for the Commander: it reasons over findings and dispatches, it does not query.
AGENT_SERVERS: dict[str, tuple[str, ...]] = {
    "metrics": ("mcp-prometheus",),
    "tracelog": ("mcp-jaeger", "mcp-opensearch"),
    "change": ("mcp-changes",),
    # knowledge searches the local corpus (firebreak/rag), so it needs no MCP server at all.
    "knowledge": (),
    "commander": (),
    # The single-agent baseline gets everything the four specialists have between them. It is
    # the control in the multi-agent comparison, so withholding a tool from it would make the
    # comparison about tool access rather than about architecture. (Still not mcp-sevline: the
    # no-write rule is a property of the system, not of one architecture.)
    "baseline": ("mcp-prometheus", "mcp-jaeger", "mcp-opensearch", "mcp-changes"),
}


def connections() -> dict[str, StreamableHttpConnection]:
    return {
        name: StreamableHttpConnection(
            transport="streamable_http",
            url=url,
            # Generous: a condensed trace search against a busy OpenSearch has been measured
            # at 20 seconds on this machine, and a timeout here looks to the agent like a
            # broken tool rather than a slow one.
            timeout=config.MCP_TOOL_TIMEOUT_SECONDS,
            sse_read_timeout=config.MCP_TOOL_TIMEOUT_SECONDS,
        )
        for name, url in config.MCP_URLS.items()
    }


def build_client() -> MultiServerMCPClient:
    return MultiServerMCPClient(
        connections(),
        # An MCP tool error (`isError=true`) comes back as a ToolMessage the agent can read
        # and work around, instead of an exception that ends the investigation. The five
        # servers answer a bad query with Prometheus's own parse error, which is advice.
        handle_tool_errors=True,
    )


class ToolRegistry:
    """One process-wide registry. Built at startup, so a missing tool server is a log line
    at boot rather than a surprise in the middle of an incident."""

    def __init__(
        self, client: MultiServerMCPClient | None = None, tape: cassette.Cassette | None = None
    ) -> None:
        self._client = client or build_client()
        self._by_server: dict[str, list[BaseTool]] = {}
        self._errors: dict[str, str] = {}
        # Injected, not read from config here, so a test or an eval run can hand in its own
        # recording without the environment deciding for it.
        self._tape = tape

    @property
    def tape(self) -> cassette.Cassette | None:
        return self._tape

    @property
    def errors(self) -> dict[str, str]:
        return dict(self._errors)

    async def load(self, server: str) -> list[BaseTool]:
        if server in self._by_server:
            return self._by_server[server]
        # In replay the recording is the source of truth, servers or no servers. Checked
        # before the connection, so a replay on a laptop that has never run the lab behaves
        # exactly like one on the machine that recorded it.
        if self._tape is not None and self._tape.mode == cassette.REPLAY:
            tools = self._tape.tools_for(server)
            self._by_server[server] = tools
            logger.info(
                "MCP tools replayed",
                extra={"fields": {"server": server, "tools": [t.name for t in tools]}},
            )
            return tools
        if server not in self._client.connections:
            self._errors[server] = "no URL configured"
            return []
        try:
            tools = await self._client.get_tools(server_name=server)
        except Exception as exc:  # noqa: BLE001 - a dead tool server must not stop the service
            self._errors[server] = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "could not load MCP tools",
                extra={"fields": {"server": server, "err": str(exc)[:300]}},
            )
            return []
        if self._tape is not None:
            self._tape.remember_tools(server, tools)
            tools = [cassette.wrap(tool, self._tape) for tool in tools]
        self._by_server[server] = tools
        self._errors.pop(server, None)
        logger.info(
            "MCP tools loaded",
            extra={"fields": {"server": server, "tools": [t.name for t in tools]}},
        )
        return tools

    async def load_all(self) -> dict[str, list[BaseTool]]:
        for server in self._client.connections:
            await self.load(server)
        return dict(self._by_server)

    async def for_agent(self, agent: str) -> list[BaseTool]:
        """The tools one agent may call, with the server each came from remembered."""
        tools: list[BaseTool] = []
        for server in AGENT_SERVERS.get(agent, ()):
            tools.extend(await self.load(server))
        return tools

    def server_of(self, tool_name: str) -> str:
        for server, tools in self._by_server.items():
            if any(tool.name == tool_name for tool in tools):
                return server
        return "unknown"

    def summary(self) -> dict[str, int | str]:
        """For `/health`: how many tools each server offered, or why it offered none."""
        out: dict[str, int | str] = {s: len(t) for s, t in self._by_server.items()}
        out.update(self._errors)
        return out
