"""alerts: decide (dry run over the real-only incidents), publish (confirmed incidents not yet
published -> SNS, or a local fan-out when no topic is configured), sync-directory, report
(delivery counts and latency from the ledger). Logs carry counts only."""

import argparse
import asyncio
import logging
import os
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import duckdb
from botocore.exceptions import BotoCoreError, ClientError

from campus_safety import events as calendar_events
from campus_safety.alerts import directory, events, followups, publish, snapshots
from campus_safety.alerts.ledger import LakeLedger, publish_key
from campus_safety.alerts.rules import Incident, decide
from campus_safety.lake import bronze
from campus_safety.lake.storage import LakeConfigError, open_lake
from campus_safety.official import campus, look, registry, weather, weather_archive
from campus_safety.official.common import LayoutError, error_kind
from campus_safety.official.ipaws import IpawsSource

log = logging.getLogger("alerts")
WAREHOUSE = Path("data", "warehouse", "warehouse.duckdb")
TOPIC_VAR = "ALERTS_TOPIC_ARN"
DUCKDB_CONFIG: dict[str, str | bool | int | float | list[str]] = {
    "memory_limit": "1GB",
    "threads": 2,
}
# Zones are location texts until Phase 3 geocodes them; news clusters carry confirmed.
INCIDENTS_SQL = (
    "select i.incident_id, i.source, coalesce(n.confirmed, i.source = 'official'),"
    " i.severity_tier, i.incident_type, i.location_text, i.zone_id, i.occurred_from,"
    " i.is_sensitive, i.injuries, coalesce(n.injection_suspected, false)"
    " from gold.incidents_real as i"
    " left join silver.news_incidents as n on n.cluster_id = i.source_record_id"
    " where i.date_reported >= $since"
)


def incidents(warehouse: Path, since: datetime) -> list[Incident]:
    if not warehouse.exists():
        raise LakeConfigError(f"no warehouse at {warehouse}; run make transform first")
    with duckdb.connect(str(warehouse), read_only=True, config=DUCKDB_CONFIG) as con:
        rows = con.execute(INCIDENTS_SQL, {"since": since.date()}).fetchall()
    found = []
    for (
        iid,
        source,
        confirmed,
        tier,
        kind,
        location,
        zone,
        at,
        sensitive,
        injuries,
        flagged,
    ) in rows:
        zones = tuple(z for z in (zone or location,) if z)
        found.append(
            Incident(
                iid,
                source,
                bool(confirmed),
                tier,
                kind or "",
                location,
                zones,
                at,
                bool(sensitive),
                injuries,
                quarantined=bool(flagged),
            )
        )
    return found


def dry_run(warehouse: Path, since: datetime) -> int:
    found = incidents(warehouse, since)
    routes = Counter(decide(i).route for i in found)
    reasons = Counter(decide(i).reason for i in found)
    log.info("%d incidents since %s: %s", len(found), since.date(), dict(sorted(routes.items())))
    for reason, n in reasons.most_common():
        log.info("  %5d  %s", n, reason)
    return 0


def publish_new(warehouse: Path, since: datetime) -> int:
    lake = open_lake(os.environ.get("LAKE_URI"))
    ledger = LakeLedger(lake)
    topic = os.environ.get(TOPIC_VAR)
    sns = None
    if topic:
        import boto3

        sns = boto3.client("sns")
    now = datetime.now(UTC)
    published = skipped = 0
    for incident in incidents(warehouse, since):
        decision = decide(incident)
        if decision.route != "alert":
            skipped += 1
            continue
        if not ledger.claim(publish_key(incident.incident_id, "alert"), now, incident.official_at):
            continue
        followups.record_facts(ledger, incident, now)
        snapshots.store_incident(lake, incident)
        event = events.IncidentConfirmed(
            incident.incident_id,
            "alert",
            decision.severity,
            incident.zone_ids,
            incident.source,
            (incident.incident_id,),
            now,
            incident.official_at,
        )
        if sns is not None:
            publish.publish(sns, topic or "", event)
        else:
            lake.put(f"alerts/outbox/{incident.incident_id}/alert.json", event.to_json().encode())
        published += 1
    where = "SNS" if sns is not None else "the lake outbox (no ALERTS_TOPIC_ARN)"
    log.info("%d events published to %s, %d incidents not alertable", published, where, skipped)
    return 0


def sync_directory(path: Path) -> int:
    entries = directory.load(path)
    lake = open_lake(os.environ.get("LAKE_URI"))
    snapshots.store_directory(lake, entries)
    log.info(
        "%d subscribers synced (%d test accounts)",
        len(entries),
        sum(e.subscriber.test_account for e in entries),
    )
    return 0


