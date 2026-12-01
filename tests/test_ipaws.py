import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from campus_safety import fetch
from campus_safety.lake import bronze
from campus_safety.lake.storage import FileLake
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


# --- the poller, with an injected fetcher: no network ---------------------------------------

NOON = datetime(2026, 4, 2, 17, tzinfo=UTC)
WARNING = (FIXTURES / "cap_tornado.xml").read_text()
UPDATE = (FIXTURES / "cap_tornado_update.xml").read_text()
TOR_LINK = "https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/eas/made-up-tornado-1"
SVS_LINK = "https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/eas/made-up-tornado-2"
EMPTY = '<feed xmlns="http://www.w3.org/2005/Atom"><id>x</id></feed>'


class FakeFema:
    """The index answers from a queue; details from a dict (an int is an HTTP error status)."""

    def __init__(self, indexes: list[str | int], details: dict[str, str | int]) -> None:
        self.indexes, self.details = indexes, details
        self.calls: list[str] = []

    def get(self, url: str, **_: object) -> fetch.Page:
        self.calls.append(url)
        if url == ipaws.FEED_URL:
            index = self.indexes.pop(0)
            if index == 304:
                return fetch.Page(url, b"", NOON, status=304)
            return fetch.Page(url, str(index).encode(), NOON)
        detail = self.details[url]
        if isinstance(detail, int):
            raise fetch.HTTPStatusError(url, detail)
        return fetch.Page(url, detail.encode(), NOON)


def source(web: FakeFema, **kw: object) -> ipaws.IpawsSource:
    return ipaws.IpawsSource(
        "fema_ipaws",
        state_fips=["18"],
        county_codes=["018105"],
        service_area=((39.0, -86.8), (39.4, -86.3)),
        get=web.get,
        now=lambda: NOON,
        category="weather",
        **kw,  # type: ignore[arg-type]
    )


def test_first_poll_is_the_baseline_then_new_warnings_are_fetched_and_relayed() -> None:
    web = FakeFema([EMPTY, INDEX, 304], {TOR_LINK: WARNING, SVS_LINK: UPDATE})
    src = source(web)
    assert asyncio.run(src.poll()) == []
    alerts = asyncio.run(src.poll())
    assert [a.external_id for a in alerts] == [
        "urn:oid:2.49.0.1.840.0.made-up-tornado-1",
        "urn:oid:2.49.0.1.840.0.made-up-tornado-2",
    ]
    assert {a.category for a in alerts} == {"weather"} and alerts[0].kind == "ipaws"
    assert web.calls.count(TOR_LINK) == 1 and "elsewhere" not in " ".join(web.calls)
    assert asyncio.run(src.poll()) == []  # unchanged index: nothing fetched again
    assert web.calls.count(TOR_LINK) == 1


def test_warnings_already_listed_at_start_are_never_relayed() -> None:
    web = FakeFema([INDEX, INDEX], {TOR_LINK: WARNING, SVS_LINK: UPDATE})
    src = source(web)
    assert asyncio.run(src.poll()) == [] and asyncio.run(src.poll()) == []
    assert TOR_LINK not in web.calls


def test_details_are_capped_per_poll_and_gone_ones_are_counted() -> None:
    entries = "".join(
        f'<entry><link href="https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/eas/n{i}"/>'
        f'<id>n{i}</id><category term="18" label="statefips"/>'
        '<category term="TOR" label="event"/></entry>'
        for i in range(12)
    )
    many = EMPTY.replace("</feed>", entries + "</feed>")
    details: dict[str, str | int] = {
        f"https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/eas/n{i}": 410 for i in range(12)
    }
    web = FakeFema([EMPTY, many, 304], details)
    src = source(web)
    asyncio.run(src.poll())
    asyncio.run(src.poll())
    assert src.counts["expired_before_fetch"] == 10
    asyncio.run(src.poll())  # the other two on the next poll, even with the index unchanged
    assert src.counts["expired_before_fetch"] == 12


def test_a_failing_detail_waits_for_the_next_poll() -> None:
    web = FakeFema([EMPTY, INDEX, 304], {TOR_LINK: 503, SVS_LINK: UPDATE})
    src = source(web)
    asyncio.run(src.poll())
    assert asyncio.run(src.poll()) == [] and src.health.last_error == "fetch"
    web.details[TOR_LINK] = WARNING
    assert len(asyncio.run(src.poll())) == 2


def test_far_away_and_unlisted_warnings_are_counted_not_relayed() -> None:
    far = WARNING.replace(
        "39.10,-86.60 39.22,-86.40 39.05,-86.38 39.10,-86.60", "41,-86 41.1,-86 41,-85.9 41,-86"
    )
    other_county = UPDATE.replace("018105", "018097")
    web = FakeFema([EMPTY, INDEX], {TOR_LINK: far, SVS_LINK: other_county})
    src = source(web)
    asyncio.run(src.poll())
    assert asyncio.run(src.poll()) == []
    assert src.counts["outside_area"] == 2


def test_the_changed_index_and_each_warning_are_kept_in_bronze(tmp_path: Path) -> None:
    lake = FileLake(tmp_path)
    web = FakeFema([EMPTY, INDEX, INDEX], {TOR_LINK: WARNING, SVS_LINK: UPDATE})
    src = source(web, lake=lake)
    for _ in range(3):
        asyncio.run(src.poll())
    kept = bronze.manifests(lake, "fema_ipaws")
    assert len(kept) == 4  # two index versions and two CAP documents; the repeat index is not kept
