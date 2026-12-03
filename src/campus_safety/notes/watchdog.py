"""Spam watchdog for live comments and note text (v24, owner 2026-12-02).

An automatic reviewer that reads every post during an alert, on our own server: no outside AI
service ever sees students' words, and it never writes text. It flags repeats and near-copies
(of the person's own recent posts or anyone's on the same alert), gibberish, and promotion or
follow-me spam. A flagged post is held for a moderator and counts as a strike; STRIKES strikes in
WINDOW pause the person from posting for PAUSE, with the reason shown to campus police, who can
lift it. Memory only: strikes reset on restart, pauses live in the store (bans).
"""

import re
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from difflib import SequenceMatcher

STRIKES = 3
WINDOW = timedelta(minutes=30)
PAUSE = timedelta(hours=24)
KEEP = 20  # recent posts remembered per person and per alert
NEAR_COPY = 0.9

_PROMO = re.compile(
    r"\b(follow\s+(me|us)|sub(scribe)?\s+to|promo|discount|giveaway|free\s+money|onlyfans|"
    r"check\s+(out\s+)?my\s+(page|profile|link)|dm\s+me|add\s+me\s+on|(insta|snap|tiktok)\s*:)",
    re.IGNORECASE,
)
_REPEATED = re.compile(r"(.)\1{5,}")  # "aaaaaa", "!!!!!!"
_WORD = re.compile(r"[A-Za-z]+")


def _norm(text: str) -> str:
    return " ".join(_WORD.findall(text.lower()))


def gibberish(text: str) -> bool:
    words = _WORD.findall(text)
    if _REPEATED.search(text) or not words:
        return True
    letters = "".join(words).lower()
    vowels = sum(c in "aeiouy" for c in letters)
    long_no_vowel = any(len(w) >= 6 and not re.search(r"[aeiouy]", w.lower()) for w in words)
    return long_no_vowel or (len(letters) >= 8 and vowels / len(letters) < 0.15)


def flags(text: str, mine: Sequence[str], thread: Sequence[str]) -> list[str]:
    """Why a post looks like spam (empty when it looks fine). `mine`: this person's recent posts;
    `thread`: recent posts on this alert by anyone."""
    found = []
    clean = _norm(text)
    if clean and any(clean == _norm(t) for t in mine):
        found.append("repeat")
    elif clean and any(
        SequenceMatcher(None, clean, _norm(t)).ratio() >= NEAR_COPY for t in [*mine, *thread]
    ):
        found.append("near-copy")
    if gibberish(text):
        found.append("gibberish")
    if _PROMO.search(text):
        found.append("promotion")
    return found


REASONS = {
    "repeat": "the same post again",
    "near-copy": "a copy of a recent post",
    "gibberish": "random letters",
    "promotion": "promotion or follow-me spam",
}


@dataclass
class Watchdog:
    """Recent posts and strikes in memory; decides hold and pause."""

    _mine: dict[str, deque[str]] = field(
        default_factory=lambda: defaultdict(lambda: deque(maxlen=KEEP))
    )
    _thread: dict[str, deque[str]] = field(
        default_factory=lambda: defaultdict(lambda: deque(maxlen=KEEP))
    )
    _strikes: dict[str, deque[datetime]] = field(default_factory=lambda: defaultdict(deque))
    paused: dict[str, tuple[datetime, str]] = field(default_factory=dict)  # account -> until, why

    def review(self, account: str, thread: str, text: str, now: datetime) -> tuple[list[str], bool]:
        """Flags for this post, and whether the person is now paused. Remembers the post."""
        found = flags(text, list(self._mine[account]), list(self._thread[thread]))
        self._mine[account].append(text)
        self._thread[thread].append(text)
        if not found:
            return found, False
        strikes = self._strikes[account]
        strikes.append(now)
        while strikes and now - strikes[0] > WINDOW:
            strikes.popleft()
        if len(strikes) >= STRIKES:
            why = ", ".join(REASONS[f] for f in found)
            self.paused[account] = (now + PAUSE, f"Paused by the watchdog: {why}")
            strikes.clear()
            return found, True
        return found, False

    def lift(self, account: str) -> None:
        self.paused.pop(account, None)
        self._strikes.pop(account, None)
