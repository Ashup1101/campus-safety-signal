"""CAP 1.2 parsing from synthetic fixtures, including hostile XML."""

from pathlib import Path

import pytest

from campus_safety.official import cap, common

FIXTURES = Path(__file__).parent / "fixtures" / "official"
ACTUAL = (FIXTURES / "cap_actual.xml").read_text()


def variant(**swap: str) -> str:
    text = ACTUAL
    for old, new in swap.items():
        text = text.replace(old, new)
    return text


def test_actual_alert_reads_identifier_time_and_text() -> None:
    item = cap.parse(ACTUAL, language="en")
    assert item is not None
    assert item.external_id == "esu-2026-0042"
    assert item.sent_at is not None and item.sent_at.isoformat() == "2026-11-28T21:05:00-06:00"
    assert item.text == (
        "ESU Alert: Police activity near Test Hall & Sample Quad.\n\n"
        "Avoid the area until further notice."
    )
    assert (item.status, item.exercise) == ("Severe", False)
    alert = common.to_alert(item, source="esu", kind="cap_rss", all_clear_words=("Cancel",))
    assert (alert.verification, alert.test_only) == ("official", False)


def test_without_a_language_the_first_info_is_used() -> None:
    item = cap.parse(ACTUAL)
    assert item is not None and item.text == "Texto de prueba."
    assert cap.parse(ACTUAL, language="fr") is None


def test_exercise_reaches_test_accounts_only() -> None:
    item = cap.parse(variant(**{"<status>Actual": "<status>Exercise"}), language="en")
    assert item is not None and item.exercise
    alert = common.to_alert(item, source="esu", kind="cap_rss", all_clear_words=("Cancel",))
    assert alert.test_only


@pytest.mark.parametrize("status", ["Test", "System", "Draft"])
def test_test_system_and_draft_are_skipped(status: str) -> None:
    assert cap.parse(variant(**{"<status>Actual": f"<status>{status}"})) is None


def test_cancel_carries_the_cap_all_clear_word() -> None:
    item = cap.parse(variant(**{"<msgType>Alert": "<msgType>Cancel"}), language="en")
    assert item is not None and item.status == "Cancel"
    update = cap.parse(variant(**{"<msgType>Alert": "<msgType>Update"}), language="en")
    assert update is not None and update.status == "Severe"
    assert cap.parse(variant(**{"<msgType>Alert": "<msgType>Ack"})) is None


def test_area_filter_on_description_or_geocode() -> None:
    assert cap.parse(ACTUAL, language="en", areas=["main campus"]) is not None
    assert cap.parse(ACTUAL, language="en", areas=["099001"]) is not None
    assert cap.parse(ACTUAL, language="en", areas=["north campus", "099002"]) is None


def test_description_only_has_no_trailing_blank_line() -> None:
    no_instruction = variant(
        **{"<instruction>Avoid the area until further notice.</instruction>": ""}
    )
    item = cap.parse(no_instruction, language="en")
    assert item is not None and item.text.endswith("Sample Quad.")


@pytest.mark.parametrize(
    "xml",
    [
        (FIXTURES / "cap_entity.xml").read_text(),
        '<!DOCTYPE alert SYSTEM "http://attacker.example/x.dtd"><alert/>',
    ],
)
def test_dtd_and_entities_are_refused(xml: str) -> None:
    with pytest.raises(cap.UnsafeXmlError):
        cap.parse(xml)


@pytest.mark.parametrize(
    "xml",
    [
        "<alert>not closed",
        "<feed/>",
        variant(**{"<identifier>esu-2026-0042</identifier>": ""}),
        variant(**{"<status>Actual": "<status>Maybe"}),
        variant(**{"-06:00</sent>": "</sent>"}),
    ],
)
def test_malformed_cap_is_a_layout_error(xml: str) -> None:
    with pytest.raises(common.LayoutError):
        cap.parse(xml)


def test_weather_fields_come_out_of_a_cap_warning() -> None:
    from datetime import datetime, timedelta, timezone

    fixtures = Path(__file__).parent / "fixtures" / "official" / "ipaws"
    item = cap.parse((fixtures / "cap_tornado.xml").read_bytes())
    assert item is not None
    edt = timezone(timedelta(hours=-4))
    assert item.expires == datetime(2026, 4, 2, 15, 45, tzinfo=edt)
    assert (item.event, item.event_code, item.sender_name) == (
        "Tornado Warning",
        "TOR",
        "NWS Indianapolis IN",
    )
    assert item.references == ()
    assert item.headline == "Made-up Tornado Warning until 3:45 PM EDT"
    assert item.polygons == (((39.10, -86.60), (39.22, -86.40), (39.05, -86.38), (39.10, -86.60)),)
    assert item.geocodes == ("018105",)
    update = cap.parse((fixtures / "cap_tornado_update.xml").read_bytes())
    assert update is not None
    assert update.references == ("urn:oid:2.49.0.1.840.0.made-up-tornado-1",)
    assert update.event_code == "SVS" and update.polygons == ()


def test_a_cancel_names_the_warning_it_ends_and_bad_weather_fields_are_layout_errors() -> None:
    fixtures = Path(__file__).parent / "fixtures" / "official" / "ipaws"
    update = (fixtures / "cap_tornado_update.xml").read_text()
    cancel = cap.parse(update.replace("<msgType>Update</msgType>", "<msgType>Cancel</msgType>"))
    assert cancel is not None and cancel.status == "Cancel"
    assert cancel.references == ("urn:oid:2.49.0.1.840.0.made-up-tornado-1",)
    warning = (fixtures / "cap_tornado.xml").read_text()
    for bad in (
        warning.replace("2026-04-02T15:45:00-04:00", "soon"),
        warning.replace("39.10,-86.60 39.22", "39.10;-86.60 39.22"),
        update.replace(",urn:oid:2.49.0.1.840.0.made-up-tornado-1,", " made-up "),
    ):
        with pytest.raises(common.LayoutError):
            cap.parse(bad)


def test_the_made_up_off_campus_warning_lies_outside_the_campus_view() -> None:
    """v27 Task 9: the rehearsal's second replay sits south-east of campus, wholly outside the
    map's campus view and inside the service area, so the app's Weather fit has to move the map."""
    from campus_safety.official import campus

    look = campus.load(Path(__file__).parents[1] / "configs" / "campus.yaml").map
    (south, west), (north, east) = look.view
    (s_south, s_west), (s_north, s_east) = look.service_area
    item = cap.parse((FIXTURES / "ipaws" / "cap_tornado_off_campus.xml").read_bytes())
    assert item is not None and item.event == "Tornado Warning"
    assert "made-up" in item.external_id and "Made-up" in (item.headline or "")
    points = [point for ring in item.polygons for point in ring]
    assert points
    assert all(not (south <= lat <= north and west <= lon <= east) for lat, lon in points)
    assert all(s_south <= lat <= s_north and s_west <= lon <= s_east for lat, lon in points)
    assert all(lat < south and lon > -86.5164 for lat, lon in points)  # south-east of campus
