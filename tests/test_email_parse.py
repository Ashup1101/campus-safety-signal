"""Official alert email: allowlist + DKIM from the trusted receiving host. Synthetic .eml."""

from pathlib import Path

import pytest

from campus_safety.official import email_source

RAW = (Path(__file__).parent / "fixtures" / "official" / "alert.eml").read_bytes()
ALLOWED = ["Notify@Alerts.Example.edu"]
HOST = "mx.example.edu"


def variant(old: bytes, new: bytes) -> bytes:
    assert old in RAW
    return RAW.replace(old, new)


def test_allowed_sender_with_dkim_pass_is_an_alert() -> None:
    item = email_source.parse(RAW, ALLOWED, HOST)
    assert item.external_id == "esu-mail-0042@alerts.example.edu"
    assert item.text == (
        "ESU Alert: Made-up fire alarm at Test Hall.\nEvacuate and stay clear of the building."
    )
    assert item.sent_at is not None and item.sent_at.isoformat() == "2026-11-28T21:07:00-06:00"


def test_html_only_mail_is_reduced_to_text() -> None:
    html_only = RAW.split(b"--b1\n")[0] + (
        b"--b1\nContent-Type: text/html; charset=utf-8\n\n"
        b"<p>ESU Alert: Made-up <b>outage</b>.</p><p>Stay put.</p>\n--b1--\n"
    )
    assert (
        email_source.parse(html_only, ALLOWED, HOST).text
        == "ESU Alert: Made-up outage.\n\nStay put."
    )


@pytest.mark.parametrize(
    ("raw", "kind"),
    [
        (variant(b"notify@alerts.example.edu>", b"notify@alerts.examp1e.edu>"), "sender"),
        (variant(b"From: ESU Alerts <notify", b"From: x@evil.example, ESU <notify"), "sender"),
        (variant(b"dkim=pass (2048-bit key)", b"dkim=fail (2048-bit key)"), "dkim"),
        (
            variant(b"header.d=alerts.example.edu header.s", b"header.d=evil.example header.s"),
            "dkim",
        ),
        (
            variant(
                b"Authentication-Results: mx.example.edu;",
                b"Authentication-Results: mx2.example.edu;",
            ),
            "untrusted_results",
        ),
        (variant(b"Message-ID: <esu-mail-0042@alerts.example.edu>\n", b""), "layout"),
        (variant(b"Date: Sat, 28 Nov 2026 21:07:00 -0600", b"Date: someday"), "layout"),
    ],
)
def test_spoofed_or_unverified_mail_is_rejected_with_a_reason(raw: bytes, kind: str) -> None:
    with pytest.raises(email_source.EmailRejected) as caught:
        email_source.parse(raw, ALLOWED, HOST)
    assert caught.value.kind == kind


def test_a_lower_trusted_looking_header_cannot_vouch_for_a_failed_one() -> None:
    # The receiving server (top header) says fail; a forged header below it says pass.
    forged = variant(b"dkim=pass (2048-bit key)", b"dkim=fail (2048-bit key)").replace(
        b"Authentication-Results: relay.attacker.example;",
        b"Authentication-Results: mx.example.edu;",
    )
    with pytest.raises(email_source.EmailRejected, match="dkim"):
        email_source.parse(forged, ALLOWED, HOST)
