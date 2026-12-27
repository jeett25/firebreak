"""What each model call must return.

Groq's structured-output mode constrains decoding to a JSON Schema, but only if the schema
is *strict*: every property listed in `required`, and `additionalProperties: false` on every
object. So no field here is optional and none has a default the model may omit. Where a
value can be absent the type carries the absence instead -- an empty string, an empty list,
a confidence of 0 -- which is also better for the UI, because a missing key and a known-
empty one look different to a reducer.

Two of these schemas are deliberately small. A model asked for twelve fields fills twelve
fields, whether or not it has twelve things to say, and padding is worse than silence in an
incident.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    """Forbid extras here too, so a model that invents a key fails validation on our side as
    well as on Groq's."""

    model_config = ConfigDict(extra="forbid")


# --- the Commander's plan --------------------------------------------------------------


class InvestigationPlan(Strict):
    summary: str = Field(description="One sentence: what this investigation is trying to settle.")
    steps: list[str] = Field(
        description="3 to 5 short steps, each naming what will be measured or read.",
        max_length=6,
    )
    dispatched: list[str] = Field(
        description=(
            "Which specialists to run, from the list you were given. Only name ones that can "
            "help with these alerts."
        ),
        max_length=6,
    )


# --- what a specialist reports -----------------------------------------------------------


class ReportedFinding(Strict):
    """One observation. `title` is what a responder sees in the timeline, so it states the
    number, not the activity: 'cart error ratio 0.73' rather than 'checked cart errors'."""

    finding_id: str = Field(
        description=(
            "A short stable id of your own, lowercase with hyphens, prefixed with your agent "
            "name, e.g. 'f-metrics-cart-onset'."
        )
    )
    kind: str = Field(description="One of: evidence, hypothesis, status.")
    title: str = Field(description="Under 120 characters. State the finding, not the activity.")
    body: str = Field(
        description=(
            "The reasoning, with the numbers and timestamps it rests on. Say plainly when a "
            "measurement rules something out."
        )
    )
    confidence: float = Field(
        ge=0, le=1, description="How sure you are of this observation. 0 if you cannot judge."
    )
    tool_call_ids: list[str] = Field(
        description="The ids of the tool calls this rests on, from the transcript.",
        max_length=20,
    )


class SpecialistReport(Strict):
    findings: list[ReportedFinding] = Field(
        description="What you learned. One to four findings. Report nothing rather than padding.",
        max_length=6,
    )
    summary: str = Field(description="One or two sentences for the Commander.")
    no_evidence_reason: str = Field(
        description=(
            "If you found nothing useful, say why in one sentence -- the tool failed, the data "
            "was flat, the window was wrong. Empty string if you did find something."
        )
    )


# --- the Commander's synthesis -----------------------------------------------------------


class RankedHypothesis(Strict):
    hypothesis_id: str = Field(description="Short id, e.g. 'h1'.")
    cause: str = Field(description="The cause, as one sentence a responder could act on.")
    service: str = Field(description="The service at fault, or empty if it is not yet clear.")
    category: str = Field(
        description="One of: feature flag, deploy, dependency, capacity, configuration, unknown."
    )
    confidence: float = Field(ge=0, le=1, description="0 to 1, across all hypotheses.")
    evidence_ids: list[str] = Field(
        description=(
            "finding_ids from the findings you were given. A hypothesis with no evidence ids "
            "is not a hypothesis."
        ),
        max_length=20,
    )
    reasoning: str = Field(description="Why this ranking, naming the evidence that moved it.")


class Ranking(Strict):
    hypotheses: list[RankedHypothesis] = Field(
        description="Most likely first. Two to four, including the ones you ruled out and why.",
        max_length=5,
    )
    headline: str = Field(description="One sentence a responder can read as the current answer.")


# --- the Commander's proposal --------------------------------------------------------------


class ActionParams(Strict):
    """Every parameter any catalog action takes, as a closed set of named strings.

    A free-form `dict[str, str]` cannot be strict -- an open map is the one thing Groq's
    strict mode forbids -- and having to name the fields turns out to be the better design:
    the model cannot invent a parameter name, only leave one empty. `as_dict()` drops the
    empties, and `catalog.validate_params` then rejects any that do not belong to the action.
    """

    flag: str = Field(description="Feature flag key, for disable_flag and enable_flag.")
    service: str = Field(
        description="Service name, for restart_service, scale_service, rollback_deploy."
    )
    replicas: str = Field(description="Replica count as a string, for scale_service.")
    to_version: str = Field(description="Target version, for rollback_deploy.")

    def as_dict(self) -> dict[str, str]:
        return {k: v for k, v in self.model_dump().items() if str(v).strip()}


