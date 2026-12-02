"""Briefings and digests on time (local wall clock, following the demo clock):
- a briefing to every family account from 15:00 the day before an event's first night until that
  night ends;
- a daily digest per watch zone from 07:00 (the 24 hours before 07:00);
- a weekly digest per watch zone on Mondays from 07:00 (the week before).
Each message has a key and lands once (the mailbox keeps the keys). Digests hold only lower-level
reports (the alert rules send high and medium as alerts), placed no finer than a street block, and
are skipped when empty. Nothing here stores or logs message text."""

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

import duckdb

from campus_safety import events
from campus_safety.alerts import briefings, digests
from campus_safety.alerts.rules import Draft
from campus_safety.events import Event
from campus_safety.patterns.categories import category
from demo_server import subscriptions
from demo_server.mailbox import MailboxChannel
from demo_server.store import Store, Zone

log = logging.getLogger(__name__)
RECEIPTS_EVERY = timedelta(minutes=15)  # Expo keeps receipts for a day; 15 minutes is plenty
BRIEFING_AT, DIGEST_AT = time(15), time(7)
ALERT_TIERS = {"high", "medium"}
M_PER_DEG_LAT = 111_320.0
CONFIG: dict[str, str | bool | int | float | list[str]] = {"memory_limit": "1GB", "threads": 2}


def _meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dx = (lon2 - lon1) * M_PER_DEG_LAT * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, (lat2 - lat1) * M_PER_DEG_LAT)


