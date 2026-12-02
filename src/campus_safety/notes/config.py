"""Community notes settings from configs/notes.yaml, validated at load."""

from dataclasses import dataclass
from pathlib import Path

import yaml

CONFIG = Path(__file__).resolve().parents[3] / "configs" / "notes.yaml"


@dataclass(frozen=True)
class CommentsConfig:
    """Live comments under an official alert (v24): students nearby, moderated, never pushed."""

    enabled: bool = False
    text_limit: int = 140
    per_person_interval_s: int = 120  # one comment per person this often
    event_night_interval_s: int = 300  # ... and this often on event nights
    per_person_per_alert: int = 5
    nearby_m: int = 500  # the phone must be this close when posting (not saved)
    report_threshold: int = 3  # distinct reports that hide a comment pending review
    expiry_hours: int = 24  # deleted this long after the alert closes


@dataclass(frozen=True)
class NotesConfig:
    threshold: int
    event_night_threshold: int
    text_limit: int
    nearby_m: int
    expiry_hours: int
    report_threshold: int
    tags: tuple[str, ...]
    safety_tags: tuple[str, ...]
    after_all_clear_tags: tuple[str, ...]
    alarming_words: tuple[str, ...]
    comments: CommentsConfig = CommentsConfig()


def _positive(raw: dict[str, object], key: str, minimum: int = 1, prefix: str = "") -> int:
    value = raw.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError(f"{prefix}{key} must be a whole number of at least {minimum}")
    return value


def _comments(raw: object) -> CommentsConfig:
    if raw is None:
        return CommentsConfig()
    if not isinstance(raw, dict):
        raise ValueError("comments must be a block of settings")
    known = set(CommentsConfig.__dataclass_fields__)
    for key in raw:
        if key not in known:
            raise ValueError(f"comments.{key} is not a setting")
    enabled = raw.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("comments.enabled must be true or false")
    numbers = {k: _positive(raw, k, 1, "comments.") for k in known - {"enabled"} if k in raw}
    found = CommentsConfig(enabled=enabled, **numbers)
    if found.text_limit > 280:
        raise ValueError("comments.text_limit must be at most 280")
    if found.event_night_interval_s < found.per_person_interval_s:
        raise ValueError(
            "comments.event_night_interval_s must not be shorter than per_person_interval_s"
        )
    return found


def _words(raw: dict[str, object], key: str) -> tuple[str, ...]:
    value = raw.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(f"{key} must be a list of words")
    return tuple(str(v).strip() for v in value)


def load(path: Path = CONFIG) -> NotesConfig:
    raw = yaml.safe_load(path.read_text()) or {}
    found = NotesConfig(
        threshold=_positive(raw, "threshold", 2),
        event_night_threshold=_positive(raw, "event_night_threshold", 2),
        text_limit=_positive(raw, "text_limit"),
        nearby_m=_positive(raw, "nearby_m"),
        expiry_hours=_positive(raw, "expiry_hours"),
        report_threshold=_positive(raw, "report_threshold"),
        tags=_words(raw, "tags"),
        safety_tags=_words(raw, "safety_tags"),
        after_all_clear_tags=_words(raw, "after_all_clear_tags"),
        alarming_words=tuple(w.lower() for w in _words(raw, "alarming_words")),
        comments=_comments(raw.get("comments")),
    )
    for key in ("safety_tags", "after_all_clear_tags"):
        if set(getattr(found, key)) - set(found.tags):
            raise ValueError(f"{key} must name tags from the tags list")
    if set(found.safety_tags) & set(found.after_all_clear_tags):
        raise ValueError("safety_tags and after_all_clear_tags must not overlap")
    return found
