"""Demo accounts (all test accounts), links, watch zones, and activity levels."""

import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from campus_safety import events
from demo_server import activity
from demo_server.store import Account, Store, Zone

ROOT = Path(__file__).resolve().parents[3]

ACCOUNTS = [
    Account("student_sam", "student", "Sam", True),
    Account("student_alex", "student", "Alex", True),
    Account("parent_mom", "parent", "Mom", True),
    Account("parent_dad", "parent", "Dad", True),
    Account("console", "console", "IUPD demo console", True),
]
LINKS = [("parent_mom", "student_sam", "Mom"), ("parent_dad", "student_alex", "Dad")]
ZONES = {
    "parent_mom": [
        Zone("Kirkwood Avenue", 39.16657, -86.5305, 350),
        Zone("Campus core", 39.16850, -86.5215, 700),
    ],
    "parent_dad": [Zone("Campus core", 39.16850, -86.5215, 700)],
}

log = logging.getLogger(__name__)

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
LOCAL_ORIGINS = ("http://localhost:3100", "http://127.0.0.1:3100")


class SettingsError(ValueError):
    """An environment setting is unusable; the message names the variable, never a secret."""


def parse_origins(value: str | None) -> tuple[str, ...]:
    """DEMO_ORIGINS: comma-separated site origins the browser may call from. https only, except
    the local console (http://localhost or 127.0.0.1 with a port). Unset: the local console."""
    if not value or not value.strip():
        return LOCAL_ORIGINS
    found = []
    for raw in value.split(","):
        origin = raw.strip().rstrip("/")
        if not origin:
            continue
        local = re.fullmatch(r"http://(localhost|127\.0\.0\.1)(:\d{1,5})?", origin)
        if not (local or re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d{1,5})?", origin)):
            raise SettingsError("DEMO_ORIGINS: each origin must be https://host (or local http)")
        found.append(origin)
    if not found:
        raise SettingsError("DEMO_ORIGINS: no origins listed")
    return tuple(found)


HOSTED_NEEDS = (
    "A hosted server needs AUTH_MODE=supabase and DEMO_DATABASE_URL: demo logins never run on the"
    " internet."
)


def _port(value: str | None) -> int:
    if not value:
        return 8100
    if not value.isdigit() or not 0 < int(value) < 65536:
        raise SettingsError("DEMO_PORT: must be a port number")
    return int(value)


