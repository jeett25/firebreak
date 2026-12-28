"""The action catalog: the whole vocabulary of changes Firebreak may ask for.

The model picks a name from this table and fills in that entry's parameters. Anything else
has to fail here, because the alternative is a plausible-sounding invention that a human
reviews and only then discovers is not a real action.
"""

from __future__ import annotations

from firebreak.agents.catalog import CATALOG, NO_ACTION, prompt_table, tier_for, validate_params


class TestTiers:
    def test_every_catalog_action_declares_a_known_tier(self):
        for action in CATALOG.values():
            assert action.tier in (1, 2), action.name

    def test_an_unknown_action_is_treated_as_the_riskiest_tier(self):
        # Failing safe: an action nobody recognises must not slip through as auto-approved.
        assert tier_for("drop_database") == 2

    def test_rollback_deploy_needs_a_human(self):
        assert tier_for("rollback_deploy") == 2


class TestValidateParams:
    def test_a_well_formed_proposal_has_no_problems(self):
        assert validate_params("disable_flag", {"flag": "paymentFailure"}) == []

    def test_a_missing_parameter_is_reported_by_name(self):
        problems = validate_params("disable_flag", {})
        assert len(problems) == 1 and "flag" in problems[0]

    def test_an_empty_string_counts_as_missing(self):
        # `{"flag": ""}` would otherwise reach the executor and act on nothing.
        assert validate_params("disable_flag", {"flag": ""}) != []

    def test_an_invented_action_is_refused(self):
        problems = validate_params("rm_rf", {"path": "/"})
        assert problems and "not an action in the catalog" in problems[0]

    def test_extra_parameters_are_refused_rather_than_ignored(self):
        # A parameter the executor will not read is a proposal that does not do what its
        # rationale says it does.
        problems = validate_params("disable_flag", {"flag": "paymentFailure", "force": True})
        assert problems and "force" in problems[0]

    def test_no_action_takes_nothing(self):
        assert validate_params(NO_ACTION, {}) == []
        assert validate_params(NO_ACTION, {"flag": "x"}) != []


class TestPromptTable:
    def test_every_action_and_its_parameters_reach_the_prompt(self):
        table = prompt_table()
        for action in CATALOG.values():
            assert action.name in table
            for param in action.params:
                assert param in table

    def test_declining_to_act_is_offered_as_an_option(self):
        # If the only things on the menu are changes, the model will pick one.
        assert NO_ACTION in prompt_table()
