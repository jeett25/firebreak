"""Build the OpenSearch request bodies. Pure functions: no HTTP, no clock.

Two things about this index will bite anyone who writes a query against it by hand, so they are
solved once, here, rather than in each tool:

1. **`text` versus `.keyword`.** Every string field is mapped as analysed `text` with a `.keyword`
   sub-field. An exact-match filter (`service == "payment"`) must use
   `resource.service.name.keyword` or it will also match `payment-something`; a full-text search
   must *not* use `.keyword` or it will only match a body that is identical character for character.

2. **Severity is a mess.** The real values in this index are `INFO`, `info`, `Information`, `WARN`,
   `warn`, `Warning`, `ERROR` and `error` -- eight spellings of three levels, because each
   service's logging library writes its own. Counted on 2026-12-23 over 14,695 documents: INFO
   5338, info 3395, Information 1162, error 1004, warn 621, ERROR 201, WARN 198, Warning 9. Worse,
   a sixth of the index carries no severity at all -- 2,708 documents at that moment, every one of
   them a `frontend-proxy` access log, and the figure only grows as the lab runs. So a level filter
   matches on `severity.number`, which follows the OTel convention (9=INFO, 13=WARN, 17=ERROR; only
   those three values occur here) and is spelling-proof, OR on the *analysed* `severity.text` for
   the documents that have text but no number. Matching the analysed field is what makes `ERROR`
   and `error` the same token.
"""

from typing import Any

# Floor severity number per level, OTel convention: TRACE 1-4, DEBUG 5-8, INFO 9-12, WARN 13-16,
# ERROR 17-20, FATAL 21+. `>= floor` therefore means "this level or worse".
LEVEL_FLOORS: dict[str, int] = {
    "trace": 1,
    "debug": 5,
    "info": 9,
    "warn": 13,
    "error": 17,
    "fatal": 21,
}

# The spellings each level is written as, lowercased because the analysed field lowercases too.
# Only used for documents that have `severity.text` but no `severity.number`.
_LEVEL_TOKENS: dict[str, tuple[str, ...]] = {
    "trace": ("trace", "verbose"),
    "debug": ("debug", "dbg"),
    "info": ("info", "information", "notice"),
    "warn": ("warn", "warning"),
    "error": ("error", "err", "severe"),
    "fatal": ("fatal", "critical", "crit", "emergency", "panic"),
}

# Full-text search goes across the body and the error-bearing attributes, because "connection
# refused" is as likely to be in `exception.message` as in `body`. Body is boosted: a match there
# is the log line itself, a match in a stack trace is weaker evidence.
SEARCH_FIELDS = (
    "body^3",
    "attributes.exception.message^2",
    "attributes.exception.type",
    "attributes.exception.stacktrace",
    "attributes.err.message^2",
    "attributes.err.type",
    "attributes.err.stack",
)

# The only fields pulled back from `_source`. Everything else -- 30-odd `host.cpu.*` resource
# attributes, the process command line, the telemetry SDK version -- is noise that would travel
# over the wire and then be thrown away. Asking for less is cheaper than dropping it after it lands.
SOURCE_FIELDS = (
    "@timestamp",
    "body",
    "severity.text",
    "severity.number",
    "traceId",
    "spanId",
    "attributes.trace_id",
    "attributes.span_id",
    "attributes.exception.type",
    "attributes.exception.message",
    "attributes.err.type",
    "attributes.err.message",
    "attributes.http.request.method",
    "attributes.http.response.status_code",
    "attributes.rpc.grpc.status_code",
    "attributes.url.path",
    "resource.service.name",
    "resource.service.namespace",
    "instrumentationScope.name",
)

SERVICE_FIELD = "resource.service.name.keyword"
TIMESTAMP_FIELD = "@timestamp"


