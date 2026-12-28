"""Turning an Alertmanager webhook into the facts a run is opened from.

Everything downstream keys off the grouping decision: one outage has to become one incident,
or a single fault opens an investigation per alert rule and each one pays for its own model
calls. Sevline's unique index is on this value too, so getting it wrong is not recoverable
by retrying.
"""

from __future__ import annotations

from firebreak.intake.alerts import (
    AlertmanagerWebhook,
    affected_services,
    fingerprint_for_incident,
    grouping_key,
    incident_title,
    summarise,
    worst_severity,
)


def alert(name="ServiceHighErrorRate", service="payment", severity="critical", status="firing"):
    return {
        "status": status,
        "labels": {"alertname": name, "service_name": service, "severity": severity},
        "annotations": {"summary": f"{service} {name}"},
    }


def webhook(alerts, **kwargs):
    return AlertmanagerWebhook.model_validate({"alerts": alerts, **kwargs})


class TestGrouping:
    def test_alertmanagers_own_group_key_wins(self):
        # It already encodes the route's grouping rules, which beats anything invented here.
        payload = webhook([alert()], groupKey='{}:{alertname="X", service_name="payment"}')
        assert grouping_key(payload) == '{}:{alertname="X", service_name="payment"}'

    def test_without_one_the_key_is_built_from_the_alert(self):
        # An alert posted by hand or by the eval runner still groups the way the real thing
        # would, which is the whole reason `make alert` is a usable substitute.
        key = grouping_key(webhook([alert()]))
        assert "ServiceHighErrorRate" in key and "payment" in key

    def test_an_empty_payload_does_not_explode(self):
        assert grouping_key(webhook([])) == "ungrouped"

    def test_the_fingerprint_is_the_group_key_and_fits_sevlines_column(self):
        payload = webhook([alert()], groupKey="x" * 500)
        assert fingerprint_for_incident(payload) == "x" * 200


class TestSeverity:
    def test_the_worst_firing_severity_wins(self):
        payload = webhook([alert(severity="warning"), alert(service="cart", severity="critical")])
        assert worst_severity(payload.alerts) == "SEV1"

    def test_resolved_alerts_do_not_set_the_severity_while_something_is_firing(self):
        payload = webhook(
            [
                alert(severity="critical", status="resolved"),
                alert(service="cart", severity="warning", status="firing"),
            ]
        )
        assert worst_severity(payload.alerts) == "SEV2"

    def test_an_unknown_severity_label_falls_back_rather_than_failing(self):
        assert worst_severity(webhook([alert(severity="spicy")]).alerts) == "SEV3"


class TestServicesAndTitle:
    def test_services_are_worst_first_and_deduplicated(self):
        payload = webhook(
            [
                alert(service="checkout", severity="warning"),
                alert(service="payment", severity="critical"),
                alert(service="payment", severity="critical"),
            ]
        )
        assert affected_services(payload.alerts) == ["payment", "checkout"]

    def test_services_are_capped_at_the_eight_sevline_accepts(self):
        payload = webhook([alert(service=f"svc-{i}") for i in range(12)])
        assert len(affected_services(payload.alerts)) == 8

    def test_an_alert_with_no_service_still_names_something(self):
        payload = AlertmanagerWebhook.model_validate(
            {"alerts": [{"status": "firing", "labels": {"alertname": "Up"}}]}
        )
        assert affected_services(payload.alerts) == ["unknown"]

    def test_the_title_counts_the_others_rather_than_listing_them(self):
        payload = webhook([alert(), alert(service="checkout"), alert(service="frontend")])
        assert incident_title(payload.alerts) == "ServiceHighErrorRate on payment (+2 more)"

    def test_the_title_fits_sevlines_five_to_120_characters(self):
        short = AlertmanagerWebhook.model_validate(
            {"alerts": [{"status": "firing", "labels": {"alertname": "Up"}}]}
        )
        assert 5 <= len(incident_title(short.alerts)) <= 120
        long = webhook([alert(name="A" * 200)])
        assert len(incident_title(long.alerts)) <= 120


class TestSummarise:
    def test_it_counts_firing_and_resolved_separately(self):
        # The consumer decides whether a payload is "an outage ended" from these two numbers,
        # so they have to be counted and not inferred from `status`.
        payload = webhook(
            [alert(status="resolved"), alert(service="cart", status="firing")],
            status="firing",
        )
        facts = summarise(payload)
        assert facts["firing"] == 1
        assert facts["resolved"] == 1

    def test_it_returns_everything_a_run_needs(self):
        facts = summarise(webhook([alert()]))
        assert set(facts) == {
            "group_key",
            "title",
            "severity",
            "services",
            "description",
            "alert_fingerprint",
            "firing",
            "resolved",
        }
