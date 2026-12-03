"""Demo-only official alert sources: console drills and replays of past nights.

Both reach test accounts only (OfficialAlert.test_only) and always say so in the text: every drill
message starts with "DRILL", every replay message with "RECONSTRUCTION". Replays use IU's real alert
texts and times from data/manual/demo_incidents.yaml, with suspect descriptions removed (a replay
is a history view).

Weather replays (v22) are real past NWS warnings from data/manual/weather_replays.yaml (made by
`alerts weather import-archive`). Each step is the CAP message itself and goes through the live
parser and weather policy; its end time is moved to demo time, so the card closes Expired (or
Cancelled) on its own, at demo speed.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from campus_safety import events
from campus_safety.official import cap, weather, weather_archive
from campus_safety.official.alerts import OfficialAlert, QueueSource
from campus_safety.official.descriptors import strip_descriptors

DRILL_TEXT = "Shelter in place, avoid Kirkwood Avenue."
ALL_CLEAR_TEXT = "All clear. The drill is over."
REPLAY_SPEED = 60.0  # one minute of the real night per second


def _utc_now() -> datetime:
    return datetime.now(UTC)


class DrillSource(QueueSource):
    def __init__(self, now: Callable[[], datetime] = _utc_now) -> None:
        super().__init__("drill", "drill")
        self._now = now

    def drill(self, text: str = DRILL_TEXT) -> None:
        self._push(text, "Severe")

    def all_clear(self) -> None:
        self._push(ALL_CLEAR_TEXT, "Normal")

    def _push(self, text: str, status: str) -> None:
        self.push(
            OfficialAlert(
                source="drill",
                kind="drill",
                text=f"DRILL: {text}",
                verification="drill",
                official_at=self._now(),
                status=status,
            )
        )


@dataclass(frozen=True)
class ReplayStep:
    sent_at: datetime  # local wall time, as IU published it
    status: str
    text: str
    cap: str | None = None  # weather replays: the CAP message, read like the live feed


@dataclass(frozen=True)
class Replay:
    id: str
    title: str
    summary: str
    sources: tuple[str, ...]
    steps: tuple[ReplayStep, ...]


def load_replays(path: Path) -> dict[str, Replay]:
    if not path.exists():
        return {}
    replays = {}
    for entry in (yaml.safe_load(path.read_text()) or {}).get("incidents", []):
        steps = tuple(
            ReplayStep(a["sent_at"], str(a["status"]), strip_descriptors(str(a["text"])))
            for a in entry.get("alerts", [])
        )
        if steps:
            replays[entry["id"]] = Replay(
                id=str(entry["id"]),
                title=str(entry["title"]),
                summary=str(entry["summary"]),
                sources=tuple(entry.get("sources", [])),
                steps=tuple(sorted(steps, key=lambda s: s.sent_at)),
            )
    return replays


def load_weather_replays(path: Path) -> dict[str, Replay]:
    """Real past NWS warnings saved by the archive import; steps keep their CAP messages."""
    replays = {}
    for found in weather_archive.load(path):
        steps = []
        for xml in found.steps:
            item = cap.parse(xml)
            if item is None or item.sent_at is None:
                continue
            local = item.sent_at.astimezone(events.LOCAL).replace(tzinfo=None)
            steps.append(ReplayStep(local, item.status, item.text, xml))
        if steps:
            replays[found.id] = Replay(found.id, found.title, found.summary, (), tuple(steps))
    return replays


def _sent_label(at: datetime) -> str:
    return f"{at:%b} {at.day}, {at.year}, {at.hour % 12 or 12}:{at:%M %p}"


class ReplaySource(QueueSource):
    def __init__(
        self,
        replays: dict[str, Replay],
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        super().__init__("replay", "replay")
        self.replays = replays
        self._sleep = sleep
        self._now = now
        self._runs = 0

    async def play(self, replay_id: str, speed: float = REPLAY_SPEED) -> None:
        replay = self.replays[replay_id]
        self._runs += 1
        run = self._runs  # each run is its own alert thread (threads.thread_key)
        previous = replay.steps[0].sent_at
        started = self._now()
        for index, step in enumerate(replay.steps):
            await self._sleep((step.sent_at - previous).total_seconds() / speed)
            previous = step.sent_at
            if step.cap is not None:
                found = self._weather(replay, step, started, speed, f"{replay_id}:{run}#{index}")
                if found is not None:
                    self.push(found)
                continue
            self.push(
                OfficialAlert(
                    source="replay",
                    kind="replay",
                    text=f"RECONSTRUCTION (IU alert sent {_sent_label(step.sent_at)}): {step.text}",
                    verification="reconstruction",
                    official_at=step.sent_at.replace(tzinfo=events.LOCAL),
                    status=step.status,
                    external_id=f"{replay_id}:{run}#{index}",
                    link=replay.sources[0] if replay.sources else None,
                )
            )

    def _weather(
        self, replay: Replay, step: ReplayStep, started: datetime, speed: float, external_id: str
    ) -> OfficialAlert | None:
        """A replayed NWS warning step: the live parser and policy, test accounts only, and its end
        time moved to demo time so the card closes on its own."""
        item = cap.parse(step.cap or "")
        decision = weather.allowed(item) if item is not None else None
        if item is None or decision is None or decision.item is None:
            return None
        first = replay.steps[0].sent_at
        ends = None
        if item.expires is not None:
            real = item.expires.astimezone(events.LOCAL).replace(tzinfo=None) - first
            ends = started + timedelta(seconds=real.total_seconds() / speed)
        return OfficialAlert(
            source="replay",
            kind="replay",
            text=f"RECONSTRUCTION (NWS warning sent {_sent_label(step.sent_at)}): "
            f"{decision.item.text}",
            verification="reconstruction",
            official_at=item.sent_at,
            status=item.status,
            external_id=external_id,
            link=item.link,
            all_clear_words=(cap.CANCEL, "Normal"),
            category="weather",
            event=item.event,
            sender_name=item.sender_name,
            expires_at=ends,
            polygons=item.polygons,
        )
