"""Real past weather warnings for demo replays (v22), from OpenFEMA's IpawsArchivedAlerts.

www.fema.gov answered robots.txt with 403 on 2026-12-01, so nothing here fetches it: the owner
saves the API's JSON in a browser into data/manual/fema/ (as for the federal Clery files). Each
record's originalMessage (CAP XML) passes the same parser, weather policy and area check as the
live feed, so codes that describe people never reach the output. Messages are grouped into one
warning per references chain and written to data/manual/weather_replays.yaml: the CAP XML of each
step plus a title. Counts are reported, never alert text.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml

from campus_safety import events
from campus_safety.official import cap, weather
from campus_safety.official.common import Item, LayoutError

MANUAL_DIR = Path("data/manual/fema")
OUT = Path("data/manual/weather_replays.yaml")
RECORDS = "IpawsArchivedAlerts"
SOURCE = "openfema_ipaws_archive"


@dataclass(frozen=True)
class WeatherReplay:
    id: str
    title: str  # "Real NWS warning, Monroe, IN, Apr 2, 2026"
    summary: str  # "Tornado Warning from NWS Indianapolis IN: 2 messages"
    steps: tuple[str, ...]  # CAP XML, oldest first


def cap_messages(data: bytes | str) -> list[str]:
    """The CAP XML of every record in an OpenFEMA response (or a bare list of records)."""
    try:
        found = json.loads(data)
    except ValueError as e:
        raise LayoutError("not JSON") from e
    rows = found.get(RECORDS) if isinstance(found, dict) else found
    if not isinstance(rows, list):
        raise LayoutError(f"no {RECORDS} list")
    messages = []
    for row in rows:
        xml = row.get("originalMessage") if isinstance(row, dict) else None
        if not isinstance(xml, str) or not xml.strip():
            raise LayoutError("record without originalMessage")
        messages.append(xml)
    return messages


def select(
    messages: Iterable[str],
    county_codes: frozenset[str],
    box: weather.Box,
    event_codes: frozenset[str] = weather.DEFAULT_EVENT_CODES,
    since: datetime | None = None,
) -> tuple[list[tuple[Item, str]], Counter[str]]:
    """Messages that pass the live feed's rules, each once (by identifier), with skip counts."""
    counts: Counter[str] = Counter()
    kept: dict[str, tuple[Item, str]] = {}
    for xml in messages:
        try:
            item = cap.parse(xml)
        except LayoutError:
            counts["layout"] += 1
            continue
        if item is None:
            counts["not_relayed_status"] += 1
            continue
        if since is not None and item.sent_at is not None and item.sent_at < since:
            counts["before_since"] += 1
            continue
        decision = weather.allowed(item, event_codes)
        if decision.item is None:
            counts[decision.note or "skipped"] += 1
            continue
        if not weather.in_area(item, county_codes, box):
            counts["outside_area"] += 1
            continue
        if item.external_id in kept:
            counts["duplicate"] += 1
            continue
        kept[item.external_id] = (item, xml)
    counts["kept"] = len(kept)
    return list(kept.values()), counts


def _area(xml: str) -> str:
    root = cap.safe_xml(xml)
    ns = root.tag[1 : root.tag.index("}")]
    found = root.find(f"{{{ns}}}info/{{{ns}}}area/{{{ns}}}areaDesc")
    return (found.text or "").strip() if found is not None else ""


def _day(at: datetime | None) -> str:
    if at is None:
        return "date unknown"
    local = at.astimezone(events.LOCAL)
    return f"{local:%b} {local.day}, {local.year}"


def group(kept: Sequence[tuple[Item, str]]) -> list[WeatherReplay]:
    """One replay per warning: a message joins the warning its references name, oldest first."""
    floor = datetime.min.replace(tzinfo=UTC)
    ordered = sorted(kept, key=lambda pair: pair[0].sent_at or floor)
    owner: dict[str, str] = {}
    chains: dict[str, list[tuple[Item, str]]] = {}
    for item, xml in ordered:
        chain = next((owner[r] for r in item.references if r in owner), item.external_id)
        owner[item.external_id] = chain
        chains.setdefault(chain, []).append((item, xml))
    replays = []
    for chain, steps in chains.items():
        first = steps[0][0]
        area = _area(steps[0][1]) or "the campus county"
        event = next((i.event for i, _ in steps if i.event), "Weather warning")
        sender = next(
            (i.sender_name for i, _ in steps if i.sender_name), "the National Weather Service"
        )
        count = f"{len(steps)} message{'s' if len(steps) != 1 else ''}"
        replays.append(
            WeatherReplay(
                id="nws-" + hashlib.sha256(chain.encode()).hexdigest()[:10],
                title=f"Real NWS warning, {area}, {_day(first.sent_at)}",
                summary=f"{event} from {sender}: {count}",
                steps=tuple(xml for _, xml in steps),
            )
        )
    return replays


def write(replays: Sequence[WeatherReplay], path: Path = OUT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = [
        {"id": r.id, "title": r.title, "summary": r.summary, "steps": list(r.steps)}
        for r in replays
    ]
    path.write_text(yaml.safe_dump({"warnings": entries}, sort_keys=False, allow_unicode=True))


def load(path: Path = OUT) -> list[WeatherReplay]:
    if not path.exists():
        return []
    entries = (yaml.safe_load(path.read_text()) or {}).get("warnings", [])
    return [
        WeatherReplay(str(e["id"]), str(e["title"]), str(e["summary"]), tuple(e["steps"]))
        for e in entries
        if e.get("steps")
    ]
