"""The Agent Card: what this service says it is, at the well-known path.

The card is A2A's discovery document, so a client that has only the base URL can learn the
skills, the transports and the input and output modes. a2a-sdk 1.4.1 implements protocol 1.0,
where the card is a **protobuf message** rather than a Pydantic model and the shape changed
in ways worth stating, because every tutorial written against 0.3 gets them wrong:

* there is no top-level `url`. Addresses live in `supported_interfaces`, one
  `AgentInterface` per transport binding, each carrying its own `protocol_version`.
* `examples` moved from the card onto each `AgentSkill`.
* input and output modes moved off `AgentCapabilities` onto the card as
  `default_input_modes` / `default_output_modes`.

The skills are the four in PROJECT.md section 9, and the descriptions are written for the
reader who matters: another team's agent deciding whether to call this. Each one says what it
refuses as well as what it does, because "dry_run_action never changes anything" is the fact
that makes it safe to call without an approval.
"""

from __future__ import annotations

from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentProvider,
    AgentSkill,
)
from a2a.utils.constants import PROTOCOL_VERSION_1_0, TransportProtocol

from . import config

# Both directions are structured data, not prose: a skill is called with a JSON object and
# answers with one. `text/plain` is listed as an output because the narrator's explanation
# rides along, and a caller that only wants the sentence can take it.
INPUT_MODES = ["application/json"]
OUTPUT_MODES = ["application/json", "text/plain"]

SKILLS = [
    AgentSkill(
        id="dry_run_action",
        name="Dry run an action",
        description=(
            "Check an action against this service's policy and read its preconditions from "
            "the real target, without changing anything. Returns the tier this service will "
            "treat it as, whether a human approval is required, the blast radius, the undo "
            "plan and the exact query that will be used to verify it. Changes nothing, ever, "
            "so it is safe to call before anyone has approved the action."
        ),
        tags=["remediation", "safety", "read-only"],
        examples=[
            '{"skill":"dry_run_action","action":{"action_type":"disable_flag",'
            '"params":{"flag":"paymentFailure"}}}'
        ],
        input_modes=INPUT_MODES,
        output_modes=OUTPUT_MODES,
    ),
    AgentSkill(
        id="execute_action",
        name="Execute an action",
        description=(
            "Run an approved action against the target. Refuses unless its own policy allows "
            "the action, and unless Sevline -- asked directly, with this service's own "
            "credential -- records that exact action as approved with a matching idempotency "
            "key, action type and parameters. The tier claimed by the caller is ignored."
        ),
        tags=["remediation", "write"],
        examples=[
            '{"skill":"execute_action","action":{"action_id":"68f...","action_type":'
            '"disable_flag","params":{"flag":"paymentFailure"},"idempotency_key":"run-1:1"}}'
        ],
        input_modes=INPUT_MODES,
        output_modes=OUTPUT_MODES,
    ),
    AgentSkill(
        id="verify_action",
        name="Verify an action",
        description=(
            "Watch the recovery signal after an action has run: a PromQL query against the "
            "same recording rule the alert fires on, sampled until it has been under its "
            "threshold for several consecutive samples or the window runs out. If the signal "
            "never recovers, this undoes the action itself. A signal that cannot be read is "
            "reported as unverified, never as recovered."
        ),
        tags=["remediation", "verification", "read-only"],
        examples=[
            '{"skill":"verify_action","action":{"action_id":"68f...","action_type":"disable_flag","params":{"flag":"paymentFailure"}},"undo_on_failure":true}'
        ],
        input_modes=INPUT_MODES,
        output_modes=OUTPUT_MODES,
    ),
    AgentSkill(
        id="undo_action",
        name="Undo an action",
        description=(
            "Reverse an action this service performed, using the previous value the execution "
            "recorded. Needs no fresh approval, deliberately: an undo is what makes an action "
            "reversible, and gating it on a second human would mean nobody answering leaves "
            "the broken change in place."
        ),
        tags=["remediation", "write", "rollback"],
        examples=[
            '{"skill":"undo_action","action":{"action_id":"68f...","action_type":'
            '"disable_flag","params":{"flag":"paymentFailure"},"previous":{"current":"100%"}}}'
        ],
        input_modes=INPUT_MODES,
        output_modes=OUTPUT_MODES,
    ),
]


def build(public_url: str = config.PUBLIC_URL, rpc_path: str = "/") -> AgentCard:
    base = public_url.rstrip("/")
    return AgentCard(
        name="Firebreak Remediation",
        description=(
            "The only service in Firebreak allowed to change the target system. It holds the "
            "action catalog, its own policy, the feature-flag write path and the container "
            "control socket, and it confirms every approval with the incident tracker itself "
            "rather than trusting the agent that asked."
        ),
        version=config.VERSION,
        provider=AgentProvider(organization="Firebreak", url="https://github.com/Jeett25"),
        supported_interfaces=[
            AgentInterface(
                url=f"{base}{rpc_path}",
                protocol_binding=TransportProtocol.JSONRPC.value,
                protocol_version=PROTOCOL_VERSION_1_0,
            )
        ],
        capabilities=AgentCapabilities(
            # Verification takes minutes. Streaming is what lets the caller show "sampled the
            # error ratio: 0.004, 2 of 3 healthy" instead of a spinner.
            streaming=True,
            push_notifications=False,
        ),
        default_input_modes=INPUT_MODES,
        default_output_modes=OUTPUT_MODES,
        skills=SKILLS,
        documentation_url="https://github.com/Jeett25/firebreak/blob/main/remediation/README.md",
    )
