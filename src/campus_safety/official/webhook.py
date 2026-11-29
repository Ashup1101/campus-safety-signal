"""Signed webhooks: a campus alert system POSTs an alert and we relay it at once.

The sender signs "{timestamp}.{raw body}" with HMAC-SHA256 using the source's shared secret and
sends X-CSS-Timestamp (Unix seconds) and X-CSS-Signature (lower-case hex). Two secrets are
accepted while one is being rotated. A request more than MAX_SKEW_SECONDS from our clock, or with
a bad or malformed signature, is refused; comparison is constant-time.
"""

import hashlib
import hmac
import re
from collections.abc import Sequence

MAX_SKEW_SECONDS = 300
MAX_BODY_BYTES = 16 * 1024
TIMESTAMP_HEADER = "X-CSS-Timestamp"
SIGNATURE_HEADER = "X-CSS-Signature"
_TIMESTAMP = re.compile(r"^\d{1,12}$")
_SIGNATURE = re.compile(r"^[0-9a-f]{64}$")


def sign(secret: str, timestamp: str, body: bytes) -> str:
    message = timestamp.encode() + b"." + body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify(
    secrets: Sequence[str],
    timestamp: str | None,
    body: bytes,
    signature: str | None,
    now: float,
) -> bool:
    """True only for a fresh request signed with one of the secrets (empty secrets never match)."""
    if not timestamp or not signature or not _TIMESTAMP.match(timestamp):
        return False
    if abs(now - int(timestamp)) > MAX_SKEW_SECONDS or not _SIGNATURE.match(signature):
        return False
    matched = False
    for secret in secrets:
        if secret:  # check every secret: timing does not reveal which one matched
            matched |= hmac.compare_digest(sign(secret, timestamp, body), signature)
    return matched
