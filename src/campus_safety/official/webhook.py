"""Signed webhooks: a campus alert system POSTs an alert and we relay it at once.

The sender signs "{timestamp}.{raw body}" with HMAC-SHA256 using the source's shared secret and
sends X-CSS-Timestamp (Unix seconds) and X-CSS-Signature (lower-case hex). Two secrets are
accepted while one is being rotated. A request more than MAX_SKEW_SECONDS from our clock, or with
a bad or malformed signature, is refused; comparison is constant-time.
"""

import hashlib
import hmac
import json
import logging
import re
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from campus_safety.official.alerts import Category, QueueSource
from campus_safety.official.common import Health, Item, TooLongError, to_alert

MAX_SKEW_SECONDS = 300
MAX_BODY_BYTES = 16 * 1024
TIMESTAMP_HEADER = "X-CSS-Timestamp"
SIGNATURE_HEADER = "X-CSS-Signature"
_TIMESTAMP = re.compile(r"^\d{1,12}$")
_SIGNATURE = re.compile(r"^[0-9a-f]{64}$")
REMEMBERED_IDS = 10_000
ACCEPTED, DUPLICATE = "accepted", "duplicate"

log = logging.getLogger(__name__)


class Rejected(Exception):
    """A request that changes nothing; status is the HTTP status, reason a short fixed word."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status, self.reason = status, reason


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


def _payload(body: bytes) -> tuple[str, str, datetime, str | None, bool]:
    try:
        data = json.loads(body)
    except (UnicodeDecodeError, ValueError) as e:
        raise Rejected(422, "not JSON") from e
    if not isinstance(data, dict):
        raise Rejected(422, "not a JSON object")
    alert_id, text, sent = data.get("id"), data.get("text"), data.get("sent_at")
    status, test = data.get("status"), data.get("test", False)
    if not isinstance(alert_id, str) or not 0 < len(alert_id) <= 200:
        raise Rejected(422, "id")
    if not isinstance(text, str) or not text.strip():
        raise Rejected(422, "text")
    if status is not None and (not isinstance(status, str) or not 0 < len(status) <= 40):
        raise Rejected(422, "status")
    if not isinstance(test, bool):
        raise Rejected(422, "test")
    try:
        sent_at = datetime.fromisoformat(sent) if isinstance(sent, str) else None
    except ValueError:
        sent_at = None
    if sent_at is None or sent_at.tzinfo is None:
        raise Rejected(422, "sent_at")
    return alert_id, text, sent_at, status, test


class WebhookSource(QueueSource):
    """Alerts POSTed to /api/hooks/{name}: checked in order (size, signature and time, schema,
    duplicate id), then pushed for relay. Duplicates within the last REMEMBERED_IDS ids are
    accepted without a second fan-out. Nothing here logs or returns alert text or secrets."""

    def __init__(
        self,
        name: str,
        secrets: Sequence[str],
        *,
        test_only: bool = False,
        all_clear_words: tuple[str, ...] = (),
        clock: Callable[[], float] = time.time,
        known: Callable[[str], bool] | None = None,
        category: Category = "emergency",
    ) -> None:
        super().__init__(name, "webhook")
        # Ids this source already sent that the alerts store kept (survives a restart).
        self.known = known
        self.category: Category = category
        self._secrets = tuple(secrets)
        self.test_only, self.all_clear_words = test_only, all_clear_words
        self._clock = clock
        self._seen: OrderedDict[str, None] = OrderedDict()
        self.health = Health()

    def _remember(self, alert_id: str) -> None:
        self._seen[alert_id] = None
        self._seen.move_to_end(alert_id)
        if len(self._seen) > REMEMBERED_IDS:
            self._seen.popitem(last=False)

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), UTC)

    def receive(self, timestamp: str | None, signature: str | None, body: bytes) -> str:
        """ACCEPTED or DUPLICATE; raises Rejected for anything that must change nothing."""
        try:
            return self._receive(timestamp, signature, body)
        except Rejected as e:
            if e.status != 401:  # unsigned noise never touches health
                self.health.failed(self._now(), "too_long" if e.reason == "too_long" else "schema")
            log.warning("webhook %s refused: %s", self.name, e.status)
            raise

    def _receive(self, timestamp: str | None, signature: str | None, body: bytes) -> str:
        if len(body) > MAX_BODY_BYTES:
            raise Rejected(413, "too large")
        if not verify(self._secrets, timestamp, body, signature, self._clock()):
            raise Rejected(401, "bad signature")
        alert_id, text, sent_at, status, test = _payload(body)
        if alert_id in self._seen or (self.known is not None and self.known(alert_id)):
            self._remember(alert_id)
            return DUPLICATE
        item = Item(alert_id, text, sent_at, status or "Alert", exercise=test)
        try:
            alert = to_alert(
                item,
                source=self.name,
                kind=self.kind,
                all_clear_words=self.all_clear_words,
                test_only=self.test_only,
                category=self.category,
            )
        except TooLongError as e:
            raise Rejected(422, "too_long") from e
        self._remember(alert_id)
        now = self._now()
        self.health.checked(now)
        self.health.last_changed = now
        self.push(alert)
        log.info("webhook %s accepted one alert", self.name)
        return ACCEPTED
