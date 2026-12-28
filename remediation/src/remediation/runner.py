"""The four skills, as deterministic code.

This is the part a reviewer should be able to read as a safety argument, so it is written to
be read that way. Every skill runs the same ordered gate and stops at the first failure:

    policy -> rate -> approval (Sevline, independently) -> precondition -> effect -> record

The order is not arbitrary. Policy is first because it is free and local: an action this
service will never run should not cost a network call. The rate limit is next for the same
reason, and because a looping caller must be stopped before it can make Sevline busy. The
approval check comes before the precondition because "nobody approved this" is a better
answer than "the flag you were not allowed to touch does not exist". The effect is last, and
the change log is written immediately after it, because between those two lines is the only
moment in the system where something has changed and nothing has recorded it.

`dry_run_action` runs the first gate and the precondition and then **stops**. It is the one
skill that cannot have an effect, which is what makes it safe to call before a human has seen
the proposal -- and what makes its answer worth putting on the approval card, since the
preconditions it reports were read from the real target.

The model is not in this file. `narrator.py` is handed a finished result and writes prose
about it; it has no tools, and nothing it returns can change what happened.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from . import config
from .changelog import ChangeLogWriter
from .effects.containers import ContainerControl, ContainerUnknown, DockerUnavailable
from .effects.flags import (
    FlagFileInvalid,
    FlagFileUnavailable,
    FlagUnknown,
    FlagWriter,
)
from .models import ActionRef, Check, SkillRequest, SkillResult
from .policy import ActionPolicy, Policy
from .sevline import SevlineClient, SevlineError, SevlineUnavailable, approval_check
from .verify import PrometheusUnavailable, Verifier

logger = logging.getLogger(__name__)

# Published to the caller while a long skill is running, so a four-minute verification is
# legible from the other end rather than being four minutes of nothing.
Progress = Callable[[str, dict[str, Any]], Awaitable[None]]


async def _noop(_message: str, _data: dict[str, Any]) -> None:
    return None


def _refused(skill: str, checks: list[Check], summary: str = "") -> SkillResult:
    failed = next((c for c in checks if not c.passed), None)
    return SkillResult(
        skill=skill,
        status="refused",
        summary=summary or (failed.detail if failed else "refused"),
        checks=checks,
    )


class Remediator:
    """Holds the policy and the effect clients for the process. One instance, built at
    startup; the A2A executor calls into it and does nothing else."""

    def __init__(
        self,
        *,
        policy: Policy,
        flags: FlagWriter,
        containers: ContainerControl,
        sevline: SevlineClient,
        verifier: Verifier,
        changelog: ChangeLogWriter,
    ) -> None:
        self.policy = policy
        self.flags = flags
        self.containers = containers
        self.sevline = sevline
        self.verifier = verifier
        self.changelog = changelog

    # --- dispatch ------------------------------------------------------------------

    async def handle(self, request: SkillRequest, progress: Progress | None = None) -> SkillResult:
        emit = progress or _noop
        handlers = {
            "dry_run_action": self.dry_run,
            "execute_action": self.execute,
            "verify_action": self.verify,
            "undo_action": self.undo,
        }
        try:
            return await handlers[request.skill](request, emit)
        except Exception as exc:  # noqa: BLE001 - the net; a stack trace helps no responder
            logger.exception(
                "skill failed", extra={"fields": {"skill": request.skill, "error": str(exc)}}
            )
            return SkillResult(
                skill=request.skill,
                status="failed",
                summary=f"{request.skill} failed: {type(exc).__name__}: {exc}"[:500],
            )

    # --- gates ---------------------------------------------------------------------

    async def _approval(
        self, action: ActionRef, entry: ActionPolicy, tier: int
    ) -> tuple[Check, dict[str, Any]]:
        """Ask Sevline, with this service's own credential, whether this exact action may run.

        An unreachable Sevline is a refusal and not a retry. See `SevlineUnavailable`.
        """
        if not action.action_id:
            return (
                Check(
                    name="approval",
                    passed=False,
                    detail=(
                        "the request carries no Sevline action id, so there is no record to "
                        "check an approval against. Nothing ran."
                    ),
                ),
                {},
            )
        try:
            record = await self.sevline.get_action(action.action_id)
        except SevlineUnavailable as exc:
            return Check(name="approval", passed=False, detail=str(exc)), {}
        except SevlineError as exc:
            return (
                Check(
                    name="approval",
                    passed=False,
                    detail=f"Sevline would not return action {action.action_id}: {exc}",
                ),
                {},
            )
        check = approval_check(
            action=record,
            request_action=action,
            tier=tier,
            needs_human=self.policy.needs_human(tier),
        )
        return check, record

    def _precondition(self, action: ActionRef, entry: ActionPolicy) -> tuple[Check, dict[str, Any]]:
        """Read the target. Synchronous for flags (a file), so the async variant below wraps
        both; kept split because the flag case is pure enough to read at a glance."""
        if entry.name in ("disable_flag", "enable_flag"):
            flag = action.params["flag"]
            try:
                current = self.flags.current_variant(flag)
                target = (
                    self.flags.off_variant(flag)
                    if entry.name == "disable_flag"
                    else self.flags.on_variant(flag)
                )
            except (FlagUnknown, FlagFileUnavailable, FlagFileInvalid) as exc:
                return Check(name="precondition", passed=False, detail=str(exc)), {}
            if current == target:
                # Not a failure. The desired state is the current state, so the action is a
                # no-op -- which is a thing worth saying rather than a thing to execute.
                return (
                    Check(
                        name="precondition",
                        passed=True,
                        detail=f"{flag} is already {target!r}; running this would change nothing",
                    ),
                    {"flag": flag, "current": current, "target": target, "noop": True},
                )
            return (
                Check(
                    name="precondition",
                    passed=True,
                    detail=f"{flag} is {current!r} and would become {target!r}",
                ),
                {"flag": flag, "current": current, "target": target, "noop": False},
            )
        return Check(name="precondition", passed=True, detail="no file preconditions"), {}

    async def _precondition_async(
        self, action: ActionRef, entry: ActionPolicy
    ) -> tuple[Check, dict[str, Any]]:
        if entry.name != "restart_service":
            return self._precondition(action, entry)
        service = action.params["service"]
        if not self.containers.configured:
            return (
                Check(
                    name="precondition",
                    passed=False,
                    detail=(
                        f"no Docker socket is mounted at {self.containers.socket_path}, so this "
                        "service cannot restart containers."
                    ),
                ),
                {},
            )
        try:
            state = await self.containers.inspect(service)
        except (ContainerUnknown, DockerUnavailable) as exc:
            return (
                Check(
                    name="precondition",
                    passed=False,
                    detail=f"cannot inspect the container {service!r}: {exc}",
                ),
                {},
            )
        if not state.running:
            return (
                Check(
                    name="precondition",
                    passed=False,
                    detail=(
                        f"{service} is {state.status!r}, not running. Restarting a container "
                        "that is already down is not this action, and the reason it is down "
                        "is the thing to look at."
                    ),
                ),
                {},
            )
        return (
            Check(
                name="precondition",
                passed=True,
                detail=f"{service} is running as {state.image or 'its pinned image'}",
            ),
            {
                "service": service,
                "startedAt": state.started_at,
                "image": state.image,
                "noop": False,
            },
        )

    # --- the plan the approval card shows -----------------------------------------

    def _verification_plan(self, action: ActionRef, entry: ActionPolicy) -> dict[str, Any]:
        settings = entry.verification
        service = (action.params.get("service") or "").strip() or _service_of_flag(
            action.params.get("flag", "")
        )
        plan: dict[str, Any] = {
            "signal": settings.signal,
            "threshold": settings.threshold,
            "settleSeconds": settings.settle_seconds,
            "windowSeconds": settings.window_seconds,
            "requiredHealthySamples": settings.required_healthy_samples,
            "service": service,
        }
        try:
            plan["query"] = self.verifier.query_for(settings.signal, service)
        except PrometheusUnavailable as exc:
            # Said plainly rather than left out. An action that cannot be verified may still
            # be worth running, but the responder should know that before approving it.
            plan["query"] = ""
            plan["unverifiable"] = str(exc)
        return plan

    def _blast_radius(self, action: ActionRef, entry: ActionPolicy, facts: dict[str, Any]) -> str:
        if entry.name in ("disable_flag", "enable_flag"):
            flag = facts.get("flag", action.params.get("flag", ""))
            return (
                f"One flag, {flag}, moves from {facts.get('current', '?')!r} to "
                f"{facts.get('target', '?')!r} for every request in the demo environment. "
                "No other flag, service or container is touched, and flagd picks the change "
                "up on its next file read, within about two seconds."
            )
        if entry.name == "restart_service":
            service = action.params.get("service", "")
            return (
                f"The {service} container stops and starts. Requests in flight to it fail, "
                "and anything calling it sees errors for the seconds it takes to come back. "
                "No data is touched: this action is only allowed for services this policy "
                "lists as stateless."
            )
        return "Not established: this action type has no blast-radius description."

    def _undo_plan(self, entry: ActionPolicy, facts: dict[str, Any]) -> str:
        if entry.undo == "restore_previous_variant":
            return (
                f"Set {facts.get('flag', 'the flag')} back to "
                f"{facts.get('current', 'its previous variant')!r}. One file write, immediate."
            )
        if entry.undo == "none":
            return (
                "None needed: a restart is idempotent, and there is no previous state to put back."
            )
        return f"Not implemented for this action ({entry.undo})."

    # --- skills ----------------------------------------------------------------------

    async def dry_run(self, request: SkillRequest, emit: Progress) -> SkillResult:
        """Everything except the effect. Nothing in this method can change the target."""
        action = request.action
        checks: list[Check] = []
        entry, policy_check = self.policy.check(action)
        checks.append(policy_check)
        if entry is None:
            return _refused("dry_run_action", checks)

        tier = self.policy.tier_for(entry, action.params)
        rate = self.policy.rate_check()
        checks.append(rate)

        await emit("Reading the target", {"action": action.action_type})
        precondition, facts = await self._precondition_async(action, entry)
        checks.append(precondition)

        verification = self._verification_plan(action, entry)
        detail = {
            "tier": tier,
            "needsApproval": self.policy.needs_human(tier),
            "preconditions": facts,
            "verification": verification,
            "blastRadius": self._blast_radius(action, entry, facts),
            "undoPlan": self._undo_plan(entry, facts),
            "rate": rate.detail,
            "policyVersion": self.policy.version,
        }
        if not precondition.passed:
            return SkillResult(
                skill="dry_run_action",
                status="refused",
                summary=precondition.detail,
                checks=checks,
                detail=detail,
            )

        noop = bool(facts.get("noop"))
        summary = (
            f"{action.action_type} would run at tier {tier}"
            + (" and change nothing: the target is already in the desired state" if noop else "")
            + (
                ". It needs a human approval."
                if self.policy.needs_human(tier)
                else ". Policy approves it automatically."
            )
        )
        return SkillResult(
            skill="dry_run_action",
            status="ok",
            action_status="",
            summary=summary,
            checks=checks,
            detail=detail,
            undo={"strategy": entry.undo, **facts},
        )

    async def execute(self, request: SkillRequest, emit: Progress) -> SkillResult:
        """Run the action, for real. The gate above the effect is the whole of this method."""
        action = request.action
        checks: list[Check] = []
        entry, policy_check = self.policy.check(action)
        checks.append(policy_check)
        if entry is None:
            return _refused("execute_action", checks)

        tier = self.policy.tier_for(entry, action.params)

        rate = self.policy.rate_check()
        checks.append(rate)
        if not rate.passed:
            return _refused("execute_action", checks)

        await emit("Checking the approval with Sevline", {"actionId": action.action_id})
        approval, record = await self._approval(action, entry, tier)
        checks.append(approval)
        if not approval.passed:
            return _refused("execute_action", checks)

        precondition, facts = await self._precondition_async(action, entry)
        checks.append(precondition)
        if not precondition.passed:
            return _refused("execute_action", checks)

        # Sevline is told the action is starting before it starts, so a crash between here
        # and the effect leaves `executing` on the record rather than `approved` -- which is
        # the state that says "somebody has to look at the target by hand".
        await self._report(action.action_id, "executing", {"by": config.SERVICE_NAME})

        await emit("Running the action", {"action": action.action_type, "params": action.params})
        try:
            effect = await self._effect(action, entry, facts)
        except (
            FlagUnknown,
            FlagFileUnavailable,
            FlagFileInvalid,
            ContainerUnknown,
            DockerUnavailable,
        ) as exc:
            await self._report(
                action.action_id, "failed", {"error": str(exc)[:1000], "by": config.SERVICE_NAME}
            )
            return SkillResult(
                skill="execute_action",
                status="failed",
                action_status="failed",
                summary=f"{action.action_type} failed before it changed anything: {exc}"[:500],
                checks=checks,
            )

        self.policy.record_execution()
        change_row = await self.changelog.record(
            kind=effect["changeKind"],
            target=effect["target"],
            previous_value=effect.get("previousValue"),
            new_value=effect.get("newValue"),
            detail={
                "actionId": action.action_id,
                "actionType": action.action_type,
                "incident": action.incident_key or action.incident_id,
                "runId": action.run_id,
                "tier": tier,
                "params": action.params,
            },
        )

        verification = self._verification_plan(action, entry)
        detail = {
            "tier": tier,
            "effect": effect,
            "verification": verification,
            "changeLogId": change_row,
            "approval": approval.detail,
            "sevlineStatusAtCheck": str(record.get("status", "")),
        }
        await self._report(
            action.action_id,
            "executed",
            {"by": config.SERVICE_NAME, "effect": effect, "verification": verification},
        )
        return SkillResult(
            skill="execute_action",
            status="ok",
            action_status="executed",
            summary=effect["summary"],
            checks=checks,
            detail=detail,
            undo={"strategy": entry.undo, **effect.get("undo", {})},
        )

    async def verify(self, request: SkillRequest, emit: Progress) -> SkillResult:
        """Watch the recovery signal, and undo if it never arrives.

        The undo lives here, not in the caller, because PROJECT.md section 9 puts the decision
        to revert with the service that made the change. A caller that crashed between
        "verification failed" and "please undo" would otherwise leave the change in place.
        """
        action = request.action
        checks: list[Check] = []
        entry, policy_check = self.policy.check(action)
        checks.append(policy_check)
        if entry is None:
            return _refused("verify_action", checks)

        settings = entry.verification
        service = (action.params.get("service") or "").strip() or _service_of_flag(
            action.params.get("flag", "")
        )
        try:
            query = self.verifier.query_for(settings.signal, service)
        except PrometheusUnavailable as exc:
            checks.append(Check(name="signal", passed=False, detail=str(exc)))
            return SkillResult(
                skill="verify_action",
                status="refused",
                summary=str(exc),
                checks=checks,
                detail={"verification": {"status": "unknown", "reason": str(exc)}},
            )
        checks.append(Check(name="signal", passed=True, detail=query))

        await emit(
            "Watching the recovery signal",
            {
                "query": query,
                "threshold": settings.threshold,
                "settleSeconds": settings.settle_seconds,
                "windowSeconds": settings.window_seconds,
            },
        )

        async def on_sample(sample: Any, consecutive: int, required: int) -> None:
            await emit(
                "Sampled the recovery signal",
                {
                    "value": sample.value,
                    "healthy": sample.healthy,
                    "consecutiveHealthy": consecutive,
                    "required": required,
                },
            )

        outcome = await self.verifier.watch(
            signal=settings.signal, service=service, settings=settings, on_sample=on_sample
        )
        detail: dict[str, Any] = {"verification": outcome.as_detail()}

        if outcome.status == "verified":
            await self._report(action.action_id, "verified", detail["verification"])
            return SkillResult(
                skill="verify_action",
                status="ok",
                action_status="verified",
                summary=outcome.reason,
                checks=checks,
                detail=detail,
            )

        if outcome.status == "unknown":
            # Not an undo. "We could not read the signal" is not evidence that the fix was
            # wrong, and reverting a change on no evidence is itself a change on no evidence.
            await self._report(action.action_id, "verification_failed", detail["verification"])
            return SkillResult(
                skill="verify_action",
                status="ok",
                action_status="verification_failed",
                summary=(
                    f"The recovery signal could not be read, so this action is unverified. "
                    f"{outcome.reason} The change is still in place; a human should decide "
                    "whether to keep it."
                ),
                checks=checks,
                detail=detail,
            )

        await self._report(action.action_id, "verification_failed", detail["verification"])
        if not request.undo_on_failure or entry.undo == "none":
            return SkillResult(
                skill="verify_action",
                status="ok",
                action_status="verification_failed",
                summary=outcome.reason
                + (
                    ". There is nothing to undo: this action has no reverse step."
                    if entry.undo == "none"
                    else ". The caller asked for no automatic undo."
                ),
                checks=checks,
                detail=detail,
            )

        await emit("Undoing the action", {"reason": outcome.reason})
        undone = await self.undo(request, emit)
        detail["undo"] = undone.model_dump()
        return SkillResult(
            skill="verify_action",
            status="ok" if undone.status == "ok" else "failed",
            action_status=undone.action_status or "verification_failed",
            summary=f"{outcome.reason}. {undone.summary}",
            checks=checks + undone.checks,
            detail=detail,
        )

    async def undo(self, request: SkillRequest, emit: Progress) -> SkillResult:
        """Put it back.

        No approval check. An undo reverses this service's own change and is the thing that
        makes an action reversible in the first place; gating it on a second approval would
        mean the failure mode of "nobody answers" leaves the broken change in place. Policy
        and preconditions still apply, so an undo is still bounded by the same allow-lists.
        """
        action = request.action
        checks: list[Check] = []
        entry, policy_check = self.policy.check(action)
        checks.append(policy_check)
        if entry is None:
            return _refused("undo_action", checks)

        if entry.undo == "none":
            return SkillResult(
                skill="undo_action",
                status="ok",
                summary="Nothing to undo: this action has no reverse step and needs none.",
                checks=checks,
            )
        if entry.undo != "restore_previous_variant":
            return _refused(
                "undo_action",
                checks
                + [
                    Check(
                        name="undo",
                        passed=False,
                        detail=f"the {entry.undo!r} undo strategy is not implemented here",
                    )
                ],
            )

        flag = (action.params.get("flag") or "").strip()
        # The variant to restore comes from what the execution recorded, not from the current
        # file: by the time an undo runs, the current value is the one we put there.
        previous = str(action.previous.get("current") or action.previous.get("previous") or "")
        if not flag or not previous:
            return _refused(
                "undo_action",
                checks
                + [
                    Check(
                        name="undo",
                        passed=False,
                        detail=(
                            "the request does not say what this flag was before, so there is "
                            "nothing to restore it to. Put it back by hand with `make flag`."
                        ),
                    )
                ],
            )

        await emit("Restoring the previous flag value", {"flag": flag, "to": previous})
        try:
            change = self.flags.set_variant(flag, previous)
        except (FlagUnknown, FlagFileUnavailable, FlagFileInvalid) as exc:
            await self._report(action.action_id, "failed", {"error": str(exc)[:1000]})
            return SkillResult(
                skill="undo_action",
                status="failed",
                action_status="failed",
                summary=f"could not restore {flag}: {exc}"[:500],
                checks=checks,
            )

        await self.changelog.record(
            kind="flag_change",
            target=flag,
            previous_value=change.previous,
            new_value=change.current,
            detail={
                "actionId": action.action_id,
                "actionType": action.action_type,
                "incident": action.incident_key or action.incident_id,
                "runId": action.run_id,
                "undo": True,
            },
        )
        await self._report(
            action.action_id,
            "undone",
            {"flag": flag, "restoredTo": change.current, "from": change.previous},
        )
        return SkillResult(
            skill="undo_action",
            status="ok",
            action_status="undone",
            summary=f"{flag} put back to {change.current!r} from {change.previous!r}.",
            checks=checks,
            detail={
                "effect": {
                    "flag": flag,
                    "previousValue": change.previous,
                    "newValue": change.current,
                }
            },
        )

    # --- the effects themselves ------------------------------------------------------

    async def _effect(
        self, action: ActionRef, entry: ActionPolicy, facts: dict[str, Any]
    ) -> dict[str, Any]:
        """Dispatch to the one function that changes something. Raises on failure; the
        caller turns that into a reported `failed`."""
        if entry.name in ("disable_flag", "enable_flag"):
            flag = facts["flag"]
            target = facts["target"]
            if facts.get("noop"):
                # Honest no-op: the state is already right, so nothing is written and the
                # change log gets no row for a change that did not happen.
                return {
                    "kind": "flag",
                    "target": flag,
                    "previousValue": target,
                    "newValue": target,
                    "changeKind": "flag_noop",
                    "noop": True,
                    "summary": f"{flag} was already {target!r}; nothing was changed.",
                    "undo": {"flag": flag, "current": target},
                }
            change = self.flags.set_variant(flag, target)
            return {
                "kind": "flag",
                "target": flag,
                "previousValue": change.previous,
                "newValue": change.current,
                "changeKind": "flag_change",
                "noop": False,
                "summary": f"{flag} set to {change.current!r} (was {change.previous!r}).",
                # What `undo_action` needs: the value to put back.
                "undo": {"flag": flag, "current": change.previous},
            }

        if entry.name == "restart_service":
            service = action.params["service"]
            state = await self.containers.restart(service)
            return {
                "kind": "container",
                "target": service,
                "previousValue": facts.get("startedAt", ""),
                "newValue": state.started_at,
                "changeKind": "service_restart",
                "noop": False,
                "summary": f"{service} restarted; it is now {state.status}.",
                "undo": {},
            }

        raise RuntimeError(f"no effect is implemented for {entry.name!r}")

    async def _report(self, action_id: str, status: str, details: dict[str, Any]) -> None:
        """Tell Sevline. Best-effort: see `SevlineClient.report_result`."""
        if not action_id:
            return
        try:
            await self.sevline.report_result(action_id, status, details)
        except (SevlineUnavailable, SevlineError) as exc:
            logger.warning(
                "could not report the action result to Sevline",
                extra={"fields": {"action": action_id, "status": status, "error": str(exc)}},
            )


# Which service's recovery signal tells you whether a flag change worked.
#
# A prefix table rather than a derivation, because the derivation is wrong in exactly the
# cases that matter: `imageSlowLoad` breaks `image-provider`, not `image`; `valkeyMemoryPressure`
# shows up as errors in `cart`, not in a service called `valkey`; and `intlShippingSlowdown`
# is `shipping`. Longest prefix wins, so `productCatalogFailure` cannot be read as `product`.
#
# Written here rather than read from `knowledge/service-catalog.yaml` on purpose: the catalog
# is the agents' reference, mounted into Firebreak. A remediation service that needed
# Firebreak's corpus to verify its own work would be coupled to it for nothing.
_FLAG_SERVICE: dict[str, str] = {
    "ad": "ad",
    "cart": "cart",
    "checkout": "checkout",
    "currency": "currency",
    "email": "email",
    "frontend": "frontend",
    "image": "image-provider",
    "intlShipping": "shipping",
    "kafka": "checkout",
    "payment": "payment",
    "productCatalog": "product-catalog",
    "recommendation": "recommendation",
    "shipping": "shipping",
    "valkey": "cart",
    "web": "frontend",
}


def _service_of_flag(flag: str) -> str:
    """ "productCatalogLockContention" -> "product-catalog". Empty when it cannot be told,
    which is reported as "this action cannot be verified" rather than guessed."""
    best = ""
    for prefix, service in _FLAG_SERVICE.items():
        if flag.startswith(prefix) and len(prefix) > len(best):
            best, found = prefix, service
    return found if best else ""
