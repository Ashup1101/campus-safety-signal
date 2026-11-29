"""Shared adapter rules: text clean-up, length limit, baseline + dedupe, health."""

from datetime import UTC, datetime

import pytest

from campus_safety import fetch
from campus_safety.official import common, rave


def test_clean_text_removes_only_control_characters() -> None:
    text = "Shelter now.\n\tAvoid 10th St & Fee Ln — “now”.é \U0001f6a8"
    assert common.clean_text(text) == text  # byte for byte, nothing else changes
    assert common.clean_text("A\x00B\x07C\r\nD\x1b[0m\x85E") == "ABC\nD[0mE"


def test_length_limit() -> None:
    assert not common.too_long("x" * common.MAX_TEXT_CHARS)
    assert common.too_long("x" * (common.MAX_TEXT_CHARS + 1))
    assert common.relay_text("ok\x00") == "ok"
    with pytest.raises(common.TooLongError):
        common.relay_text("x" * (common.MAX_TEXT_CHARS + 1))


def test_baseline_then_only_new_ids() -> None:
    seen = common.Baseline("esu_feed")
    assert not seen.taken
    assert seen.new(["a", "b"]) == []
    assert seen.taken
    assert seen.new(["a", "b"]) == []
    assert seen.new(["c", "a", "c", "d"]) == ["c", "d"]
    assert seen.new(["d"]) == []


def test_error_kinds_never_carry_messages() -> None:
    assert common.error_kind(fetch.RobotsDisallowedError("x")) == "robots_blocked"
    assert common.error_kind(fetch.FetchError("secret page text")) == "fetch"
    assert common.error_kind(common.LayoutError("x")) == "layout"
    assert common.error_kind(common.TooLongError("x")) == "too_long"


def test_health_shape_is_unchanged_for_rave() -> None:
    at = datetime(2026, 11, 28, tzinfo=UTC)
    health = rave.RaveFeedSource().health
    assert isinstance(health, common.Health)
    health.checked(at, 200)
    assert health.as_dict() == {
        "last_checked": at.isoformat(),
        "last_status": 200,
        "last_changed": None,
        "last_error": None,
    }
    health.failed(at, "fetch")
    assert health.as_dict()["last_error"] == "fetch"