def report() -> int:
    lake = open_lake(os.environ.get("LAKE_URI"))
    ledger = LakeLedger(lake)
    published = ledger.claims("published/")
    delivered = ledger.claims("delivered/")
    per_channel = Counter(key.rsplit("/", 1)[1] for key in delivered)
    latencies = []
    for key in delivered:
        import json

        entry = json.loads(lake.get(f"alerts/{key}"))
        if entry.get("official_at"):
            sent = datetime.fromisoformat(entry["at"])
            official = datetime.fromisoformat(entry["official_at"])
            latencies.append((sent - official).total_seconds())
    log.info(
        "%d incidents published, %d deliveries %s",
        len(published),
        len(delivered),
        dict(per_channel),
    )
    if latencies:
        log.info(
            "official -> delivered: median %.1f s, max %.1f s over %d deliveries",
            statistics.median(latencies),
            max(latencies),
            len(latencies),
        )
    return 0


def sources_check(path: Path, fetch_once: str | None, env: Mapping[str, str] = os.environ) -> int:
    """Validate the campus config, list its alert sources and name missing secret variables
    (never their values). With fetch_once, read one source once without relaying anything."""
    try:
        config = campus.load(path)
    except campus.CampusConfigError as e:
        print(f"invalid campus config: {e}")
        return 1
    print(f"campus: {config.name} ({config.short_name}), {config.timezone}")
    theme, area = config.theme, config.map
    print(f"institution: {config.institution or config.short_name}")
    print(
        f"colors: {theme.primary} (contrast {look.contrast(theme.primary, look.CREAM):.1f}:1),"
        f" dark {theme.primary_dark} (contrast {look.contrast(theme.primary_dark, look.INK):.1f}:1)"
    )
    (south, west), (north, east) = area.service_area
    print(
        f"map: center {area.center[0]}, {area.center[1]};"
        f" service area {south}..{north}, {west}..{east}"
    )
    nights = calendar_events.Calendar.from_file(config.timezone, config.event_nights).nights
    print(f"event nights: {len(nights)} from {config.event_nights.name}")
    hosts = sorted({urlsplit(url).hostname or "" for _, url in config.resources})
    print(f"help links: {len(config.resources)} ({', '.join(hosts)})")
    if config.contacts:
        sources = sorted({urlsplit(source).hostname or "" for _, _, source in config.contacts})
        print(f"phone numbers: {len(config.contacts)} after 911 ({', '.join(sources)})")
        for label, tel, _ in config.contacts:
            print(f"  {label} {tel}")
    else:
        print("phone numbers: none (the app shows 911 only)")
    if not config.alert_sources:
        print("no alert sources configured (drills and replays are built in)")
    missing_any = False
    for source in config.alert_sources:
        missing = [n for n in registry.required_envs(source) if not env.get(n)]
        missing_any |= bool(missing) and source.enabled
        state = "enabled" if source.enabled else "disabled"
        note = f"  missing secret: {', '.join(missing)}" if missing else ""
        test = "  test accounts only" if source.test_only else ""
        print(f"{source.name:<24} {source.kind:<11} {state}{test}{note}")
    if fetch_once is None:
        return 1 if missing_any else 0
    return asyncio.run(_fetch_once(config, fetch_once, env))


async def _fetch_once(config: campus.CampusConfig, name: str, env: Mapping[str, str]) -> int:
    chosen = config.source(name)
    if chosen is None:
        print(f"no source named {name}")
        return 1
    if chosen.kind == "webhook":
        print(f"{name}: webhooks receive alerts; there is nothing to fetch")
        return 0
    one = campus.CampusConfig(config.id, config.name, config.short_name, config.timezone, (chosen,))
    built = registry.build(one, live=True, env=env)
    (entry,) = built.entries
    if entry.state != "on":
        print(f"{name}: not started ({entry.state})")
        return 1
    try:
        items = await entry.source.fetch_items()  # one read; nothing is relayed
    except Exception as e:  # report the kind only: messages may carry page text
        print(f"{name}: failed ({error_kind(e)})")
        return 1
    if items is None:
        print(f"{name}: unchanged since the last read")
        return 0
    health = entry.health
    issue = f", last error {health.last_error}" if health and health.last_error else ""
    if isinstance(entry.source, IpawsSource):  # the first read is the baseline: count the index
        listed = len(entry.source.kept)
        print(f"{name}: index lists {listed} warnings for this campus{issue}; nothing was sent")
        return 0
    print(f"{name}: read {len(items)} alerts{issue}; nothing was sent")
    return 0


