"""Rules every official alert adapter shares: health for the console, text clean-up and the length
limit, and the first-poll baseline with dedupe on (source, external id).

Text is relayed exactly as sent; the only change is removing NUL and other control characters
(newline and tab stay). Text over MAX_TEXT_CHARS is not relayed at all.
"""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from campus_safety import fetch
from campus_safety.official.alerts import OfficialAlert, SourceKind

MAX_TEXT_CHARS = 4000
_KEEP = {"\n", "\t"}


class LayoutError(ValueError):
    """The input no longer has the shape we know; never guess at a changed layout."""


class TooLongError(ValueError):
    """Alert text over MAX_TEXT_CHARS; it is not relayed."""


@dataclass
class Health:
    """What the console shows about a source: when it last checked, the HTTP status, when it last
    had something new, and the last error kind (never alert text)."""

    last_checked: datetime | None = None
    last_status: int | None = None
    last_changed: datetime | None = None
    last_error: str | None = None

    def as_dict(self) -> dict[str, object]:
        def stamp(at: datetime | None) -> str | None:
            return at.isoformat() if at else None

        return {
            "last_checked": stamp(self.last_checked),
            "last_status": self.last_status,
            "last_changed": stamp(self.last_changed),
            "last_error": self.last_error,
        }

    def checked(self, at: datetime, status: int | None = None) -> None:
        self.last_checked, self.last_status, self.last_error = at, status, None

    def failed(self, at: datetime, kind: str) -> None:
        self.last_checked, self.last_error = at, kind


def clean_text(text: str) -> str:
    """The text with NUL and control characters removed, except newline and tab."""
    return "".join(c for c in text if c in _KEEP or unicodedata.category(c) != "Cc")


def too_long(text: str) -> bool:
    return len(text) > MAX_TEXT_CHARS


def relay_text(text: str) -> str:
    """Cleaned text ready to relay; raises TooLongError over the limit."""
    cleaned = clean_text(text)
    if too_long(cleaned):
        raise TooLongError(f"{len(cleaned)} characters")
    return cleaned


def error_kind(error: Exception) -> str:
    """The health error word for a failed poll (never the message, which may hold page text)."""
    if isinstance(error, fetch.RobotsDisallowedError):
        return "robots_blocked"
    if isinstance(error, fetch.FetchError):
        return "fetch"
    if isinstance(error, LayoutError):
        return "layout"
    if isinstance(error, TooLongError):
        return "too_long"
    return "error"


@dataclass(frozen=True)
class Item:
    """One alert as a connector read it, before it becomes an OfficialAlert."""

    external_id: str
    text: str  # as sent; cleaned and length-checked by to_alert
    sent_at: datetime | None
    status: str  # the source's own word (CAP severity or "Cancel", a vendor's status field)
    exercise: bool = False  # the source marks it as an exercise or test: test accounts only
    link: str | None = None


def to_alert(
    item: Item,
    *,
    source: str,
    kind: SourceKind,
    all_clear_words: tuple[str, ...],
    test_only: bool = False,
) -> OfficialAlert:
    """The OfficialAlert for an item (text cleaned, never rewritten). Exercises and test-only
    sources use the drill verification, which reaches test accounts only. Raises TooLongError."""
    return OfficialAlert(
        source=source,
        kind=kind,
        text=relay_text(item.text),
        verification="drill" if item.exercise or test_only else "official",
        official_at=item.sent_at,
        status=item.status,
        external_id=item.external_id,
        link=item.link,
        all_clear_words=all_clear_words,
    )


class Baseline:
    """The first successful poll records what is already there and returns nothing; later polls
    return only external ids never seen before for this source, in the order given."""

    def __init__(self, source: str) -> None:
        self.source = source
        self._seen: set[tuple[str, str]] | None = None

    @property
    def taken(self) -> bool:
        return self._seen is not None

    def new(self, ids: Iterable[str]) -> list[str]:
        keys = [(self.source, i) for i in ids]
        if self._seen is None:
            self._seen = set(keys)
            return []
        fresh = []
        for key in keys:
            if key not in self._seen:
                self._seen.add(key)
                fresh.append(key[1])
        return fresh
