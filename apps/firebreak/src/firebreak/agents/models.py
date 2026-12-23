"""Model routing, rate limiting and cost accounting.

Three things that have to live together, because each only makes sense given the others.

*Routing* is two names in the environment, never a hardcoded model: `COMMANDER_MODEL` plans
and synthesises, `SPECIALIST_MODEL` does the tool work. The defaults are Groq's two
production text models.

*Rate limiting* is a semaphore and a retry. Groq's developer plan documents 10 requests a
minute, and a run with three agents will exceed that in its first few seconds, so requests
are serialised and 429s are backed off rather than surfaced as a failed investigation.

*Cost accounting* is why every call goes through `Meter.call()` instead of touching the
client. Tokens come back on the response, the price table turns them into dollars, and the
row lands in `cost_events` before the caller sees the answer -- so a run that dies halfway
has still accounted for what it spent. The cap is checked on the way *in*: a run that has
already spent its budget does not make the call at all.
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage
from pydantic import BaseModel

from firebreak import config
from firebreak.db import repo

logger = logging.getLogger(__name__)


class BudgetExceeded(RuntimeError):
    """The run has spent its cost cap or passed its deadline. The graph catches this and
    escalates with whatever it has, which is the whole point of having a cap."""


class ModelUnavailable(RuntimeError):
    """No provider key, or the provider refused every retry."""


def build_chat_model(model: str, *, temperature: float | None = None) -> BaseChatModel:
    """One chat client for one model name. The provider is chosen by env, never by caller."""
    provider = config.LLM_PROVIDER.lower()
    if provider != "groq":
        raise ModelUnavailable(
            f"LLM_PROVIDER={provider!r} is not wired. Session 6 ships the Groq provider; "
            "add the integration and a branch here to use another."
        )
    if not config.GROQ_API_KEY:
        raise ModelUnavailable(
            "GROQ_API_KEY is not set, so no agent can run. Add it to infra/.env and restart."
        )
    from langchain_groq import ChatGroq

    return ChatGroq(
        model=model,
        api_key=config.GROQ_API_KEY,  # type: ignore[arg-type]
        temperature=config.LLM_TEMPERATURE if temperature is None else temperature,
        timeout=config.LLM_TIMEOUT_SECONDS,
        # Retries are handled in Meter.call so that a 429 is logged, counted and backed off
        # with the run's deadline in view; the client's own retry knows none of that.
        max_retries=0,
    )


def usd_for(model: str, tokens_in: int, tokens_out: int) -> float:
    price_in, price_out = config.LLM_PRICES.get(model, (0.0, 0.0))
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def _usage(message: BaseMessage) -> tuple[int, int]:
    """Tokens from whichever field this provider filled in."""
    usage = getattr(message, "usage_metadata", None) or {}
    if usage:
        return int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
    meta = getattr(message, "response_metadata", {}) or {}
    raw = meta.get("token_usage") or meta.get("usage") or {}
    return int(raw.get("prompt_tokens", 0)), int(raw.get("completion_tokens", 0))


def _is_rate_limit(exc: Exception) -> bool:
    text = str(exc).lower()
    return "429" in text or "rate limit" in text or "rate_limit" in text


# Groq's 429 body states the wait exactly: "Please try again in 3.27s". Honouring it beats
# guessing, because the limit is tokens per minute rather than requests -- the window slides,
# so a doubling backoff either waits far too long or retries far too early, and both waste a
# run's deadline. Measured against the free tier's 8,000 TPM, this is the difference between
# a specialist finishing and a specialist exhausting its retries.
_RETRY_AFTER = re.compile(r"try again in ([0-9.]+)\s*s", re.IGNORECASE)


def _requested_wait(exc: Exception) -> float | None:
    """How long the provider asked us to wait, if it said."""
    after = getattr(getattr(exc, "response", None), "headers", {}) or {}
    header = after.get("retry-after") or after.get("Retry-After")
    if header:
        try:
            return float(header)
        except (TypeError, ValueError):
            pass
    found = _RETRY_AFTER.search(str(exc))
    if found:
        try:
            return float(found.group(1))
        except ValueError:
            return None
    return None


def _is_retryable(exc: Exception) -> bool:
    if _is_rate_limit(exc):
        return True
    text = str(exc).lower()
    return any(
        marker in text
        for marker in ("timeout", "timed out", "connection", "502", "503", "504", "overloaded")
    )


# Process-wide, not per run. The provider counts tokens per *organisation*, so a per-run
# semaphore lets N concurrent runs make N concurrent requests and the limit is shared anyway.
# Seen for real: three runs started by three alerts drove the stated retry delay to 60s and
# starved two specialists out of their retries entirely.
#
# Created lazily because a semaphore binds to the running loop, and this module is imported
# before uvicorn starts one.
_REQUEST_GATE: asyncio.Semaphore | None = None


def request_gate() -> asyncio.Semaphore:
    global _REQUEST_GATE
    if _REQUEST_GATE is None:
        _REQUEST_GATE = asyncio.Semaphore(config.LLM_MAX_CONCURRENCY)
    return _REQUEST_GATE


@dataclass
class Spend:
    tokens_in: int = 0
    tokens_out: int = 0
    usd: float = 0.0
    calls: int = 0


@dataclass
class Meter:
    """Everything one run is allowed to spend, and what it has spent.

    Held by the graph and passed to each agent, so the cap is per run rather than per agent
    -- a specialist that burns the budget stops the Commander too, which is correct: the
    money is the run's, not the agent's.
    """

    run_id: str
    budget: config.Budget = field(default_factory=config.Budget)
    started_monotonic: float = field(default_factory=time.monotonic)
    spend: Spend = field(default_factory=Spend)

    @property
    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.started_monotonic

    @property
    def remaining_usd(self) -> float:
        return max(0.0, self.budget.cost_cap_usd - self.spend.usd)

    def check(self) -> None:
        """Raise if this run may not spend any more. Called before every model call."""
        if self.spend.usd >= self.budget.cost_cap_usd:
            raise BudgetExceeded(
                f"run cost cap reached: ${self.spend.usd:.4f} of ${self.budget.cost_cap_usd:.2f}"
            )
        if self.elapsed_seconds >= self.budget.deadline_seconds:
            raise BudgetExceeded(
                f"run deadline reached: {self.elapsed_seconds:.0f}s of "
                f"{self.budget.deadline_seconds:.0f}s"
            )

    def snapshot(self) -> dict[str, Any]:
        """The cost meter's event payload, in the keys the UI already reads."""
        return {
            "tokensIn": self.spend.tokens_in,
            "tokensOut": self.spend.tokens_out,
            "usd": round(self.spend.usd, 4),
            "wallMs": int(self.elapsed_seconds * 1000),
            "capUsd": self.budget.cost_cap_usd,
            "llmCalls": self.spend.calls,
        }

    async def call(
        self,
        model: Any,
        messages: list[BaseMessage] | Any,
        *,
        agent: str,
        phase: str,
        model_name: str,
    ) -> Any:
        """Invoke a chat model, with the budget checked, the 429s absorbed and the cost
        recorded. Returns whatever the runnable returns, so this wraps a structured-output
        chain as happily as a raw model."""
        self.check()
        delay = 2.0
        last: Exception | None = None
        for attempt in range(config.LLM_MAX_RETRIES + 1):
            started = time.monotonic()
            try:
                async with request_gate():
                    result = await model.ainvoke(messages)
            except Exception as exc:  # noqa: BLE001 - classified immediately below
                last = exc
                if not _is_retryable(exc) or attempt == config.LLM_MAX_RETRIES:
                    break
                # The provider's own number when it gave one, a doubling fallback when it
                # did not. Either way jittered, so three specialists backing off together do
                # not all return at the same instant and trip the limit again. A small floor
                # is added to the provider's figure because its window is still closing as it
                # answers.
                asked = _requested_wait(exc)
                base = (asked + 0.5) if asked is not None else min(delay * (2**attempt), 30.0)
                wait = min(base, 60.0) * (0.85 + random.random() * 0.4)
                if self.elapsed_seconds + wait >= self.budget.deadline_seconds:
                    raise BudgetExceeded(
                        f"deadline would pass while waiting out a {type(exc).__name__}"
                    ) from exc
                logger.warning(
                    "model call retrying",
                    extra={
                        "fields": {
                            "run_id": self.run_id,
                            "agent": agent,
                            "attempt": attempt + 1,
                            "wait_s": round(wait, 1),
                            "rate_limited": _is_rate_limit(exc),
                            "err": str(exc)[:300],
                        }
                    },
                )
                await asyncio.sleep(wait)
                continue

            latency_ms = int((time.monotonic() - started) * 1000)
            await self._record(
                result, agent=agent, phase=phase, model_name=model_name, latency_ms=latency_ms
            )
            return result

        raise ModelUnavailable(
            f"{model_name} failed after {config.LLM_MAX_RETRIES + 1} attempts: {last}"
        ) from last

    async def _record(
        self, result: Any, *, agent: str, phase: str, model_name: str, latency_ms: int
    ) -> None:
        # A structured-output chain returns the parsed object, which carries no usage. That
        # is why `call_structured` asks for `include_raw=True`: the raw message comes back
        # beside the parsed value and the tokens can be read off it. When usage is nowhere to
        # be found the call is still counted -- a run that reports fewer calls than it made is
        # worse than one that reports $0 for one of them.
        message: BaseMessage | None = None
        if isinstance(result, BaseMessage):
            message = result
        elif isinstance(result, dict) and isinstance(result.get("raw"), BaseMessage):
            message = result["raw"]
        tokens_in, tokens_out = _usage(message) if message is not None else (0, 0)
        usd = usd_for(model_name, tokens_in, tokens_out)
        self.spend.tokens_in += tokens_in
        self.spend.tokens_out += tokens_out
        self.spend.usd += usd
        self.spend.calls += 1
        try:
            await repo.record_cost(
                run_id=self.run_id,
                agent=agent,
                model=model_name,
                phase=phase,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                usd=usd,
                latency_ms=latency_ms,
            )
        except Exception:
            # Accounting must never fail an investigation.
            logger.exception("could not record cost", extra={"fields": {"run_id": self.run_id}})


