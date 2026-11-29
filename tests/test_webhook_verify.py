"""Webhook signatures: HMAC-SHA256 of "{timestamp}.{body}", 300 s window, rotation."""

import pytest

from campus_safety.official import webhook

NOW = 1_795_000_000.0
BODY = b'{"id":"a1","text":"Made-up alert.","sent_at":"2026-11-28T21:05:00-06:00"}'
TS = str(int(NOW))


def test_valid_signature_with_either_rotation_secret() -> None:
    for secret in ("current-secret", "old-secret"):
        signature = webhook.sign(secret, TS, BODY)
        assert webhook.verify(["current-secret", "old-secret"], TS, BODY, signature, NOW)


def test_known_vector() -> None:
    # hmac.new(b"k", b"1.{}", sha256): pins the exact message layout senders must use
    assert webhook.sign("k", "1", b"{}") == (
        "3dd49b2593d0f9a349e9e71c4bde3e2b862c2be4003fe9b4ba81332029310158"
    )


@pytest.mark.parametrize(
    ("timestamp", "body", "signature"),
    [
        (TS, BODY, webhook.sign("wrong-secret", TS, BODY)),
        (TS, BODY + b" ", webhook.sign("current-secret", TS, BODY)),  # body changed
        (str(int(NOW) - 301), BODY, webhook.sign("current-secret", str(int(NOW) - 301), BODY)),
        (str(int(NOW) + 301), BODY, webhook.sign("current-secret", str(int(NOW) + 301), BODY)),
        (None, BODY, webhook.sign("current-secret", TS, BODY)),
        ("12.5", BODY, webhook.sign("current-secret", "12.5", BODY)),
        (TS, BODY, None),
        (TS, BODY, webhook.sign("current-secret", TS, BODY).upper()),
        (TS, BODY, "sha256=" + webhook.sign("current-secret", TS, BODY)),
        (TS, BODY, "zz"),
    ],
)
def test_bad_stale_or_malformed_requests_are_refused(
    timestamp: str | None, body: bytes, signature: str | None
) -> None:
    assert not webhook.verify(["current-secret"], timestamp, body, signature, NOW)


def test_window_edge_and_empty_secrets() -> None:
    edge = str(int(NOW) - webhook.MAX_SKEW_SECONDS)
    assert webhook.verify(["s"], edge, BODY, webhook.sign("s", edge, BODY), NOW)
    assert not webhook.verify(["", ""], TS, BODY, webhook.sign("", TS, BODY), NOW)