def _data(bundled: str, local: str) -> Path:
    """A read-only data path: inside DEMO_DATA_DIR (bundle layout) when set, else the repo's."""
    folder = os.environ.get("DEMO_DATA_DIR")
    return Path(folder) / bundled if folder else ROOT / local


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("DEMO_DATA_DIR") or ROOT / "data" / "demo")
    )
    # Where the server listens and which sites may call it (v23). Defaults: the local demo.
    host: str = field(default_factory=lambda: os.environ.get("DEMO_HOST") or "127.0.0.1")
    port: int = field(default_factory=lambda: _port(os.environ.get("DEMO_PORT")))
    origins: tuple[str, ...] = field(
        default_factory=lambda: parse_origins(os.environ.get("DEMO_ORIGINS"))
    )
    # Read-only data. With DEMO_DATA_DIR (a hosted server's unpacked `make server-bundle`) it all
    # comes from that folder; otherwise from the repo's data/ as on the Mac.
    warehouse: Path = field(
        default_factory=lambda: _data("warehouse.duckdb", "data/warehouse/warehouse.duckdb")
    )
    manual: Path = field(
        default_factory=lambda: _data(
            "manual/demo_incidents.yaml", "data/manual/demo_incidents.yaml"
        )
    )
    # Real past NWS warnings (alerts weather import-archive); default: beside `manual`.
    weather_replays: Path | None = None
    tiles: Path = field(default_factory=lambda: _data("tiles", "data/demo/tiles"))
    gaps: Path = ROOT / "configs" / "gaps.yaml"
    rag_index: Path = field(
        default_factory=lambda: _data("rag/index.duckdb", "data/rag/index.duckdb")
    )
    lake_uri: str = field(  # raw copies of fetched pages; a hosted server keeps its own
        default_factory=lambda: os.environ.get("DEMO_LAKE_URI") or (ROOT / "data" / "lake").as_uri()
    )
    live_feed: bool = False
    # The campus and its alert sources (configs/campus.yaml unless CAMPUS_CONFIG names another).
    campus_config: Path = field(
        default_factory=lambda: Path(
            os.environ.get("CAMPUS_CONFIG") or ROOT / "configs" / "campus.yaml"
        )
    )
    replay_speed: float = 60.0
    # Postgres (Supabase) when set; a secret, so never shown in repr or logs.
    database_url: str | None = field(
        default_factory=lambda: os.environ.get("DEMO_DATABASE_URL") or None, repr=False
    )

    # Sign-in: "demo" (own links to the in-app mailbox) or "supabase" (Supabase Auth magic links).
    auth_mode: str = field(default_factory=lambda: os.environ.get("AUTH_MODE", "demo") or "demo")
    supabase_url: str = field(default_factory=lambda: os.environ.get("SUPABASE_URL", ""))
    # Messages: "mailbox" (the in-app mailbox only) or "smtp" (also real email; SMTP_* settings).
    email_mode: str = field(
        default_factory=lambda: os.environ.get("EMAIL_MODE", "mailbox") or "mailbox"
    )
    # Push to closed apps: "off" (default) or "expo" (Expo's service; EXPO_ACCESS_TOKEN optional).
    push_mode: str = field(default_factory=lambda: os.environ.get("PUSH_MODE", "off") or "off")
    console_allowlist: Path = ROOT / "configs" / "console_allowlist.yaml"
    # Sign-up (v23): "invite" (only invited emails may create an account) or "open". Unset: invite
    # when hosted, open on the local demo. Invited = a parent's pending invite (student role) or
    # listed in pilot_invites (local, gitignored; any role).
    signup_mode: str = field(default_factory=lambda: os.environ.get("SIGNUP_MODE", "") or "")
    pilot_invites: Path = ROOT / "configs" / "pilot_invites.yaml"
    supabase_service_key: str | None = field(  # admin API (delete account); a secret
        default_factory=lambda: os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or None, repr=False
    )
    supabase_jwt_secret: str | None = field(
        default_factory=lambda: os.environ.get("SUPABASE_JWT_SECRET") or None, repr=False
    )

    @property
    def local(self) -> bool:
        """Listening on this machine only (the local demo)."""
        return self.host in LOCAL_HOSTS

    @property
    def hosted(self) -> bool:
        """Reachable from the internet: a public bind, or a public (https) site allowed to call it
        (behind a proxy the bind stays local). No demo logins or personas when hosted."""
        return not self.local or any(o.startswith("https://") for o in self.origins)

    @property
    def invite_only(self) -> bool:
        return self.signup_mode == "invite" or (not self.signup_mode and self.hosted)

    @property
    def db(self) -> Path | str:
        return self.database_url or self.data_dir / "demo.sqlite3"


def pilot_testers(path: Path) -> frozenset[str]:
    """`test_emails:` in the pilot invite list: these may sign up and get test accounts, which
    receive drills and replays (v23). Lower-cased; none without the file."""
    if not path.is_file():
        return frozenset()
    data = yaml.safe_load(path.read_text()) or {}
    found = data.get("test_emails") or []
    return frozenset(str(e).strip().lower() for e in found if str(e).strip())


def console_emails(path: Path) -> frozenset[str]:
    """Lower-cased addresses in an `emails:` list file (the console allowlist, the pilot invite
    list); none without the file."""
    if not path.is_file():
        return frozenset()
    data = yaml.safe_load(path.read_text()) or {}
    return frozenset(str(e).strip().lower() for e in data.get("emails") or [] if str(e).strip())


def seed(
    store: Store,
    settings: Settings,
    now: datetime | None = None,
    geojson: dict[str, Any] | None = None,
) -> None:
    if not settings.hosted and not store.accounts():  # demo personas: never on a hosted server
        for account in ACCOUNTS:
            store.add_account(account)
        for parent, student, label in LINKS:
            store.link(parent, student, label)
        for account_id, zones in ZONES.items():
            for zone in zones:
                store.add_zone(account_id, zone)
    geojson = geojson or activity.load_segments(settings.warehouse)
    found = activity.segments(geojson)
    manual = activity.manual_incidents(settings.manual)
    if activity.is_generated(geojson):
        incidents = activity.point_incidents(settings.warehouse)
        incidents += activity.translate(manual, activity.load_geojson(), geojson)
    else:
        incidents = activity.warehouse_incidents(settings.warehouse, found) + manual
    current = events.local(now or datetime.now(events.LOCAL))
    rows = activity.levels([s.id for s in found], incidents, current, events.event_nights())
    if activity.is_generated(geojson):
        rows += activity.tonight_rows(settings.warehouse, geojson, events.night_of(current))
    store.replace_activity(rows)
    log.info("activity from %d incidents on %d segments", len(incidents), len(found))