async def call_structured[T: BaseModel](
    meter: Meter,
    model: BaseChatModel,
    schema: type[T],
    messages: list[BaseMessage],
    *,
    agent: str,
    phase: str,
    model_name: str,
) -> T:
    """One schema-constrained call, metered, with one repair attempt.

    `method="json_schema"` is Groq's constrained decoding: the tokens are restricted to the
    schema as they are generated, so a malformed answer is close to impossible. Close, not
    impossible -- `include_raw=True` means a parse failure arrives as data rather than an
    exception, and the one retry below re-asks with the validation error quoted back. Asking
    twice is cheaper than losing a specialist's whole report to a stray comma.
    """
    structured = model.with_structured_output(schema, method="json_schema", include_raw=True)
    result = await meter.call(structured, messages, agent=agent, phase=phase, model_name=model_name)
    parsed = result.get("parsed") if isinstance(result, dict) else result
    if isinstance(parsed, schema):
        return parsed

    error = (result or {}).get("parsing_error") if isinstance(result, dict) else None
    logger.warning(
        "structured output did not parse; asking once more",
        extra={"fields": {"run_id": meter.run_id, "agent": agent, "err": str(error)[:300]}},
    )
    repair = [
        *messages,
        HumanMessage(
            content=(
                "Your previous answer did not match the required schema. The error was:\n"
                f"{error}\n\nAnswer again, as JSON matching the schema exactly. Do not "
                "explain."
            )
        ),
    ]
    result = await meter.call(
        structured, repair, agent=agent, phase=f"{phase}:repair", model_name=model_name
    )
    parsed = result.get("parsed") if isinstance(result, dict) else result
    if isinstance(parsed, schema):
        return parsed
    raise ModelUnavailable(
        f"{model_name} could not produce a valid {schema.__name__} in two attempts"
    )
