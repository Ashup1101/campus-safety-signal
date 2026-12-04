"""Alert threads: one card per incident.

The first alert of a source opens a thread; later alerts from that source join it while its last
update is under THREAD_GAP old; the source's own all-clear word closes it (Rave "Normal", CAP
"Cancel", or the words set in the campus config). An all-clear with
no open thread opens and closes its own. Each replay run is its own source (external ids look like
"<replay>:<run>#<step>"), so two plays of one night never share a card.

Weather warnings (v22, CAP from IPAWS) thread by identifier instead: a message whose references
name an identifier in an open thread joins it (an Update or a Cancel); otherwise it opens its own
thread, so two warnings from one source are two cards.

Open threads live in memory; after a restart `restore` reopens them from the stored alerts, so a
later update or all-clear still lands on the card people see as live.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from campus_safety.official.alerts import OfficialAlert

THREAD_GAP = timedelta(hours=6)
# Words the app reads as a closed card from any source (its CLOSING list); used after a restart
# for a stored source the campus config no longer names. "Expired" is the server's own close.
STORED_CLOSING = ("Normal", "Cancel", "Expired")


@dataclass
class _Open:
    id: str
    last: datetime


def by_identifier(alert: OfficialAlert) -> bool:
    """CAP warnings that thread by identifier and references (IPAWS)."""
    return alert.kind == "ipaws" and bool(alert.external_id)


def thread_key(alert: OfficialAlert) -> str:
    if alert.kind == "replay" and alert.external_id:
        return f"replay:{alert.external_id.split('#', 1)[0]}"
    return alert.source


def _says(status: str, words: Iterable[str]) -> bool:
    return any(status.strip().lower() == word.strip().lower() for word in words)


def closes(alert: OfficialAlert) -> bool:
    return _says(alert.status, alert.all_clear_words)


class Threads:
    def __init__(self) -> None:
        self._open: dict[str, _Open] = {}
        self._keys: dict[str, str] = {}  # CAP identifier -> key of the open thread it is in

    def _key(self, alert: OfficialAlert) -> str:
        if not by_identifier(alert):
            return thread_key(alert)
        for ref in alert.references:
            key = self._keys.get(ref)
            if key in self._open:
                return key
        return f"cap:{alert.source}:{alert.external_id}"

    def assign(self, alert: OfficialAlert, now: datetime) -> tuple[str, bool]:
        """The thread this alert belongs to, and whether it closes that thread."""
        key = self._key(alert)
        if by_identifier(alert) and alert.external_id:
            self._keys[alert.external_id] = key
        current = self._open.get(key)
        if current is None or now - current.last > THREAD_GAP:
            current = _Open(uuid.uuid4().hex[:12], now)
            self._open[key] = current
        current.last = now
        if closes(alert):
            del self._open[key]
            self._keys = {i: k for i, k in self._keys.items() if k != key}
            return current.id, True
        return current.id, False

    def restore(
        self,
        rows: Iterable[Mapping[str, object]],
        now: datetime,
        words: Mapping[str, tuple[str, ...]],
    ) -> dict[str, bool]:
        """Reopen, after a restart, the threads whose stored alerts (oldest first) leave them open:
        latest alert under THREAD_GAP old and not its source's all-clear (`words` by source name).
        Returns open thread id -> test accounts only. Replay runs stay closed: run numbers start
        again after a restart, so a new run must never join an old card."""
        by_thread: dict[str, list[Mapping[str, object]]] = {}
        for row in rows:
            if row["kind"] != "replay":
                by_thread.setdefault(str(row["thread_id"]), []).append(row)
        live: dict[str, bool] = {}
        for thread_id, alerts in sorted(
            by_thread.items(), key=lambda t: str(t[1][-1]["received_at"])
        ):
            first, latest = alerts[0], alerts[-1]
            source = str(latest["source"])
            last = datetime.fromisoformat(str(latest["received_at"]))
            clear = (*words.get(source, STORED_CLOSING), "Expired")
            if now - last > THREAD_GAP or _says(str(latest["status"]), clear):
                continue
            identifier = first["kind"] == "ipaws" and first["external_id"]
            key = f"cap:{source}:{first['external_id']}" if identifier else source
            if key in self._open:  # an older thread of the same source: the newer one wins
                live.pop(self._open[key].id, None)
            self._open[key] = _Open(thread_id, last)
            if identifier:
                self._keys.update({str(a["external_id"]): key for a in alerts if a["external_id"]})
            live[thread_id] = bool(latest["test_only"])
        return live

    def close(self, thread_id: str) -> None:
        """Forget an open thread closed from outside (a weather warning that expired)."""
        for key in [k for k, o in self._open.items() if o.id == thread_id]:
            del self._open[key]
            self._keys = {i: k for i, k in self._keys.items() if k != key}
