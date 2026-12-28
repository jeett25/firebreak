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


def split_provider(model: str) -> tuple[str, str]:
    """`"google:gemini-3.5-flash-lite"` -> `("google", "gemini-3.5-flash-lite")`.

    An unqualified name belongs to `LLM_PROVIDER`, so every existing setting keeps working.
    The prefix exists so one fallback chain can cross providers: Groq's limits are per
    organization, so when its day is spent, every Groq model in the chain is spent too.
    """
    provider, separator, bare = model.partition(":")
    if not separator:
        return config.LLM_PROVIDER.lower(), model
    return provider.strip().lower(), bare.strip()


def build_chat_model(model: str, *, temperature: float | None = None) -> BaseChatModel:
    """One chat client for one model name, which may carry a `provider:` prefix."""
    provider, bare = split_provider(model)
    chosen_temperature = config.LLM_TEMPERATURE if temperature is None else temperature

    if provider == "groq":
        if not config.GROQ_API_KEY:
            raise ModelUnavailable(
                "GROQ_API_KEY is not set, so no agent can run. Add it to infra/.env and restart."
            )
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=bare,
            api_key=config.GROQ_API_KEY,  # type: ignore[arg-type]
            temperature=chosen_temperature,
            timeout=config.LLM_TIMEOUT_SECONDS,
            # Retries are handled in Meter.call so that a 429 is logged, counted and backed off
            # with the run's deadline in view; the client's own retry knows none of that.
            max_retries=0,
        )

    if provider == "google":
        if not config.GOOGLE_API_KEY:
            raise ModelUnavailable(
                f"{model!r} needs GOOGLE_API_KEY, which is not set. Add it to infra/.env and "
                "restart, or take google: entries out of LLM_FALLBACK_MODELS."
            )
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=bare,
            google_api_key=config.GOOGLE_API_KEY,  # type: ignore[arg-type]
            temperature=chosen_temperature,
            timeout=config.LLM_TIMEOUT_SECONDS,
            max_retries=0,
        )

    raise ModelUnavailable(
        f"provider {provider!r} (from {model!r}) is not wired. Known: groq, google."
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


# The two 429s read almost identically and mean opposite things. "tokens per minute" is a
# sliding window: wait the few seconds the provider names and the call succeeds. "tokens per
# day" is a wall: no wait inside a run's deadline will clear it, and retrying until the
# retries run out is how a whole day's budget gets spent on backoff. They have to be told
# apart before anything sensible can be done about either.
# `per_day` and `PerDay` as well as "per day", because Google names the exhausted quota
# metric rather than describing it in words (`limit: 50 PerDay`).
#
# The word boundaries are spelled \\b deliberately. They were once written as a plain
# escape, which put real backspace characters in the pattern, and the tpd|rpd alternative
# then matched nothing at all: a 429 naming only "TPD" read as a per-minute limit and was
# retried until the retries ran out.
_PER_DAY = re.compile(r"per[\s_-]?day|\b(tpd|rpd)\b", re.IGNORECASE)


def _is_daily_limit(exc: Exception) -> bool:
    return _is_rate_limit(exc) and bool(_PER_DAY.search(str(exc)))


# --- which models still have budget -------------------------------------------------------
#
# Process-wide, like the request gate, because the allowance belongs to the organisation and
# not to a run. A model marked spent here is skipped by every run until its cooldown passes.
_SPENT: dict[str, float] = {}


def mark_spent(model: str, seconds: float) -> None:
    until = time.monotonic() + max(seconds, 1.0)
    _SPENT[model] = max(_SPENT.get(model, 0.0), until)
    logger.warning(
        "model marked spent",
        extra={"fields": {"model": model, "for_s": round(seconds), "reason": "daily limit"}},
    )


def is_spent(model: str) -> bool:
    until = _SPENT.get(model)
    if until is None:
        return False
    if time.monotonic() >= until:
        del _SPENT[model]
        return False
    return True


def spent_models() -> dict[str, int]:
    """What is currently marked spent, and for how many more seconds. For `/health`."""
    now = time.monotonic()
    return {model: int(until - now) for model, until in _SPENT.items() if until > now}


def fallback_chain(primary: str) -> list[str]:
    """The models to try for this role, in order, without repeats."""
    chain = [primary, *config.LLM_FALLBACK_MODELS]
    seen: list[str] = []
    for name in chain:
        if name and name not in seen:
            seen.append(name)
    return seen


def next_available(current: str) -> str | None:
    """The next model in the chain that is not spent, or None if they all are."""
    chain = fallback_chain(current)
    try:
        start = chain.index(current) + 1
    except ValueError:
        start = 0
    for name in chain[start:]:
        if not is_spent(name):
            return name
    return None


# Groq's 429 body states the wait exactly: "Please try again in 3.27s". Honouring it beats
# guessing, because the limit is tokens per minute rather than requests -- the window slides,
# so a doubling backoff either waits far too long or retries far too early, and both waste a
# run's deadline. Measured against the free tier's 8,000 TPM, this is the difference between
# a specialist finishing and a specialist exhausting its retries.
# Two shapes, because the provider uses both: "try again in 3.27s" for a per-minute window
# and "try again in 11m21.696s" for a per-day one. Only the first was parsed until a day's
# budget ran out and every wait silently fell back to the doubling guess instead.
_RETRY_AFTER = re.compile(r"try again in (?:([0-9]+)m)?([0-9.]+)\s*s", re.IGNORECASE)
# Google puts the wait in a structured field instead of a sentence:
# `retry_delay { seconds: 27 }` in the gRPC error, `"retryDelay": "27s"` over REST.
_RETRY_DELAY = re.compile(r"retry[_ ]?delay\D{0,20}?([0-9.]+)", re.IGNORECASE)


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
            minutes = float(found.group(1) or 0)
            return minutes * 60 + float(found.group(2))
        except ValueError:
            return None
    delay = _RETRY_DELAY.search(str(exc))
    if delay:
        try:
            return float(delay.group(1))
        except ValueError:
            return None
    return None


# Separate from a rate limit: the allowance is fine, the model is busy. Google returns this a
# lot on popular models, and it is the one failure a different model fixes immediately.
# How many times one call may change model before giving up. Two providers and four models is
# the configured chain; without a bound, a chain where every model is busy would walk it forever.
_MAX_MODEL_SWITCHES = 4

_OVERLOADED = re.compile(
    r"\b(503|unavailable|overloaded|high demand|try again later)\b", re.IGNORECASE
)


def _is_overloaded(exc: Exception) -> bool:
    return not _is_rate_limit(exc) and bool(_OVERLOADED.search(str(exc)))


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


class TokenPacer:
    """Keep the process under a tokens-per-minute ceiling.

    The request gate serialises calls; it does not slow them down. A serialised run still
    pushes four specialist prompts of ~3,000 tokens through an 8,000-per-minute ceiling inside
    one minute, and the provider answers 429 to the ones that do not fit. Retrying is the
    wrong cure: the window is a *rate*, so the only thing that helps is not asking yet.

    A sliding sixty-second window of what has been spent. Before a call, the estimated size is
    reserved; if the reservation does not fit, the pacer sleeps until the oldest spend ages out
    and looks again. Once the provider reports the real token count, the reservation is
    corrected, so one bad estimate cannot poison the window.

    Off unless `LLM_TPM_BUDGET` is set, because a paid tier should not pay this latency.
    """

    WINDOW = 60.0

    def __init__(self, budget: int) -> None:
        self.budget = budget
        self._spent: list[list[float]] = []  # [[at, tokens], ...]
        self._lock = asyncio.Lock()

    def _used(self, now: float) -> int:
        cutoff = now - self.WINDOW
        self._spent = [entry for entry in self._spent if entry[0] > cutoff]
        return int(sum(entry[1] for entry in self._spent))

    async def reserve(self, estimate: int) -> list[float] | None:
        """Wait until `estimate` tokens fit, then book them. Returns the booking."""
        if self.budget <= 0:
            return None
        async with self._lock:
            while True:
                now = time.monotonic()
                used = self._used(now)
                # A single request larger than the whole budget can never fit. Let it through
                # and let the provider refuse it, rather than sleeping forever.
                if used + estimate <= self.budget or not self._spent:
                    entry = [now, float(estimate)]
                    self._spent.append(entry)
                    return entry
                wait = max(0.1, self._spent[0][0] + self.WINDOW - now)
                logger.info(
                    "pacing for the token budget",
                    extra={
                        "fields": {
                            "wait_s": round(wait, 1),
                            "used": used,
                            "estimate": estimate,
                            "budget": self.budget,
                        }
                    },
                )
                await asyncio.sleep(wait)

    def settle(self, booking: list[float] | None, actual: int) -> None:
        """Replace an estimate with what the call really cost."""
        if booking is not None and actual > 0:
            booking[1] = float(actual)


_PACER: TokenPacer | None = None


def token_pacer() -> TokenPacer:
    global _PACER
    if _PACER is None:
        _PACER = TokenPacer(config.LLM_TPM_BUDGET)
    return _PACER


def estimate_tokens(messages: Any, *, reply: int = 1024) -> int:
    """A deliberately rough size for a request, before it is sent.

    Four characters to the token is the usual rule of thumb and is close enough: the pacer
    corrects itself from the provider's own count as soon as the call returns, so the estimate
    only has to be the right order of magnitude. It is biased high -- an underestimate causes
    the 429 this exists to prevent, an overestimate costs a little latency.
    """
    try:
        text = "".join(
            str(getattr(message, "content", message) or "")
            for message in (messages if isinstance(messages, list) else [messages])
        )
    except TypeError:
        text = str(messages)
    return len(text) // 4 + reply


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
        rebuild: Any = None,
    ) -> Any:
        """Invoke a chat model, with the budget checked, the 429s absorbed and the cost
        recorded. Returns whatever the runnable returns, so this wraps a structured-output
        chain as happily as a raw model.

        `rebuild(name)` returns an equivalent runnable on another model. Given one, a model
        that has spent its *daily* allowance is abandoned rather than retried: the chain in
        `LLM_FALLBACK_MODELS` is walked until a model with budget is found. Without one the
        behaviour is exactly as before, which is why every caller does not have to care.
        """
        self.check()
        delay = 2.0
        last: Exception | None = None
        pacer = token_pacer()
        estimate = estimate_tokens(messages)

        # A model already known to be spent is skipped before the first call, not after a
        # 429: the point of remembering is to not pay for the lesson twice.
        if rebuild is not None and is_spent(model_name):
            moved = next_available(model_name)
            if moved:
                logger.warning(
                    "starting on a fallback model",
                    extra={
                        "fields": {
                            "run_id": self.run_id,
                            "agent": agent,
                            "from": model_name,
                            "to": moved,
                        }
                    },
                )
                model, model_name = rebuild(moved), moved

        # A while loop rather than `for attempt in range(...)`, because moving to another
        # model resets the attempt count: the new model deserves its own retries, and with a
        # `for` the reset silently did nothing and the loop fell straight out without ever
        # calling the model it had just switched to. `switches` bounds the whole thing, so a
        # chain of overloaded models cannot spin.
        attempt = 0
        switches = 0
        while attempt <= config.LLM_MAX_RETRIES:
            started = time.monotonic()
            booking = await pacer.reserve(estimate)
            try:
                async with request_gate():
                    result = await model.ainvoke(messages)
            except Exception as exc:  # noqa: BLE001 - classified immediately below
                last = exc

                # A per-day limit is not something to wait out. Mark the model spent for as
                # long as the provider says, then move the rest of this call -- and every
                # later call in the process -- onto the next model with budget.
                if _is_daily_limit(exc):
                    asked = _requested_wait(exc)
                    mark_spent(
                        model_name,
                        asked if asked is not None else config.LLM_SPENT_COOLDOWN_SECONDS,
                    )
                    moved = next_available(model_name) if rebuild is not None else None
                    if moved:
                        logger.warning(
                            "failing over to another model",
                            extra={
                                "fields": {
                                    "run_id": self.run_id,
                                    "agent": agent,
                                    "from": model_name,
                                    "to": moved,
                                    "attempt": attempt + 1,
                                }
                            },
                        )
                        model, model_name = rebuild(moved), moved
                        switches += 1
                        if switches > _MAX_MODEL_SWITCHES:
                            break
                        continue  # straight to the new model, with no backoff to serve
                    # Nothing left to fall back to. Stop now rather than backing off into
                    # a wall: the provider has said the allowance is gone for the day, and
                    # six more waits of up to a minute each spend the run's deadline to
                    # learn what it already said. The escalation then says the quota ran
                    # out, promptly, which is the useful answer.
                    break

                # A model that keeps answering "overloaded" is not going to stop because it
                # was asked a fourth time. Retrying is the right first move -- the spikes
                # really are usually brief -- but once the retries are gone, moving to
                # another model is a better answer than failing the run. The model is not
                # marked spent: it has budget, it is just busy, so later calls may use it.
                if (
                    _is_overloaded(exc)
                    and attempt == config.LLM_MAX_RETRIES
                    and switches < _MAX_MODEL_SWITCHES
                ):
                    moved = next_available(model_name) if rebuild is not None else None
                    if moved:
                        logger.warning(
                            "model overloaded, moving to another",
                            extra={
                                "fields": {
                                    "run_id": self.run_id,
                                    "agent": agent,
                                    "from": model_name,
                                    "to": moved,
                                }
                            },
                        )
                        model, model_name = rebuild(moved), moved
                        attempt = 0
                        switches += 1
                        continue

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
                attempt += 1
                continue

            latency_ms = int((time.monotonic() - started) * 1000)
            spent_before = self.spend.tokens_in + self.spend.tokens_out
            await self._record(
                result, agent=agent, phase=phase, model_name=model_name, latency_ms=latency_ms
            )
            pacer.settle(booking, self.spend.tokens_in + self.spend.tokens_out - spent_before)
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

    def compose(name: str) -> Any:
        """The same chain on another model, for failover. Composed the same way as below, so
        a fallback model is constrained by the identical schema."""
        return build_chat_model(name).with_structured_output(
            schema, method="json_schema", include_raw=True
        )

    structured = model.with_structured_output(schema, method="json_schema", include_raw=True)
    result = await meter.call(
        structured,
        messages,
        agent=agent,
        phase=phase,
        model_name=model_name,
        rebuild=compose,
    )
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
        structured,
        repair,
        agent=agent,
        phase=f"{phase}:repair",
        model_name=model_name,
        rebuild=compose,
    )
    parsed = result.get("parsed") if isinstance(result, dict) else result
    if isinstance(parsed, schema):
        return parsed
    raise ModelUnavailable(
        f"{model_name} could not produce a valid {schema.__name__} in two attempts"
    )