class Scheduler:
    def __init__(
        self,
        store: Store,
        channel: MailboxChannel,
        warehouse: Path,
        names: dict[str, str],
        calendar: Sequence[Event],
        now: Callable[[], datetime],
        local: Callable[[datetime], datetime] = events.local,
    ) -> None:
        self.store, self.channel, self.warehouse = store, channel, warehouse
        self.push: Any = None  # PushChannel when PUSH_MODE=expo
        self._receipts_at = datetime.min
        self.names, self.calendar, self.now = names, calendar, now
        self.local = local  # the campus's wall clock
        self.notes_expiry_hours = 24  # configs/notes.yaml expiry_hours (set by the app)
        self.comments_expiry_hours = 24  # configs/notes.yaml comments.expiry_hours (set by the app)

    def _unsubscribable(self, account_id: str, kind: str, draft: Draft) -> Draft:
        """Self-created accounts get a one-click unsubscribe link in every message."""
        account = self.store.account(account_id)
        if account is None or not account.self_service:
            return draft
        return Draft(
            draft.title, subscriptions.with_unsubscribe(self.store, account_id, kind, draft.body)
        )

    def _family(self) -> list[str]:
        return [a.id for a in self.store.accounts() if a.role in ("student", "parent")]

    def _busy(self) -> list[briefings.Busy]:
        return [
            briefings.Busy(
                self.names.get(a.segment_id, a.segment_id), a.level, a.reason, a.incidents
            )
            for a in self.store.activity()
            if a.window == "event_night"
        ]

    def _tonight(self) -> str | None:
        rows = [a for a in self.store.activity() if a.window == "tonight"]
        busy = sum(a.level != "quiet" for a in rows)
        if not rows:
            return None
        method = "forecast model" if "forecast model" in rows[0].reason else "simple rule"
        return f"{busy} of {len(rows)} streets expected busier than usual ({method})"

    def _wanted(self, kind: str) -> list[str]:
        """Subscribers to briefings or digests, minus anyone who turned the Briefings switch off
        (Settings -> Notifications covers both summaries)."""
        off = self.store.muted("briefings")
        found = subscriptions.recipients(self.store, self._family(), kind)
        return [account_id for account_id in found if account_id not in off]

    def _briefings(self, now: datetime) -> int:
        sent = 0
        for event in self.calendar:
            first, last = min(event.nights), max(event.nights)
            opens = datetime.combine(first - timedelta(days=1), BRIEFING_AT)
            closes = datetime.combine(last + timedelta(days=1), time(4))
            if not opens <= now < closes:
                continue
            draft = briefings.briefing(event, self._busy(), self._tonight())
            for account_id in self._wanted("briefings"):
                key = f"briefing:{event.event_id}:{account_id}"
                mine = self._unsubscribable(account_id, "briefings", draft)
                sent += self.channel.deliver(account_id, mine, "briefing", key)
        return sent

    def _items(self, zone: Zone, start: datetime, end: datetime) -> list[digests.Item]:
        if not self.warehouse.exists():
            return []
        with duckdb.connect(str(self.warehouse), read_only=True, config=CONFIG) as con:
            try:
                rows = con.execute(
                    "select incident_type, severity_tier, occurred_from, lat, lon, street_objectid"
                    " from gold.incident_points where occurred_from >= ? and occurred_from < ?",
                    [start, end],
                ).fetchall()
            except duckdb.CatalogException:
                return []
        return [
            digests.Item(category(kind or ""), self.names.get(f"street_{objectid}"), at)
            for kind, tier, at, lat, lon, objectid in rows
            if tier not in ALERT_TIERS and _meters(zone.lat, zone.lon, lat, lon) <= zone.radius_m
        ]

    def _digests(self, now: datetime) -> int:
        if now.time() < DIGEST_AT:
            return 0
        end = datetime.combine(now.date(), DIGEST_AT)
        periods = [("daily", end - timedelta(days=1))]
        if now.weekday() == 0:
            periods.append(("weekly", end - timedelta(days=7)))
        sent = 0
        for account_id in self._wanted("digests"):
            for zone in self.store.zones(account_id):
                for period, start in periods:
                    key = f"digest:{period}:{end.date()}:{account_id}:{zone.name}"
                    if self.store.sent(key):
                        continue
                    draft = digests.digest(
                        period, zone.name, start, end, self._items(zone, start, end)
                    )
                    if draft:
                        mine = self._unsubscribable(account_id, "digests", draft)
                        sent += self.channel.deliver(account_id, mine, "digest", key)
        return sent

    def upcoming(self) -> dict[str, object]:
        """When the next briefing and the next digest are due (local wall time), for the console."""
        now = self.local(self.now())
        opens = sorted(
            (datetime.combine(min(e.nights) - timedelta(days=1), BRIEFING_AT), e.name)
            for e in self.calendar
        )
        briefing = next(((at, name) for at, name in opens if at > now), None)
        digest = datetime.combine(now.date(), DIGEST_AT)
        if digest <= now:
            digest += timedelta(days=1)
        return {
            "next_briefing": (
                {"event": briefing[1], "at": briefing[0].isoformat()} if briefing else None
            ),
            "next_digest": digest.isoformat(),
        }

    def tick(self) -> int:
        """Send whatever is due now; returns how many new messages landed."""
        now = self.local(self.now())
        sent = self._briefings(now) + self._digests(now)
        if sent:
            log.info("scheduler: %d new mailbox messages", sent)
        if self.push is not None and self.now() - self._receipts_at >= RECEIPTS_EVERY:
            self._receipts_at = self.now()
            self.push.check_receipts()  # dead phones are removed; counts feed the console
        flush = getattr(self.channel, "flush", None)  # real email: retry what the provider refused
        if flush is not None:
            flush()
        expired = self.store.expire_notes(datetime.now(UTC), self.notes_expiry_hours)
        if expired:
            log.info("scheduler: %d community notes expired", expired)
        self.store.expire_comments(datetime.now(UTC), self.comments_expiry_hours)
        old = self.store.expire_feedback(datetime.now(UTC))
        if old:
            log.info("scheduler: %d feedback entries past 90 days deleted", old)
        return sent

    async def run(
        self,
        every: float = 60.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        while True:
            self.tick()
            await sleep(every)
