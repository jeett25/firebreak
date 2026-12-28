"""Recording tool answers and playing them back.

A cassette is what makes an eval run repeatable and free, so the things worth pinning are the
ones that would make a replay quietly *not* a replay: a key that changes between runs, a miss
that falls through to the network, or a recording that never reaches disk.
"""

from __future__ import annotations

import json

from firebreak.tools.cassette import OFF, RECORD, REPLAY, Cassette, key_for, normalise

ARGS = {"expr": "up", "start": "now-15m", "max_series": 10}


class TestKeying:
    def test_the_same_question_keys_the_same_way_whatever_the_argument_order(self):
        assert key_for("query_range", {"a": 1, "b": 2}) == key_for("query_range", {"b": 2, "a": 1})

    def test_absolute_instants_are_folded_so_two_runs_match(self):
        # Two runs of one scenario ask the same question about different wall-clock times.
        # Without this every key would be unique and every replay a miss.
        first = key_for("query_range", {"expr": "up", "start": "2026-12-28T10:00:00Z"})
        second = key_for("query_range", {"expr": "up", "start": "2026-12-27T03:14:00Z"})
        assert first == second

    def test_relative_times_are_left_alone(self):
        # They are already stable, and folding them would merge genuinely different windows.
        assert normalise({"start": "now-15m"})["start"] == "now-15m"
        assert normalise({"start": "now-6h"})["start"] == "now-6h"

    def test_a_different_question_keys_differently(self):
        assert key_for("query_range", {"expr": "up"}) != key_for("query_range", {"expr": "down"})
        assert key_for("query_range", {"expr": "up"}) != key_for("query", {"expr": "up"})

    def test_nulls_are_dropped_so_an_omitted_argument_matches_an_explicit_none(self):
        assert key_for("t", {"a": 1}) == key_for("t", {"a": 1, "step": None})


class TestRecordAndReplay:
    def test_a_recorded_answer_comes_back_identically(self, tmp_path):
        path = tmp_path / "tape.json"
        tape = Cassette.open(path, RECORD, scenario="probe")
        tape.put("search_logs", ARGS, [{"type": "text", "text": "an error"}], {"hits": 3})
        tape.save()

        played = Cassette.open(path, REPLAY)
        content, artifact = played.get("search_logs", ARGS)
        assert content == [{"type": "text", "text": "an error"}]
        assert artifact == {"hits": 3}

    def test_an_unrecorded_call_is_a_miss_and_not_a_live_request(self, tmp_path):
        # The one thing a cassette exists to prevent: a "deterministic" run whose answer
        # depends on whether a container happened to be up.
        path = tmp_path / "tape.json"
        Cassette.open(path, RECORD).save()
        assert Cassette.open(path, REPLAY).get("search_logs", ARGS) is None

    def test_the_tool_manifest_survives_a_round_trip(self, tmp_path):
        # Recording only the answers left replay needing five live containers just to list
        # the tools, so an "offline" run was nothing of the kind.
        path = tmp_path / "tape.json"
        tape = Cassette.open(path, RECORD)
        tape.remember_tools("mcp-prometheus", [])
        tape.save()
        assert "mcp-prometheus" in Cassette.open(path, REPLAY).manifest

    def test_replaying_a_tape_that_is_not_there_says_so(self, tmp_path):
        try:
            Cassette.open(tmp_path / "missing.json", REPLAY)
        except FileNotFoundError as exc:
            assert "missing.json" in str(exc)
        else:
            raise AssertionError("a missing cassette must not look like an empty one")


class TestDurability:
    def test_an_answer_is_on_disk_before_any_shutdown(self, tmp_path):
        # Regression: a recording used to live in memory until the process stopped cleanly,
        # so a container that was killed wrote a tape with the manifest and not one answer --
        # indistinguishable from a tape that recorded nothing, after a run that cost real
        # money to make.
        path = tmp_path / "tape.json"
        tape = Cassette.open(path, RECORD, scenario="probe")
        tape.put("search_logs", ARGS, [{"type": "text", "text": "ok"}], None)

        on_disk = json.loads(path.read_text())
        assert on_disk["count"] == 1
        assert [e["tool"] for e in on_disk["entries"].values()] == ["search_logs"]
        # And it is usable, not merely present.
        assert Cassette.open(path, REPLAY).get("search_logs", ARGS) is not None

    def test_record_mode_starts_from_an_empty_tape(self, tmp_path):
        # Otherwise a re-recording would silently inherit the previous run's answers and
        # nobody could tell which run a tape described.
        path = tmp_path / "tape.json"
        first = Cassette.open(path, RECORD)
        first.put("search_logs", ARGS, "old", None)
        second = Cassette.open(path, RECORD)
        assert second.entries == {}


class TestOff:
    def test_off_is_a_mode_and_not_a_half_loaded_tape(self, tmp_path):
        tape = Cassette.open(tmp_path / "tape.json", OFF)
        assert tape.mode == OFF
        assert tape.entries == {}