class ProposedAction(Strict):
    action_type: str = Field(description="Exactly one name from the action catalog you were given.")
    params: ActionParams = Field(
        description="Fill only the parameters that action takes. Leave the others as empty strings."
    )
    rationale: str = Field(
        description="At least a sentence: why this action, resting on which evidence."
    )
    evidence_refs: list[str] = Field(
        description="finding_ids supporting this action.", max_length=20
    )
    blast_radius: str = Field(description="What else this touches, and what recovers if it works.")
    undo_plan: str = Field(description="How it is reversed, and how fast.")
    confidence: float = Field(ge=0, le=1, description="How sure you are this is the right fix.")


class Escalation(Strict):
    """Produced instead of an action when the run cannot responsibly propose one."""

    reason: str = Field(description="Why this needs a human, in one sentence.")
    what_is_known: str = Field(description="The findings that do hold, briefly.")
    what_to_check: list[str] = Field(
        description="What a responder should look at next.", max_length=6
    )


class KnowledgeQuery(Strict):
    """The query the knowledge specialist wants to run."""

    query: str = Field(description="The search query. One line, no quotes around the whole thing.")
    service: str = Field(
        description=(
            "The service the query is about, exactly as the alert names it, or an empty string "
            "if the question is not about one service."
        )
    )
    should_search: bool = Field(
        description=(
            "False only if the incident is so unspecific that no search could help. Prefer true: "
            "a cheap search that returns nothing is better than a guess."
        )
    )


class RetrievalJudgement(Strict):
    """Whether a retrieval answered the question, and what to try instead."""

    is_sufficient: bool = Field(
        description="True if at least one passage speaks directly to this incident."
    )
    reason: str = Field(description="One sentence on what the passages do or do not cover.")
    better_query: str = Field(
        description=(
            "If insufficient, a substantially different query to try instead. Empty string if "
            "the passages are sufficient."
        )
    )


class KnowledgeFinding(Strict):
    """What one retrieved passage says.

    Separate from `ReportedFinding` because the evidence is a different kind of thing. A telemetry
    specialist cites `tool_call_ids` -- the calls it made. The knowledge specialist cites
    *passages*, and `runbooks/payment.md#Fix` is not a tool call id. Overloading the field would
    have made every consumer guess which it was looking at.
    """

    finding_id: str = Field(
        description="A short stable id of your own, e.g. 'f-knowledge-checkout-dependency'."
    )
    title: str = Field(description="Under 120 characters. State what the corpus says.")
    body: str = Field(
        description=(
            "What the runbook or catalog entry says, quoting the specific claim where there is "
            "one. Do not add diagnosis of your own."
        )
    )
    confidence: float = Field(
        ge=0,
        le=1,
        description=(
            "How directly the passage addresses this incident -- not how much you believe the "
            "runbook."
        ),
    )
    citations: list[str] = Field(
        description=(
            "The citations of the passages this rests on, copied exactly from the brackets above "
            "each passage, e.g. 'runbooks/payment.md#Fix'."
        ),
        max_length=8,
    )


class KnowledgeReport(Strict):
    findings: list[KnowledgeFinding] = Field(
        description="What the corpus says. One to four. Nothing rather than padding.",
        max_length=6,
    )
    summary: str = Field(description="One or two sentences for the Commander.")
    no_evidence_reason: str = Field(
        description=(
            "If the passages do not address this incident, say so in one sentence. Empty string "
            "if they do."
        )
    )


# --- the postmortem draft ----------------------------------------------------------------


class DraftActionItem(Strict):
    """One follow-up. `done` is not a field: a draft cannot have finished anything."""

    title: str = Field(
        description="One concrete piece of follow-up work, phrased as something to do."
    )
    owner: str = Field(
        description=(
            "The team or service owner it belongs to, from the service catalog if you were "
            "given one. Empty string if you cannot tell."
        )
    )


class PostmortemDraft(Strict):
    """What the Postmortem agent writes. Maps onto Sevline's `postmortemDraft` subdocument.

    Deliberately the same four things a human postmortem has, and no extra fields: a model
    asked for "lessons learned" and "contributing factors" as well will write both, whether
    or not the incident had any, and a postmortem padded with invented reflection is worse
    than a short one that states what happened.
    """

    summary: str = Field(
        description=(
            "Two to four sentences: what broke, who it affected, how it was fixed. No "
            "preamble, no 'this postmortem describes'."
        )
    )
    timeline: list[str] = Field(
        description=(
            "The sequence, one line each, oldest first, starting with a full ISO-8601 UTC "
            "instant: '2026-12-27T14:22:45Z the paymentFailure flag was set to 100%'. Only "
            "times you were actually given. Do not invent a time to fill a gap."
        ),
        max_length=12,
    )
    root_cause: str = Field(
        description=(
            "The cause, with the evidence that establishes it. If the evidence does not "
            "establish one, say exactly that and say what the leading hypothesis was."
        )
    )
    impact: str = Field(
        description=(
            "What the users or the system actually experienced, with numbers and a duration "
            "where you have them. Say 'not measured' rather than estimating."
        )
    )
    action_items: list[DraftActionItem] = Field(
        description=(
            "Two to five follow-ups that this incident actually justifies. Prefer the "
            "unanswered question over the generic 'add more monitoring'."
        ),
        max_length=6,
    )
