"""Which weather warnings are relayed (v22, `ipaws` sources): a pure decision per CAP item.

Only SAME event codes on the source's list are relayed; test codes never are, and codes that
describe people (child abduction, blue alert, law enforcement warning) can never be listed.
Text over the length limit is replaced by the CAP headline, word for word, with the link, and
the decision notes `too_long` for the source's health. Weather text is never rewritten.
"""

from dataclasses import dataclass, replace

from campus_safety.official.common import Item, too_long

DEFAULT_EVENT_CODES = frozenset({"TOR", "SVR", "SVS", "FFW", "FFS", "EWW", "SQW", "BZW"})
TEST_CODES = frozenset({"RWT", "RMT", "DMO", "NPT", "NAT"})
REFUSED_CODES = frozenset({"CAE", "BLU", "LEW"})  # describe people: never relayed


@dataclass(frozen=True)
class Decision:
    """`item` is what to relay (None: skip); `note` is the skip reason or `too_long`."""

    item: Item | None
    note: str | None = None


def allowed(item: Item, event_codes: frozenset[str] = DEFAULT_EVENT_CODES) -> Decision:
    code = (item.event_code or "").upper()
    if not code:
        return Decision(None, "no_event_code")
    if code in TEST_CODES:
        return Decision(None, "test_code")
    if code in REFUSED_CODES or code not in event_codes:
        return Decision(None, "event_not_listed")
    if not too_long(item.text):
        return Decision(item)
    if not item.headline:
        return Decision(None, "too_long")
    short = "\n\n".join(part for part in (item.headline, item.link) if part)
    if too_long(short):
        return Decision(None, "too_long")
    return Decision(replace(item, text=short), "too_long")
