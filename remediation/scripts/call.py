"""Call one remediation skill over A2A, by hand.

Exists because the remediation service has no HTTP surface of its own worth curling: it speaks
A2A JSON-RPC, and a hand-written curl has to build an envelope, a message and a data part. This
is `make a2a`, and it is also the thing to reach for when the graph is doing something you do
not believe -- the same request the graph sends, with the stream printed as it arrives.

It deliberately uses the SDK client rather than raw JSON-RPC, so what it exercises is the
contract Firebreak uses and not a parallel implementation of it.

    uv run --project remediation remediation/scripts/call.py http://localhost:8100 \\
        dry_run_action '{"action_type":"disable_flag","params":{"flag":"paymentFailure"}}'
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

import httpx
from a2a.client import ClientConfig, create_client
from a2a.helpers.proto_helpers import get_data_parts, new_data_part, new_message
from a2a.types import AgentCard, Role, SendMessageRequest, TaskState
from google.protobuf.json_format import ParseDict

USAGE = (
    "usage: call.py <base-url> <skill> '<action json>'\n"
    "  skills: dry_run_action | execute_action | verify_action | undo_action"
)


async def card_pointing_at(http: httpx.AsyncClient, base_url: str) -> AgentCard:
    """Fetch the agent card, then point its interfaces at the address we were given.

    The card advertises `http://remediation:8100/`, which is correct and is what Firebreak
    uses: it is the service's address *on the compose network*. From a laptop that name does
    not resolve, so a client that fetches the card at localhost and then dials the address the
    card declares fails with "nodename nor servname provided".

    Rewriting it here rather than adding a second interface to the card is deliberate. The
    card should describe the service as its real callers reach it; it is this hand probe that
    is the unusual caller, reaching in from outside the network, so this is where the
    adjustment belongs. The contract -- skills, modes, protocol binding -- is still the
    service's own.
    """
    response = await http.get(f"{base_url.rstrip('/')}/.well-known/agent-card.json")
    response.raise_for_status()
    card = ParseDict(response.json(), AgentCard())
    for interface in card.supported_interfaces:
        interface.url = f"{base_url.rstrip('/')}/"
    return card


async def main(base_url: str, skill: str, action: dict[str, Any]) -> int:
    payload = {"skill": skill, "action": action}
    # Generous: a verification is a 90s settle plus a 300s window by default.
    async with httpx.AsyncClient(timeout=600) as http:
        client = await create_client(
            await card_pointing_at(http, base_url),
            ClientConfig(streaming=True, httpx_client=http),
        )
        print(f"-> {skill} {json.dumps(action)}", flush=True)
        final: dict[str, Any] = {}
        async for response in client.send_message(
            SendMessageRequest(message=new_message([new_data_part(payload)], role=Role.ROLE_USER))
        ):
            which = response.WhichOneof("payload")
            if which == "status_update":
                status = response.status_update.status
                parts = (
                    get_data_parts(status.message.parts) if status.HasField("message") else []
                )
                name = TaskState.Name(status.state).removeprefix("TASK_STATE_").lower()
                for part in parts:
                    if isinstance(part, dict):
                        print(f"   [{name}] {json.dumps(part)}", flush=True)
            elif which == "artifact_update":
                for part in get_data_parts(response.artifact_update.artifact.parts):
                    if isinstance(part, dict):
                        final = part
        await client.close()

    print("\n--- result ---")
    print(json.dumps(final, indent=2))
    # Non-zero for refused and failed, so this can be used in a shell check.
    return 0 if final.get("status") == "ok" else 1


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(USAGE, file=sys.stderr)
        raise SystemExit(2)
    try:
        parsed = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
    except ValueError as exc:
        print(f"the action is not valid JSON: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    raise SystemExit(asyncio.run(main(sys.argv[1], sys.argv[2], parsed)))