def import_archive(
    source: Path,
    out: Path,
    since: datetime | None,
    limit: int | None,
    config_path: Path,
    env: Mapping[str, str] = os.environ,
) -> int:
    """Saved OpenFEMA IPAWS archive JSON (data/manual/fema/*.json) -> demo weather replays, through
    the live feed's parser, policy and area check. Prints counts only, never alert text."""
    config = campus.load(config_path)
    wx = next((s for s in config.alert_sources if s.kind == "ipaws"), None)
    if wx is None:
        print("no ipaws source in the campus config: nothing to match warnings against")
        return 1
    files = sorted(source.glob("*.json")) if source.is_dir() else [source]
    files = [f for f in files if f.is_file()]
    if not files:
        print(f"no saved archive files in {source}: save the OpenFEMA JSON there first")
        return 1
    lake = open_lake(env["LAKE_URI"]) if env.get("LAKE_URI") else None
    messages: list[str] = []
    for path in files:
        body = path.read_bytes()
        try:
            messages += weather_archive.cap_messages(body)
        except LayoutError as e:
            print(f"{path.name}: {e}")
            return 1
        if lake is not None:  # the saved file is the raw page: keep it like any other fetch
            bronze.write(
                lake,
                source=weather_archive.SOURCE,
                body=body,
                url=path.resolve().as_uri(),
                fetched_at=datetime.fromtimestamp(path.stat().st_mtime, UTC),
                http_status=None,
                run_id=bronze.new_run_id(),
                ext="json",
            )
    if since is not None and since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    codes = frozenset(wx.params.get("event_codes", weather.DEFAULT_EVENT_CODES))
    counties = frozenset(wx.params["county_codes"])
    kept, counts = weather_archive.select(messages, counties, config.map.service_area, codes, since)
    replays = weather_archive.group(kept)
    replays = replays[:limit] if limit else replays
    weather_archive.write(replays, out)
    print(f"read {len(messages)} messages from {len(files)} files; wrote {len(replays)} warnings")
    skipped = ", ".join(f"{k} {v}" for k, v in sorted(counts.items()) if k != "kept")
    print(f"skipped: {skipped or 'none'}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="alerts", description=__doc__)
    parser.add_argument("--warehouse", type=Path, default=WAREHOUSE)
    parser.add_argument("--since", type=datetime.fromisoformat, default=None, help="YYYY-MM-DD")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("decide", help="dry run: route counts, no sending")
    commands.add_parser("publish", help="publish events for alertable incidents not yet published")
    sync = commands.add_parser("sync-directory", help="subscribers.yaml -> lake JSON")
    sync.add_argument("--path", type=Path, default=directory.SUBSCRIBERS)
    commands.add_parser("report", help="published, delivered, latency")
    sources = commands.add_parser("sources", help="official alert sources in the campus config")
    checks = sources.add_subparsers(dest="action", required=True)
    check = checks.add_parser("check", help="validate config, list sources, name missing secrets")
    check.add_argument("--config", type=Path, default=campus.CONFIG)
    check.add_argument("--fetch-once", metavar="NAME", help="read one source once, send nothing")
    wx = commands.add_parser("weather", help="weather warnings (v22)")
    wx_actions = wx.add_subparsers(dest="action", required=True)
    archive = wx_actions.add_parser(
        "import-archive", help="saved OpenFEMA IPAWS archive JSON -> demo weather replays"
    )
    archive.add_argument("--from", dest="source", type=Path, default=weather_archive.MANUAL_DIR)
    archive.add_argument("--out", type=Path, default=weather_archive.OUT)
    archive.add_argument("--since", type=datetime.fromisoformat, default=None, help="YYYY-MM-DD")
    archive.add_argument("--limit", type=int, default=None, help="at most this many warnings")
    archive.add_argument("--config", type=Path, default=campus.CONFIG)
    args = parser.parse_args(argv)
    if args.command == "sources":
        return sources_check(args.config, args.fetch_once)
    if args.command == "weather":
        return import_archive(args.source, args.out, args.since, args.limit, args.config)
    since = args.since or datetime.now(UTC)
    if since.tzinfo is None:
        since = since.replace(tzinfo=UTC)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.command == "decide":
            return dry_run(args.warehouse, since)
        if args.command == "publish":
            return publish_new(args.warehouse, since)
        if args.command == "sync-directory":
            return sync_directory(args.path)
        return report()
    except (
        LakeConfigError,
        ClientError,
        BotoCoreError,
        duckdb.Error,
        directory.DirectoryError,
    ) as e:
        log.error("%s", e)
        return 1
