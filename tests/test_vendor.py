"""Vendor JSON APIs through two different mappings. Synthetic JSON, fake fetcher, no network."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from campus_safety import fetch
from campus_safety.official import vendor
from campus_safety.official.common import LayoutError, MissingSecretError

FIXTURES = Path(__file__).parent / "fixtures" / "official"
NOON = datetime(2026, 3, 3, 17, tzinfo=UTC)
RAVE_LIKE = {"items": "alerts", "id": "id", "text": "message", "sent_at": "createdAt"}
RAVE_LIKE |= {"status": "status"}
EVERBRIDGE_LIKE = {
    "items": "data.notifications",
    "id": "notificationId",
    "text": "message.body",
    "sent_at": "createdDate",
    "sent_at_format": "epoch_ms",
    "status": "priority",
}
KEY_VAR = "ESU_VENDOR_KEY"


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def test_rave_like_mapping_skips_an_item_missing_its_text() -> None:
    items, skipped = vendor.parse(fixture("vendor_rave_like.json"), RAVE_LIKE, None, UTC)
    assert [(i.external_id, i.status) for i in items] == [("902", "Severe"), ("901", "Normal")]
    assert items[0].text == "ESU Alert: Made-up shelter in place at Sample Quad."
    assert skipped == 1


def test_everbridge_like_mapping_with_filter_and_epoch_ms() -> None:
    wanted = {"field": "type", "value": "Emergency"}
    data = fixture("vendor_everbridge_like.json")
    (item,), skipped = vendor.parse(data, EVERBRIDGE_LIKE, wanted, UTC)
    assert (item.external_id, item.status, skipped) == ("n-77", "High", 0)
    assert item.text == "ESU Alert: Made-up water main break at Lot 9.\nUse the north entrance."
    assert item.sent_at == datetime.fromtimestamp(1795922400, UTC)


def test_naive_times_are_the_campus_zone_and_formats_apply() -> None:
    zone = ZoneInfo("America/Chicago")
    mapping = {"id": "id", "text": "t", "sent_at": "at", "sent_at_format": "%m/%d/%Y %H:%M"}
    (item,), _ = vendor.parse(
        [{"id": 1, "t": "Made-up.", "at": "11/28/2026 21:05"}], mapping, None, zone
    )
    assert item.sent_at is not None and item.sent_at.isoformat() == "2026-11-28T21:05:00-06:00"


def test_items_path_that_is_not_a_list_is_a_layout_error() -> None:
    with pytest.raises(LayoutError):
        vendor.parse({"alerts": {"id": 1}}, RAVE_LIKE, None, UTC)


class FakeApi:
    def __init__(self, *bodies: object) -> None:
        self.bodies = list(bodies)
        self.calls: list[dict[str, object]] = []

    def get(self, url: str, **kwargs: object) -> fetch.Page:
        self.calls.append({"url": url, **kwargs})
        return fetch.Page(url, json.dumps(self.bodies.pop(0)).encode(), NOON, etag='"e"')


def test_source_sends_the_credential_header_and_relays_only_new_alerts() -> None:
    first = fixture("vendor_rave_like.json")
    second = json.loads(json.dumps(first))
    second["alerts"].insert(
        0,
        {
            "id": 903,
            "message": "ESU Alert: Made-up.",
            "createdAt": "2026-11-28T22:00:00-06:00",
            "status": "Severe",
        },
    )
    api = FakeApi(first, second)
    source = vendor.VendorSource(
        "esu_vendor",
        "https://api.example.edu/alerts",
        RAVE_LIKE,
        auth_header="X-Api-Key",
        auth_env=KEY_VAR,
        get=api.get,
        env={KEY_VAR: "made-up-key"},
        now=lambda: NOON,
    )
    assert asyncio.run(source.poll()) == []
    assert source.health.last_error == "mapping"
    (alert,) = asyncio.run(source.poll())
    assert (alert.kind, alert.external_id, alert.text) == (
        "vendor_api",
        "903",
        "ESU Alert: Made-up.",
    )
    assert api.calls[0]["headers"] == {"X-Api-Key": "made-up-key"}
    assert api.calls[1]["etag"] == '"e"'


def test_missing_credential_is_reported_by_name_only() -> None:
    source = vendor.VendorSource(
        "esu_vendor",
        "https://api.example.edu/alerts",
        RAVE_LIKE,
        auth_header="X-Api-Key",
        auth_env=KEY_VAR,
        env={},
    )
    with pytest.raises(MissingSecretError, match=KEY_VAR):
        asyncio.run(source.poll())


def test_polite_get_never_follows_a_redirect_with_a_credential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[object] = []

    def fake_get(
        url: str, max_bytes: int, timeout: float, extra: object, follow_redirects: bool = True
    ) -> object:
        seen.append((extra, follow_redirects))
        return 200, b"[]", {}

    monkeypatch.setattr(fetch, "check_robots", lambda url: None)
    monkeypatch.setattr(fetch, "_get", fake_get)
    fetch.polite_get("https://api.example.edu/alerts", headers={"X-Api-Key": "made-up-key"})
    assert seen == [({"X-Api-Key": "made-up-key"}, False)]


def test_redirects_are_refused_by_the_credential_opener() -> None:
    # Returning None from redirect_request makes urllib raise the 3xx as an HTTP error.
    found: object = fetch._NoRedirect().redirect_request()  # type: ignore[func-returns-value]
    assert found is None
