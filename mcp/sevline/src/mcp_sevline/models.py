"""The shapes the tools return.

These are the server's contract with the agent twice over: the MCP SDK turns them into the tool's
`outputSchema`, so the model is told the shape before it calls, and Pydantic validates the result
on the way out. Field descriptions are part of the schema, so they are written for the model.

The write results all carry `created`. Sevline answers 201 when a row was written and 200 when an
idempotency key matched one that already existed, and the agent has to be able to tell the
difference: "I already posted this" is a different fact from "I posted this".
"""

from pydantic import BaseModel, Field


class Person(BaseModel):
    """A Sevline user. `role` is 'agent' for anything Firebreak wrote itself."""

    name: str
    role: str


class FindingRef(BaseModel):
    """One finding already on the incident, as written by an agent."""

    finding_id: str = Field(..., description="Cite this in an action's evidence_refs.")
    kind: str = Field(..., description="hypothesis, evidence or status.")
    title: str
    agent: str = Field(..., description="Which agent wrote it: metrics, tracelog, change, ...")
    confidence: float | None = None
    at: str = Field(..., description="When it was posted, ISO-8601 UTC.")
    body: str | None = Field(None, description="Trimmed; the full text is on the incident page.")


class TimelineEntry(BaseModel):
    """One non-finding event, flattened to a line."""

    at: str
    type: str = Field(..., description="created, status_changed, note, action_approved, ...")
    actor: str
    detail: str | None = Field(None, description="The status move or note body, trimmed.")


class ActionSummary(BaseModel):
    """An action request, as much of it as a decision needs."""

    action_id: str = Field(..., description="Pass this to get_action.")
    action_type: str
    tier: int = Field(..., description="0 read-only, 1 auto-approved, 2 needs a human.")
    status: str = Field(
        ..., description="proposed, auto_approved, approved, rejected, executed, verified, ..."
    )
    params: dict = Field(default_factory=dict)
    created_at: str
    decided_by: str | None = None
    decision_reason: str | None = None


class ActionDetail(ActionSummary):
    """One action in full, for checking whether a proposal was approved and on what terms."""

    incident_id: str
    version: int = Field(..., description="Sevline's optimistic-concurrency counter.")
    rationale: str
    evidence_refs: list[str] = Field(
        default_factory=list, description="finding_ids cited as the case for this fix."
    )
    blast_radius: str | None = None
    undo_plan: str | None = None
    dry_run: dict = Field(default_factory=dict)
    result: dict | None = Field(None, description="What remediation reported back, if anything.")
    note: str | None = None


class IncidentSummary(BaseModel):
    """The state of one incident: enough to carry on an investigation, not the whole record."""

    key: str = Field(..., description="The human-facing id, e.g. INC-3.")
    incident_id: str = Field(..., description="The id Sevline's routes take.")
    version: int = Field(..., description="Sevline's optimistic-concurrency counter.")
    title: str
    description: str | None = Field(None, description="Trimmed.")
    severity: str
    peak_severity: str = Field(..., description="Worst it has ever been; decides the postmortem.")
    status: str = Field(..., description="investigating, identified, monitoring, resolved, closed.")
    ai_status: str = Field(..., description="Where Firebreak's own run is.")
    services: list[str] = Field(default_factory=list)
    source: str = Field(..., description="human or firebreak.")
    alert_fingerprint: str | None = None
    commander: Person | None = Field(None, description="Null means nobody has taken command yet.")
    reported_by: Person | None = None
    created_at: str
    resolved_at: str | None = None
    writable: bool = Field(
        ..., description="False once closed: Sevline refuses every write to a closed incident."
    )
    has_postmortem: bool = Field(..., description="A human-written postmortem exists.")
    has_postmortem_draft: bool = Field(..., description="Firebreak has written a draft.")
    draft_accepted: bool = Field(
        ..., description="A responder has adopted the draft. Do NOT overwrite it after this."
    )
    findings: list[FindingRef] = Field(default_factory=list)
    findings_returned: int
    findings_total: int
    open_actions: list[ActionSummary] = Field(
        default_factory=list,
        description="Actions still awaiting something: proposed, auto_approved, approved, "
        "executing or verification_failed. Call get_action for the rationale and dry run.",
    )
    recent_events: list[TimelineEntry] = Field(
        default_factory=list, description="Latest non-finding events, newest last."
    )
    events_returned: int
    events_total: int
    truncated: bool = Field(
        ..., description="True when findings or events were capped: some are NOT shown."
    )
    note: str | None = Field(None, description="What was dropped, and what to do about it.")


class IncidentListItem(BaseModel):
    key: str
    incident_id: str
    title: str
    severity: str
    status: str
    ai_status: str
    services: list[str] = Field(default_factory=list)
    created_at: str


class IncidentListResult(BaseModel):
    filter: str = Field(..., description="The filters that were applied, as text.")
    incidents: list[IncidentListItem] = Field(default_factory=list)
    incidents_returned: int
    incidents_total: int = Field(..., description="Matches before capping, across all pages.")
    truncated: bool
    note: str | None = None


class ActionListResult(BaseModel):
    key: str
    incident_id: str
    actions: list[ActionSummary] = Field(default_factory=list)
    actions_returned: int
    actions_total: int
    truncated: bool
    note: str | None = None


class CreatedIncident(BaseModel):
    key: str
    incident_id: str
    version: int
    status: str
    severity: str
    created: bool = Field(
        ...,
        description="False means an open incident with the same alert_fingerprint already "
        "existed and was returned instead. Nothing was written.",
    )
    note: str


class FindingWritten(BaseModel):
    key: str
    incident_id: str
    finding_id: str
    created: bool = Field(
        ..., description="False means this finding_id was already on the incident; nothing changed."
    )
    note: str


class ActionProposed(BaseModel):
    key: str
    incident_id: str
    action_id: str
    action_type: str
    tier: int
    status: str = Field(
        ...,
        description="'proposed' for tier 2 (a responder must approve before anything runs); "
        "'auto_approved' for tier 0 and 1.",
    )
    created: bool = Field(
        ..., description="False means this idempotency_key already existed; nothing was written."
    )
    note: str


class DraftWritten(BaseModel):
    key: str
    incident_id: str
    written: bool = Field(
        ..., description="False means the stored draft was already identical; nothing was written."
    )
    summary_chars: int
    action_items: int
    note: str
