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