def level_clause(level: str) -> dict[str, Any]:
    """Match documents at `level` or worse. See the module docstring for why this is two clauses."""
    floor = LEVEL_FLOORS[level]
    tokens = [
        token
        for name, floor_of in LEVEL_FLOORS.items()
        if floor_of >= floor
        for token in _LEVEL_TOKENS[name]
    ]
    return {
        "bool": {
            "should": [
                {"range": {"severity.number": {"gte": floor}}},
                {"terms": {"severity.text": tokens}},
            ],
            "minimum_should_match": 1,
        }
    }


def time_clause(start_ms: int, end_ms: int) -> dict[str, Any]:
    """Epoch milliseconds, stated explicitly. An ISO string here is read with the index's own
    date format and an unexpected offset silently moves the window by hours."""
    return {"range": {TIMESTAMP_FIELD: {"gte": start_ms, "lte": end_ms, "format": "epoch_millis"}}}


def build_filters(
    *,
    start_ms: int,
    end_ms: int,
    service: str | None = None,
    level: str | None = None,
    text: str | None = None,
    trace_id: str | None = None,
) -> list[dict[str, Any]]:
    """The filter list every tool shares, so they can never disagree about what a window means."""
    filters: list[dict[str, Any]] = [time_clause(start_ms, end_ms)]
    if service:
        filters.append({"term": {SERVICE_FIELD: service}})
    if level:
        filters.append(level_clause(level))
    if trace_id:
        # The collector writes the trace id in two places depending on the instrumentation.
        filters.append(
            {
                "bool": {
                    "should": [
                        {"term": {"traceId.keyword": trace_id}},
                        {"term": {"attributes.trace_id.keyword": trace_id}},
                    ],
                    "minimum_should_match": 1,
                }
            }
        )
    if text:
        filters.append(
            {
                "simple_query_string": {
                    "query": text,
                    "fields": list(SEARCH_FIELDS),
                    "default_operator": "and",
                }
            }
        )
    return filters


def search_body(filters: list[dict[str, Any]], *, size: int) -> dict[str, Any]:
    """Newest first: an incident is investigated backwards from the symptom."""
    return {
        "size": size,
        "query": {"bool": {"filter": filters}},
        "sort": [{TIMESTAMP_FIELD: "desc"}],
        "_source": {"includes": list(SOURCE_FIELDS)},
        "track_total_hits": True,
    }


def services_body(filters: list[dict[str, Any]], *, size: int) -> dict[str, Any]:
    """One aggregation, no hits: per service, how many lines and how many of them were bad.

    `size: 0` is the whole point -- this answers "who is logging and who is angry" for the entire
    window without transferring a single document.
    """
    return {
        "size": 0,
        "query": {"bool": {"filter": filters}},
        "track_total_hits": True,
        "aggs": {
            "services": {
                "terms": {"field": SERVICE_FIELD, "size": size, "order": {"_count": "desc"}},
                "aggs": {
                    "errors": {"filter": level_clause("error")},
                    "warnings": {"filter": level_clause("warn")},
                    "unleveled": {
                        "filter": {
                            "bool": {
                                "must_not": [
                                    {"exists": {"field": "severity.number"}},
                                    {"exists": {"field": "severity.text"}},
                                ]
                            }
                        }
                    },
                    "last_seen": {"max": {"field": TIMESTAMP_FIELD}},
                },
            }
        },
    }


def volume_body(
    filters: list[dict[str, Any]], *, interval_ms: int, top_services: int
) -> dict[str, Any]:
    """A fixed-interval histogram plus the services contributing to it.

    `min_doc_count: 0` keeps the empty buckets, because "it was zero until 14:03" is the single
    most useful thing a log count can say and dropping the zeros destroys it.
    """
    return {
        "size": 0,
        "query": {"bool": {"filter": filters}},
        "track_total_hits": True,
        "aggs": {
            "over_time": {
                "date_histogram": {
                    "field": TIMESTAMP_FIELD,
                    "fixed_interval": f"{interval_ms}ms",
                    "min_doc_count": 0,
                }
            },
            "by_service": {
                "terms": {"field": SERVICE_FIELD, "size": top_services, "order": {"_count": "desc"}}
            },
        },
    }
