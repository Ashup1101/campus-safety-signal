"""Community notes settings (configs/notes.yaml): defaults load and bad values are refused."""

from pathlib import Path

import pytest
import yaml

from campus_safety.notes import config


def test_defaults_match_the_owner_rules() -> None:
    found = config.load()
    assert found.threshold == 2 and found.event_night_threshold == 3
    assert found.text_limit == 140 and found.expiry_hours == 24 and found.report_threshold == 3
    assert found.nearby_m == 500
    assert set(found.safety_tags) <= set(found.tags)
    assert set(found.after_all_clear_tags) <= set(found.tags)
    assert not set(found.after_all_clear_tags) & set(found.safety_tags)
    assert "shooter" in found.alarming_words


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("threshold", 1, "threshold"),
        ("text_limit", 0, "text_limit"),
        ("safety_tags", ["Not a tag"], "safety_tags"),
    ],
)
def test_bad_values_are_refused(tmp_path: Path, key: str, value: object, message: str) -> None:
    raw = yaml.safe_load(config.CONFIG.read_text())
    raw[key] = value
    path = tmp_path / "notes.yaml"
    path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match=message):
        config.load(path)


def test_the_comment_rules_load_with_the_owners_defaults() -> None:

    found = config.load().comments
    assert found == config.CommentsConfig(
        enabled=True,
        text_limit=140,
        per_person_interval_s=120,
        event_night_interval_s=300,
        per_person_per_alert=5,
        nearby_m=500,
        report_threshold=3,
        expiry_hours=24,
    )


@pytest.mark.parametrize(
    ("block", "field"),
    [
        ("comments: yes", "comments must be a block"),
        ("comments: {enabled: maybe}", "comments.enabled"),
        ("comments: {text_limit: 0}", "comments.text_limit"),
        ("comments: {text_limit: 900}", "comments.text_limit"),
        ("comments: {per_person_interval_s: 300, event_night_interval_s: 60}", "event_night"),
        ("comments: {colour: red}", "comments.colour"),
    ],
)
def test_bad_comment_rules_stop_start_up_naming_the_field(
    tmp_path: Path, block: str, field: str
) -> None:

    base = Path("configs/notes.yaml").read_text().split("\ncomments:")[0]
    path = tmp_path / "notes.yaml"
    path.write_text(base + "\n" + block + "\n")
    with pytest.raises(ValueError, match=field):
        config.load(path)


def test_without_a_comments_block_comments_are_off(tmp_path: Path) -> None:

    path = tmp_path / "notes.yaml"
    path.write_text(Path("configs/notes.yaml").read_text().split("\ncomments:")[0] + "\n")
    assert config.load(path).comments.enabled is False
