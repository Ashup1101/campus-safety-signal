from pathlib import Path

import pytest

from campus_safety.official import ipaws
from campus_safety.official.common import LayoutError

FIXTURES = Path(__file__).parent / "fixtures" / "official" / "ipaws"
INDEX = (FIXTURES / "index.xml").read_text()


def test_index_entries_and_the_campus_filter() -> None:
    entries = ipaws.parse_index(INDEX)
    assert len(entries) == 5
    assert entries[0] == ipaws.Entry(
        id="urn:oid:2.49.0.1.840.0.made-up-tornado-1",
        link="https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/eas/made-up-tornado-1",
        states=("18",),
        event="TOR",
    )
    kept = ipaws.keep(entries, ["18"])
    assert [e.event for e in kept] == ["TOR", "SVS"]  # other state, test code and CAE dropped
    assert ipaws.keep(entries, ["18"], frozenset({"CAE", "RWT", "TOR"})) == kept[:1]


@pytest.mark.parametrize(
    "broken",
    [
        INDEX.replace("<id>urn:oid:2.49.0.1.840.0.made-up-test</id>", ""),
        INDEX.replace(
            '<link href="https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/eas/made-up-test"/>', ""
        ),
        INDEX.replace('<category term="RWT" label="event"/>', ""),
        INDEX.replace('<category term="20" label="statefips"/>', ""),
        INDEX.replace(
            "https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/eas/made-up-test",
            "http://apps.fema.gov/x",
        ),
        INDEX.replace(
            "https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/eas/made-up-test",
            "https://example.test/x",
        ),
        "<rss/>",
    ],
)
def test_a_changed_index_is_a_layout_error(broken: str) -> None:
    with pytest.raises(LayoutError):
        ipaws.parse_index(broken)


def test_an_empty_index_is_fine() -> None:
    assert ipaws.parse_index('<feed xmlns="http://www.w3.org/2005/Atom"><id>x</id></feed>') == []
