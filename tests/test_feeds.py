"""RSS 2.0, Atom and Atom-with-CAP feeds from synthetic fixtures."""

from pathlib import Path

import pytest

from campus_safety.official import cap, feeds
from campus_safety.official.common import LayoutError

FIXTURES = Path(__file__).parent / "fixtures" / "official"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_rss_items_in_feed_order_with_html_reduced() -> None:
    first, second = feeds.parse(fixture("rss.xml"))
    assert (first.external_id, second.external_id) == ("esu-rss-2", "esu-rss-1")
    assert first.text == "ESU Alert: Gas leak at Sample Hall.\n\nLeave the building & stay away."
    assert first.sent_at is not None and first.sent_at.isoformat() == "2026-11-28T21:10:00-06:00"
    assert (first.link, first.exercise) == ("https://alerts.example.edu/2", False)
    assert second.text == "Lot 7 is closed today."


def test_category_filter() -> None:
    (only,) = feeds.parse(fixture("rss.xml"), categories=["emergency"])
    assert only.external_id == "esu-rss-2"
    assert feeds.parse(fixture("atom.xml"), categories=["News"]) == []


def test_atom_entry() -> None:
    (entry,) = feeds.parse(fixture("atom.xml"))
    assert entry.external_id == "urn:example:esu:alert:7"
    assert entry.text == "ESU Alert: Power outage on North Campus.\nUse flashlights, not candles."
    assert entry.link == "https://alerts.example.edu/7"


def test_atom_with_embedded_cap_uses_the_cap_parser() -> None:
    (warning,) = feeds.parse(fixture("atom_cap.xml"))  # the Test message is skipped
    assert warning.external_id == "county-tw-1"
    assert warning.status == "Extreme"
    assert warning.text == (
        "A tornado warning is in effect for Example County.\n\n"
        "Move to an interior room on the lowest floor."
    )
    assert feeds.parse(fixture("atom_cap.xml"), areas=["Other County"]) == []


def test_a_bare_cap_document_is_one_item() -> None:
    (item,) = feeds.parse(fixture("cap_actual.xml"), language="en")
    assert item.external_id == "esu-2026-0042"


@pytest.mark.parametrize(
    "xml",
    [
        "<html><body>maintenance</body></html>",
        "<rss version='2.0'><channel><item><title>x</title></item></channel></rss>",
        fixture("rss.xml").replace("Sat, 28 Nov 2026 21:10:00 -0600", "yesterday"),
        fixture("atom.xml").replace("<id>urn:example:esu:alert:7</id>", ""),
        "<rss><channel><item>",
    ],
)
def test_malformed_feed_is_a_layout_error(xml: str) -> None:
    with pytest.raises(LayoutError):
        feeds.parse(xml)


def test_hostile_feed_is_refused() -> None:
    with pytest.raises(cap.UnsafeXmlError):
        feeds.parse('<!DOCTYPE rss [<!ENTITY x "y">]><rss><channel/></rss>')
