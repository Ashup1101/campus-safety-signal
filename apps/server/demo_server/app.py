"""The demo HTTP + WebSocket API. Binds to 127.0.0.1 only; demo logins only (test accounts)."""

import asyncio
import contextlib
import functools
import json
import logging
import math
import os
import re
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from campus_safety import busy, events
from campus_safety.alerts.rules import Draft
from campus_safety.geo.place import distance_to_lines
from campus_safety.lake.storage import open_lake
from campus_safety.notes import config as notes_config
from campus_safety.notes.filter import contact_details
from campus_safety.official import campus, registry
from campus_safety.official.alerts import OfficialAlertSource
from campus_safety.official.common import Health, source_state
from demo_server import (
    activity,
    ask,
    auth,
    comments_api,
    consents,
    console_api,
    errors,
    hooks,
    limits,
    logs,
    notes_api,
    points,
    push,
    push_api,
    sessions,
    subscriptions,
    supabase_auth,
    surveys,
    tonight_model,
)
from demo_server.area import area_for
from demo_server.coverage import coverage
from demo_server.email_channel import EmailChannel, EmailSettings
from demo_server.hub import Clock, Hub
from demo_server.mailbox import MailboxChannel
from demo_server.scheduler import Scheduler
from demo_server.seed import (
    HOSTED_NEEDS,
    Settings,
    SettingsError,
    console_emails,
    pilot_testers,
    seed,
)
from demo_server.sources import DrillSource, ReplaySource, load_replays, load_weather_replays
from demo_server.store import NOTIFICATION_KINDS, Account, Store, Zone
from demo_server.supabase_auth import Session, SessionError, Verifier

# The web app runs on 3100 (3000 is often taken by other local projects).
log = logging.getLogger(__name__)
_VERSION_FILE = Path(__file__).resolve().parents[3] / "VERSION"  # written by make deploy-server
VERSION = os.environ.get("DEMO_VERSION") or (
    _VERSION_FILE.read_text().strip() if _VERSION_FILE.is_file() else "dev"
)
INVITE_ONLY = (
    "This pilot is invite only. Ask the person who invited you to check your email address."
)
EXPIRY_CHECK_SECONDS = 30.0  # weather warnings: how often ended ones are closed


class Login(BaseModel):
    account_id: str


class Drill(BaseModel):
    action: Literal["drill", "all_clear"]


class Signup(BaseModel):
    email: str
    role: Literal["student", "parent"]
    display_name: str


class Signin(BaseModel):
    email: str


class OkAnswer(BaseModel):
    token: Annotated[str, Field(min_length=10, max_length=100)]
    answer: Literal["ok", "call_me"]


class RoleChoice(BaseModel):
    role: Literal["student", "parent"]
    display_name: Annotated[str, Field(min_length=1, max_length=40)]


EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
LINKS_PER_HOUR = 5
WEB = "http://localhost:3100"


class ZoneBody(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    lat: Annotated[float, Field(ge=-90, le=90)]  # inside the campus service area (checked)
    lon: Annotated[float, Field(ge=-180, le=180)]
    radius_m: Annotated[int, Field(ge=100, le=2000)]


MAX_ZONES = 5
AREA_M = 400.0


REPORTS_OFF = "Crowded reports are switched off."
NOT_NEAR_A_PLACE = "You're not at a place we count right now, so nothing was sent."
DEMO_CROWD = "demo-crowd-"  # made-up reporters from the local demo helper (never real accounts)
DEMO_CROWD_MAX = 20


def refusal_words(refused: busy.Refusal) -> str:
    """A refused Crowded here report, in words, with the wait rounded up to whole minutes."""
    minutes = max(1, math.ceil(refused.wait.total_seconds() / 60))
    wait = f"{minutes} minute{'' if minutes == 1 else 's'}"
    if refused.reason == "too_soon":
        return f"You already reported. You can report again in {wait}."
    times = busy.REPORTS_PER_HOUR
    return f"You've reported {times} times this hour. You can report again in {wait}."


class DemoCrowd(BaseModel):
    area: Annotated[str, Field(min_length=1, max_length=80)]
    people: Annotated[int, Field(ge=1, le=DEMO_CROWD_MAX)] = 5


class Here(BaseModel):
    lat: Annotated[float, Field(ge=-90, le=90)]  # inside the campus service area (checked)
    lon: Annotated[float, Field(ge=-180, le=180)]


class FeedbackBody(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=1000)]


class Question(BaseModel):
    question: Annotated[str, Field(min_length=1, max_length=500)]


class Invite(BaseModel):
    student_email: str
    relationship: str | None = None  # mother | father | guardian | own words


RELATIONSHIPS = {
    "mother": "Mom",
    "mom": "Mom",
    "father": "Dad",
    "dad": "Dad",
    "guardian": "Guardian",
}
OWN_WORDS = re.compile(r"^[A-Za-z][A-Za-z .'-]{0,29}$")


def relationship_label(value: str | None) -> str | None:
    """The label the student sees; None means "use the parent's name". Raises ValueError for text
    that is not a short plain phrase (no digits, links or symbols)."""
    if value is None:
        return None
    text = " ".join(value.split())
    if text.lower() in RELATIONSHIPS:
        return RELATIONSHIPS[text.lower()]
    if not OWN_WORDS.match(text):
        raise ValueError("relationship")
    return text


class ClockPreset(BaseModel):
    preset: Literal["live", "late_night", "event_night"]


def create_app(
    settings: Settings | None = None, source_options: registry.Options | None = None
) -> FastAPI:
    """The demo app. source_options passes extra constructor arguments to configured alert
    sources by name (tests inject fake fetchers and mail clients this way)."""
    settings = settings or Settings()
    logs.install()  # sign-in tokens ride in the socket URL: never in a log line
    if settings.hosted and (settings.auth_mode != "supabase" or not settings.database_url):
        raise SettingsError(HOSTED_NEEDS)
    store = Store(settings.db)
    geojson = activity.load_segments(settings.warehouse)  # one read: names and levels agree
    seed(store, settings, geojson=geojson)
    names = {f["properties"]["id"]: f["properties"]["name"] for f in geojson["features"]}
    campus_config = campus.load(settings.campus_config)  # an invalid file stops start-up here
    calendar = events.Calendar.from_file(campus_config.timezone, campus_config.event_nights)
    hub = Hub(store, Clock(nights=calendar.nights, calendar=calendar), names)
    hub.institution = campus_config.institution or campus_config.short_name
    hub.restore_threads({s.name: s.all_clear_words for s in campus_config.alert_sources})
    busy_places = busy.BusyPlaces(busy.street_lines(geojson), campus_config.busy_areas, names)
    hub.busy = busy_places

    def crowd_reports_on() -> bool:
        """Crowded here reports: on unless the campus config or the IUPD switch turned them off."""
        return campus_config.crowd_reports and store.setting("crowd_reports_enabled", "on") == "on"

    busy_places.reports_enabled = crowd_reports_on()

    def clear_demo_crowd() -> int:
        """Forget every demo helper reporter (and its limits); how many had a live report."""
        removed = 0
        for i in range(DEMO_CROWD_MAX):
            removed += busy_places.reports.place(f"{DEMO_CROWD}{i}") is not None
            busy_places.reports.forget(f"{DEMO_CROWD}{i}")
        return removed

    if settings.push_mode == "expo":  # closed apps hear alerts too; off by default
        sender = push.ExpoPushSender(os.environ.get("EXPO_ACCESS_TOKEN") or None)
        hub.push = push.PushChannel(store, sender, lambda: datetime.now(UTC))
    # EMAIL_MODE=smtp: every message also goes out by real email; the mailbox keeps a copy.
    channel = (
        EmailChannel(store, EmailSettings.from_env())
        if settings.email_mode == "smtp"
        else MailboxChannel(store)
    )
    scheduler = Scheduler(
        store,
        channel,
        settings.warehouse,
        names,
        calendar.events,
        hub.clock.now,
        local=calendar.local,
    )
    notes_rules = notes_config.load()
    scheduler.notes_expiry_hours = notes_rules.expiry_hours
    scheduler.comments_expiry_hours = notes_rules.comments.expiry_hours
    scheduler.push = hub.push
    drills = DrillSource()
    weather_path = settings.weather_replays or settings.manual.parent / "weather_replays.yaml"
    replays = ReplaySource({**load_replays(settings.manual), **load_weather_replays(weather_path)})
    lake = open_lake(settings.lake_uri) if settings.live_feed else None
    configured = registry.build(
        campus_config,
        live=settings.live_feed,
        lake=lake,
        options=source_options,
        calendar=calendar,
    )
    sources: list[OfficialAlertSource] = [drills, replays, *configured.running]
    watcher, webhooks = configured.watcher, configured.webhooks
    for hook in webhooks.values():  # duplicate ids are checked against stored alerts too
        hook.known = functools.partial(store.has_alert, hook.name)
    tokens: dict[str, str] = {}

    async def relay(source: OfficialAlertSource) -> None:
        async for alert in source.alerts():
            await hub.publish(alert)

    async def retry_auth_deletions(every: float = 600.0) -> None:
        while True:
            await asyncio.to_thread(
                supabase_auth.retry_deletions,
                store,
                settings.supabase_url,
                settings.supabase_service_key or "",
            )
            await asyncio.sleep(every)

    async def expire_warnings(every: float = EXPIRY_CHECK_SECONDS) -> None:
        """Weather warnings end by expiring: close their cards once the end time passes."""
        while True:
            try:
                await hub.expire(datetime.now(UTC))
            except Exception as e:  # one bad check never stops the loop
                log.warning("expiry check failed: %s", type(e).__name__)
            await asyncio.sleep(every)

    async def refresh_busy(every: float = busy.REFRESH_SECONDS) -> None:
        """Busy now: the busy list to open screens every 3 minutes when it changed."""
        while True:
            await asyncio.sleep(every)
            try:
                await hub.broadcast_busy()
            except Exception as e:  # one bad refresh never stops the loop
                log.warning("busy refresh failed: %s", type(e).__name__)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        tasks = [asyncio.create_task(relay(source)) for source in sources]
        tasks.append(asyncio.create_task(scheduler.run()))
        tasks.append(asyncio.create_task(expire_warnings()))
        tasks.append(asyncio.create_task(refresh_busy()))
        if supabase:
            tasks.append(asyncio.create_task(retry_auth_deletions()))
        yield
        for task in tasks:
            task.cancel()
        store.close()

    app = FastAPI(title="campus-safety-signal demo", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=2048)  # ~1,300 generated segments
    app.state.hub, app.state.drills, app.state.replays = hub, drills, replays
    app.state.store, app.state.scheduler_channel = store, channel
    app.state.hooks, app.state.campus, app.state.sources = webhooks, campus_config, configured
    app.state.limiter = limits.Limiter(limits.RULES)
    app.state.errors = errors.ErrorCounts()

    @app.middleware("http")
    async def count_errors(request: Request, call_next: Any) -> Any:
        """Unhandled errors are counted by class name for the console (never the message)."""
        try:
            return await call_next(request)
        except Exception as exc:
            app.state.errors.record(type(exc).__name__, datetime.now(UTC))
            raise

    if Path(settings.tiles).is_dir():
        app.mount("/tiles", StaticFiles(directory=settings.tiles), name="tiles")
    else:
        # No tiles folder (make demo-assets not run): a plain 404, never a server error (v21).
        log.warning("map tiles missing at %s: run make demo-assets", Path(settings.tiles).name)

        @app.get("/tiles/{path:path}")
        def no_tiles(path: str) -> None:
            raise HTTPException(404, "map tiles are not installed on this server")

    supabase = settings.auth_mode == "supabase"
    console_list = console_emails(settings.console_allowlist) if supabase else frozenset()
    testers = pilot_testers(settings.pilot_invites) if supabase else frozenset()
    pilot_list = (
        console_emails(settings.pilot_invites) | testers if settings.invite_only else frozenset()
    )
    verifier = Verifier(settings.supabase_url, settings.supabase_jwt_secret) if supabase else None
    if verifier is not None:
        verifier.load()  # a wrong SUPABASE_URL stops start-up in plain words

    def session_for(token: str | None) -> Session | None:
        if verifier is None or not token:
            return None
        try:
            return verifier.verify(token)
        except SessionError:
            return None

    def account_of(session: Session) -> Account | None:
        """The account for a verified Supabase session; it remembers the Auth user on first use,
        and a different Auth user with the same email is refused."""
        account = store.account_by_email(session.email)
        allowed = session.email in console_list
        if account is None and allowed:  # IUPD reviewer: console role, no role choice
            account = Account(
                f"console_{secrets.token_hex(4)}", "console", "IUPD console", False, session.email
            )
            store.add_account(account)
        if account is None or (account.role == "console" and not allowed):
            return None  # removed from the list: no console access any more
        known = store.auth_user(account.id)
        if known is None:
            store.set_auth_user(account.id, session.user_id)
        elif known != session.user_id:
            return None
        return account

    def account_for(token: str | None) -> Account | None:
        if supabase:
            session = session_for(token)
            return account_of(session) if session else None
        account_id = tokens.get(token or "")
        return store.account(account_id) if account_id else None

    def bearer(authorization: str | None) -> str | None:
        scheme, _, token = (authorization or "").partition(" ")
        return token if scheme.lower() == "bearer" else None

    def current(authorization: Annotated[str | None, Header()] = None) -> Account:
        token = bearer(authorization)
        if supabase:
            session = session_for(token)
            if session is None:
                raise HTTPException(401, "log in first")
            account = account_of(session)
            if account is None and store.account_by_email(session.email) is None:
                raise HTTPException(409, "choose a role first")
        else:
            account = account_for(token)
        if account is None:
            raise HTTPException(401, "log in first")
        return account

    def verified(authorization: Annotated[str | None, Header()] = None) -> Session:
        session = session_for(bearer(authorization))
        if session is None:
            raise HTTPException(401, "log in first")
        return session

    def remove_auth_user(user_id: str) -> None:
        try:
            supabase_auth.delete_user(
                settings.supabase_url, settings.supabase_service_key or "", user_id
            )
        except Exception as exc:
            store.auth_deletion_failed(user_id, type(exc).__name__)

    def demo_only() -> None:
        if settings.hosted:  # demo logins do not exist on the internet
            raise HTTPException(404, "Not Found")
        if supabase:
            raise HTTPException(403, "sign in with the link Supabase emails you")

    def console(account: Annotated[Account, Depends(current)]) -> Account:
        if account.role != "console":
            raise HTTPException(403, "console only")
        return account

    Me = Annotated[Account, Depends(current)]
    Console = Annotated[Account, Depends(console)]

    def warnings_in_force(*, tests: bool) -> list[dict[str, Any]]:
        """Weather warnings still in force, soonest end first; drills and replays only if tests."""
        now = datetime.now(UTC)
        found = []
        for row in store.latest_with_expiry():
            ends = datetime.fromisoformat(str(row["expires_at"]))
            if (
                row["event"] is None
                or str(row["status"]).lower() in ("expired", "cancel")
                or ends <= now
                or (row["test_only"] and not tests)
            ):
                continue
            found.append(
                {
                    "thread_id": row["thread_id"],
                    "event": row["event"],
                    "source": row["source"],
                    "sender_name": row["sender_name"],
                    "expires_at": ends.isoformat(),
                    "polygons": json.loads(str(row["polygons"])) if row["polygons"] else [],
                    "test": bool(row["test_only"]),
                }
            )
        return sorted(found, key=lambda w: w["expires_at"])

    @app.get("/api/weather/open")
    def open_warnings(account: Me) -> dict[str, Any]:
        """Weather warnings still in force, with their areas, for the map's Weather layer. Drills
        and replays reach test accounts only, as their cards do."""
        return {"warnings": warnings_in_force(tests=account.is_test)}

    @app.get("/api/console/weather")
    def console_weather(_: Console) -> dict[str, Any]:
        """The console's Weather tab: every warning in force with its source and areas; drills
        and replays too, flagged, so IUPD sees exactly what students and parents may see."""
        return {"warnings": warnings_in_force(tests=True)}

    @app.get("/api/busy")
    def busy_list(account: Me) -> dict[str, Any]:
        """Busy now for students and parents: places with 5 or more people, as level words."""
        if account.role not in ("student", "parent"):
            raise HTTPException(403, "students and parents only")
        return busy_places.snapshot()

    @app.post("/api/crowd-reports")
    async def crowd_report(body: Here, me: Me) -> dict[str, str]:
        """Crowded here (v26): a student's one-tap report where they are. The point is placed on
        an area or block and dropped here; it is never stored, logged or sent back."""
        if me.role != "student":
            raise HTTPException(403, "students only")
        if not busy_places.reports_enabled:
            raise HTTPException(403, REPORTS_OFF)
        placed = busy_places.report(me.id, body.lat, body.lon)
        if placed is None:
            raise HTTPException(409, NOT_NEAR_A_PLACE)
        if isinstance(placed, busy.Refusal):
            raise HTTPException(429, refusal_words(placed))
        until = busy_places.now() + busy.REPORT_WINDOW
        await hub.broadcast_busy()  # a place that just reached 5 shows at once, not in 3 minutes
        return {"place": placed, "until": until.isoformat(timespec="seconds")}

    @app.delete("/api/crowd-reports")
    async def crowd_undo(me: Me) -> dict[str, bool]:
        removed = busy_places.reports.undo(me.id)
        if removed:
            await hub.broadcast_busy()
        return {"removed": removed}

    @app.post("/api/console/crowd-switch/{state}")
    async def crowd_switch(state: Literal["on", "off"], _: Console) -> dict[str, bool]:
        """Crowded here reports on or off everywhere (IUPD). Off forgets every live report and
        tells open screens at once; the campus config can keep them off whatever this says."""
        store.set_setting("crowd_reports_enabled", state)
        busy_places.reports.clear()
        busy_places.reports_enabled = crowd_reports_on()
        log.info("crowd reports switched %s", state)
        await hub.broadcast_busy()
        return {"enabled": busy_places.reports_enabled}

    @app.get("/api/console/busy")
    def console_busy(_: Console) -> dict[str, Any]:
        """The same list for the console, plus every configured place (level null under 5) and
        whether the campus config lets the Crowded here switch turn on at all."""
        snapshot = busy_places.snapshot()
        levels = {a["id"]: a["level"] for a in snapshot["areas"]}
        places = [
            {"id": a.id, "name": a.name, "level": levels.get(a.id)} for a in busy_places.areas
        ]
        return {**snapshot, "places": places, "reports_configured": campus_config.crowd_reports}

    @app.post("/api/console/demo-crowd")
    async def demo_crowd(body: DemoCrowd, _: Console) -> dict[str, Any]:
        """Local demo only: DEMO_CROWD made-up test students report at an area's centre, so the
        rehearsal can show a crowded place without five phones. Re-running moves them."""
        if settings.hosted:
            raise HTTPException(404, "Not Found")
        if not crowd_reports_on():
            raise HTTPException(403, REPORTS_OFF)
        area = next((a for a in busy_places.areas if a.id == body.area), None)
        if area is None:
            raise HTTPException(404, "no such area")
        lat, lon = area.center or (
            sum(p[0] for p in area.polygon) / len(area.polygon),
            sum(p[1] for p in area.polygon) / len(area.polygon),
        )
        clear_demo_crowd()
        for i in range(body.people):
            busy_places.report(f"{DEMO_CROWD}{i}", lat, lon)
        await hub.broadcast_busy()
        return {"place": area.name, "people": body.people}

    @app.delete("/api/console/demo-crowd")
    async def demo_crowd_clear(_: Console) -> dict[str, int]:
        if settings.hosted:
            raise HTTPException(404, "Not Found")
        removed = clear_demo_crowd()
        await hub.broadcast_busy()
        return {"removed": removed}

    @app.get("/api/console/errors")
    def console_errors(_: Console) -> dict[str, Any]:
        return {"window_hours": 24, "kinds": app.state.errors.recent(datetime.now(UTC))}

    console_api.register(
        app,
        console,
        settings.warehouse,
        settings.gaps,
        store,
        settings.lake_uri,
        {"auth_mode": settings.auth_mode, "email_mode": settings.email_mode},
    )
    consents.register(app, current, store, hub.consent_withdrawn, channel)
    subscriptions.register(app, store)
    surveys.register(app, current, store)
    push_api.register(app, current, store)
    hooks.register(app, webhooks)
    app.state.sessions = sessions.register(app, current, store, hub, console)
    notes_settings = notes_config.load()
    notes_api.register(
        app,
        current,
        console,
        store,
        geojson,
        notes_settings,
        lambda: "event_night" in hub.clock.windows(),
        hub.notes_changed,
    )
    comments_api.register(
        app,
        current,
        console,
        store,
        geojson,
        notes_settings,
        lambda: "event_night" in hub.clock.windows(),
        hub.comment_event,
    )

    @app.get("/api/data-updated")
    def data_updated() -> dict[str, str | None]:
        """When the public data was last rebuilt, for every page's footer."""
        path = settings.warehouse
        if not path.exists():
            return {"updated_at": None}
        stamp = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        return {"updated_at": stamp.isoformat(timespec="minutes")}

    def send_link(account: Account) -> bool:
        """A sign-in link to the account's mailbox, at most LINKS_PER_HOUR an hour."""
        now = datetime.now(UTC)
        if store.magic_issued_since(account.id, now - timedelta(hours=1)) >= LINKS_PER_HOUR:
            return False
        token = auth.issue(store, account.id, now)
        body = (
            f"Open {WEB}/magic/{token} within 15 minutes to sign in. It works once."
            " If you did not ask for this, ignore it."
        )
        key = f"signin:{account.id}:{now.isoformat()}"  # never the token itself
        channel.deliver(account.id, Draft("Your sign-in link", body), "account", key)
        return True

    @app.post("/api/signup", status_code=202, dependencies=[Depends(demo_only)])
    def signup(body: Signup) -> dict[str, str]:
        email, name = body.email.strip().lower(), body.display_name.strip()
        if not EMAIL.match(email) or len(email) > 254 or not 1 <= len(name) <= 40:
            raise HTTPException(400, "check the email and the name (1 to 40 characters)")
        if store.account_by_email(email):
            raise HTTPException(409, "an account already uses this email; sign in instead")
        account = Account(
            f"{body.role}_{secrets.token_hex(4)}", body.role, name, False, email, True
        )
        store.add_account(account)
        send_link(account)
        return {"status": "sent"}

    @app.post(
        "/api/signin",
        status_code=202,
        dependencies=[Depends(demo_only), Depends(limits.by_ip("signin"))],
    )
    def signin(body: Signin) -> dict[str, str]:
        # The same answer whether or not the address has an account (no account lookup by email).
        account = store.account_by_email(body.email)
        if account is not None and not send_link(account):
            raise HTTPException(429, "too many sign-in links; try again in an hour")
        return {"status": "sent"}

    @app.get("/api/magic/{token}", dependencies=[Depends(demo_only)])
    def magic(token: str) -> dict[str, Any]:
        account_id = auth.redeem(store, token, datetime.now(UTC))
        account = store.account(account_id) if account_id else None
        if account is None:
            raise HTTPException(400, "this sign-in link is not valid any more; ask for a new one")
        bearer = secrets.token_urlsafe(24)
        tokens[bearer] = account.id
        return {
            "token": bearer,
            "account": {"id": account.id, "role": account.role, "name": account.display_name},
        }

    @app.get("/api/session")
    def session_state(authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
        """Supabase mode: after the email link, "choose_role" until POST /api/me/role, then the
        account. Demo mode: the account for a demo token."""
        token = bearer(authorization)
        session = session_for(token)
        account = account_of(session) if session else account_for(token)
        if account is not None:
            return {
                "state": "active",
                "account": {"id": account.id, "role": account.role, "name": account.display_name},
            }
        if session is not None and store.account_by_email(session.email) is None:
            return {"state": "choose_role"}
        raise HTTPException(401, "log in first")

    @app.post("/api/me/role", status_code=201)
    def choose_role(
        body: RoleChoice, session: Annotated[Session, Depends(verified)]
    ) -> dict[str, Any]:
        """Once, after the first sign-in: student or parent. The console role is never chosen."""
        if store.account_by_email(session.email) is not None or session.email in console_list:
            raise HTTPException(409, "the role is already set")
        name = body.display_name.strip()
        if not name:
            raise HTTPException(400, "add a name (1 to 40 characters)")
        if settings.invite_only and not (
            session.email in pilot_list
            or (body.role == "student" and store.invited(session.email, datetime.now(UTC)))
        ):
            raise HTTPException(403, INVITE_ONLY)
        tester = session.email in testers  # test accounts get drills and replays
        account = Account(
            f"{body.role}_{secrets.token_hex(4)}", body.role, name, tester, session.email, True
        )
        store.add_account(account)
        store.set_auth_user(account.id, session.user_id)
        return {"id": account.id, "role": account.role, "name": account.display_name}

    @app.post("/api/invites", status_code=201, dependencies=[Depends(limits.by_ip("invites"))])
    def invite(body: Invite, me: Me) -> dict[str, object]:
        app.state.limiter.check("invites:account", me.id)
        if me.role != "parent":
            raise HTTPException(403, "only parents send invites")
        email = body.student_email.strip().lower()
        if not EMAIL.match(email):
            raise HTTPException(400, "check the student's email")
        try:
            label = relationship_label(body.relationship)
        except ValueError:
            raise HTTPException(400, "say mother, father, guardian or a few plain words") from None
        invite_id = store.add_invite(me.id, email, datetime.now(UTC), label)
        if invite_id is None:
            raise HTTPException(409, "an invite to this student is already waiting")
        return {"id": invite_id, "status": "pending"}

    @app.post("/api/invites/{invite_id}/{answer}")
    def answer_invite(
        invite_id: int, answer: Literal["accept", "decline"], me: Me
    ) -> dict[str, str]:
        parent_id = store.answer_invite(invite_id, me, answer == "accept", datetime.now(UTC))
        if parent_id is None:
            raise HTTPException(404, "no waiting invite like that for you")
        return {"status": "accepted" if answer == "accept" else "declined"}

    @app.delete("/api/links/{other_id}", status_code=204)
    def unlink(other_id: str, me: Me) -> None:
        parent_id, student_id = (other_id, me.id) if me.role == "student" else (me.id, other_id)
        if not store.unlink(parent_id, student_id):
            raise HTTPException(404, "no link like that")
        other = store.account(other_id)
        if other is not None:  # one gentle notice to the other side, in their mailbox
            notice = Draft(
                f"{me.display_name} unlinked", f"{me.display_name} is no longer linked with you."
            )
            key = f"unlink:{parent_id}:{student_id}:{secrets.token_hex(4)}"
            channel.deliver(other.id, notice, "account", key)

    @app.get("/api/links")
    def links(me: Me) -> list[dict[str, str]]:
        """A student's parents by the name the student sees; a parent's students by name."""
        if me.role == "student":
            return [{"id": pid, "name": label} for pid, label in store.parents_of(me.id).items()]
        found = (store.account(sid) for sid in store.students_of(me.id))
        return [{"id": a.id, "name": a.display_name} for a in found if a is not None]

    @app.get("/api/invites")
    def invites(me: Me) -> list[dict[str, Any]]:
        return store.invites(me, datetime.now(UTC))

    @app.delete("/api/me", status_code=204)
    def delete_me(me: Me) -> None:
        if not me.self_service:
            raise HTTPException(
                403, "the demo's test accounts stay; delete works for your own account"
            )
        auth_user = store.auth_user(me.id)
        store.delete_account(me)
        busy_places.reports.forget(me.id)
        for bearer in [t for t, account_id in tokens.items() if account_id == me.id]:
            tokens.pop(bearer)
        if supabase and auth_user:  # the sign-in identity goes too; retried later if this fails
            remove_auth_user(auth_user)

    @app.post("/api/ask")
    def ask_question(body: Question, me: Me) -> dict[str, Any]:
        today = date.today()
        if not settings.rag_index.exists():
            raise HTTPException(503, "the question index is not built yet (run `rag build`)")
        if not store.take_ask(me.id, today.isoformat(), ask.DAILY):
            raise HTTPException(429, f"up to {ask.DAILY} questions a day; try again tomorrow")
        return ask.answer(settings.rag_index, body.question, today)

    @app.get("/api/accounts", dependencies=[Depends(demo_only)])
    def accounts() -> list[dict[str, str]]:
        return [{"id": a.id, "role": a.role, "name": a.display_name} for a in store.accounts()]

    @app.post("/api/login", dependencies=[Depends(demo_only)])
    def login(body: Login) -> dict[str, Any]:
        account = store.account(body.account_id)
        if account is None or not account.is_test:
            raise HTTPException(404, "no such demo account")
        token = secrets.token_urlsafe(24)
        tokens[token] = account.id
        return {
            "token": token,
            "account": {"id": account.id, "role": account.role, "name": account.display_name},
        }

    @app.get("/api/alerts")
    def alerts(me: Me) -> list[dict[str, object]]:
        rows = store.alerts(include_test=me.is_test)
        return [{**row, "area": area_for(str(row["text"]), names)} for row in rows]

    @app.get("/api/zones")
    def zones(me: Me) -> list[dict[str, object]]:
        return [vars(z) for z in store.zones(me.id)]

    def served(lat: float, lon: float) -> None:
        """Watch zones and area checks work inside the campus's service area only (compared at
        request time; the point is never stored or logged)."""
        if not campus_config.map.serves(lat, lon):
            raise HTTPException(422, f"This works around {campus_config.short_name} only.")

    @app.post("/api/zones", status_code=201)
    def add_zone(body: ZoneBody, me: Me) -> dict[str, object]:
        served(body.lat, body.lon)
        if len(store.zones(me.id)) >= MAX_ZONES:
            raise HTTPException(409, f"up to {MAX_ZONES} watch zones")
        zone_id = store.save_zone(me.id, Zone(body.name.strip(), body.lat, body.lon, body.radius_m))
        return {"id": zone_id}

    @app.put("/api/zones/{zone_id}")
    def edit_zone(zone_id: int, body: ZoneBody, me: Me) -> dict[str, object]:
        served(body.lat, body.lon)
        zone = Zone(body.name.strip(), body.lat, body.lon, body.radius_m, zone_id)
        if store.save_zone(me.id, zone) is None:
            raise HTTPException(404, "no such zone of yours")
        return {"id": zone_id}

    @app.delete("/api/zones/{zone_id}", status_code=204)
    def delete_zone(zone_id: int, me: Me) -> None:
        if not store.delete_zone(me.id, zone_id):
            raise HTTPException(404, "no such zone of yours")

    @app.post("/api/area-check")
    def area_check(here: Here, _: Me) -> dict[str, Any]:
        """Streets within 400 m of one location reading, nearest first. The reading is used for
        this answer only: never stored, never logged."""
        served(here.lat, here.lon)
        levels: dict[str, dict[str, dict[str, str]]] = {}
        for row in store.activity():
            levels.setdefault(row.segment_id, {})[row.window] = {
                "level": row.level,
                "reason": row.reason,
            }
        nearby = []
        for f in geojson["features"]:
            lines = tuple(
                tuple((float(x), float(y)) for x, y in line)
                for line in f["geometry"]["coordinates"]
            )
            meters = distance_to_lines((here.lon, here.lat), lines)
            if meters <= AREA_M:
                segment_id = f["properties"]["id"]
                nearby.append(
                    {
                        "id": segment_id,
                        "name": f["properties"]["name"],
                        "meters": round(meters),
                        "levels": levels.get(segment_id, {}),
                    }
                )
        return {"segments": sorted(nearby, key=lambda s: s["meters"])}

    @app.get("/api/segments")
    def segments(_: Me) -> dict[str, Any]:
        levels: dict[str, dict[str, dict[str, str]]] = {}
        for row in store.activity():
            levels.setdefault(row.segment_id, {})[row.window] = {
                "level": row.level,
                "reason": row.reason,
            }
        features = [
            {
                **f,
                "properties": {
                    "id": f["properties"]["id"],
                    "name": f["properties"]["name"],
                    "levels": levels.get(f["properties"]["id"], {}),
                },
            }
            for f in geojson["features"]
        ]
        return {
            "type": "FeatureCollection",
            "features": features,
            "attribution": geojson["attribution"],
            "clock": hub.clock.state(),
        }

    @app.get("/api/incidents")
    def incident_points(_: Me, days: Annotated[int, Query(ge=1, le=1095)] = 90) -> dict[str, Any]:
        return points.recent(settings.warehouse, days, date.today())

    @app.get("/api/watcher")
    def watcher_health(_: Console) -> dict[str, object]:
        schedule = scheduler.upcoming()
        if watcher is None:
            return {"enabled": False, **schedule}
        return {"enabled": True, **watcher.health.as_dict(), **schedule}

    @app.post("/api/feedback", status_code=201, dependencies=[Depends(limits.by_ip("feedback"))])
    def send_feedback(body: FeedbackBody, me: Me) -> dict[str, str]:
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "write something first")
        if why := contact_details(text):
            raise HTTPException(
                422, f"Please leave out the {why}: feedback is read without contact details."
            )
        if not store.add_feedback(me, text, datetime.now(UTC)):
            raise HTTPException(429, "Thanks! That's 5 today; send more tomorrow.")
        return {"status": "thanks"}

    @app.get("/api/console/feedback")
    def console_feedback(_: Console) -> list[dict[str, str]]:
        """Newest first: role, text and time (never who sent it)."""
        return store.feedback()

    @app.get("/api/notification-prefs")
    def get_notification_prefs(me: Me) -> dict[str, bool]:
        """Which kinds of alerts reach this person's phones as a push (the app shows them all)."""
        if me.role == "console":
            raise HTTPException(403, "the console does not get push")
        return store.notification_prefs(me.id)

    @app.put("/api/notification-prefs")
    def put_notification_prefs(body: dict[str, bool], me: Me) -> dict[str, bool]:
        if me.role == "console":
            raise HTTPException(403, "the console does not get push")
        unknown = set(body) - set(NOTIFICATION_KINDS)
        if unknown:
            raise HTTPException(422, "unknown kind")
        store.set_notification_prefs(me.id, body)
        return store.notification_prefs(me.id)

    @app.get("/api/health")
    def health() -> dict[str, object]:
        """Public, for uptime checks and deploys: is it up and how is it set up. Never secrets,
        counts of people or alert text (a test pins the exact keys)."""
        return {
            "ok": True,
            "version": VERSION,
            "database": store.kind,
            "schema_version": store.schema_version,
            "auth": "supabase" if supabase else "demo",
            "watcher": "on" if configured.running else "off",
        }

    @app.get("/api/campus")
    def campus_names() -> dict[str, object]:
        """The campus names, look, map area and help links the apps show (public: shown before
        sign-in)."""
        return campus_config.public()

    @app.get("/api/console/sources")
    def console_sources(_: Console) -> list[dict[str, object]]:
        """Every configured alert source with a plain status word (Fresh, Error, Off) and its
        health; never alert text, secret values or secret names."""
        found: list[dict[str, object]] = []
        now = datetime.now(UTC)
        for entry in configured.entries:
            health = entry.health.as_dict() if entry.health else Health().as_dict()
            since: datetime | None = None
            if entry.state == "off":
                word = "Off"
            elif entry.state == "missing_secret" or entry.health is None:
                health["last_error"] = "missing_secret"
                word = "Error"
            else:
                every = getattr(entry.source, "interval", None)
                interval = every() if callable(every) else entry.config.interval()
                polled = entry.config.kind != "webhook"
                word, since = source_state(entry.health, interval, now, polled)
            rejected = getattr(entry.source, "rejected", None)
            found.append(
                {
                    "name": entry.config.name,
                    "kind": entry.config.kind,
                    "enabled": entry.config.enabled,
                    "test_only": entry.config.test_only,
                    "state": entry.state,
                    "status": word,  # Fresh, Error, Late, Down or Off
                    "since": since.isoformat() if since else None,
                    **health,
                    "rejected": dict(rejected) if rejected else {},
                }
            )
        return found

    @app.get("/api/mailbox")
    def mailbox(me: Me) -> list[dict[str, object]]:
        return store.mailbox(me.id)

    @app.get("/api/tonight-model")
    def tonight_model_card(_: Console) -> dict[str, Any]:
        return tonight_model.card(settings.lake_uri)

    @app.get("/api/clock")
    def get_clock() -> dict[str, Any]:
        return hub.clock.state()

    @app.post("/api/clock")
    async def set_clock(body: ClockPreset, _: Console) -> dict[str, Any]:
        return await hub.set_clock(body.preset)

    @app.get("/api/coverage")
    def data_coverage(_: Me) -> dict[str, Any]:
        return coverage(settings.warehouse, settings.gaps)

    @app.post("/api/ok/{request_id}", status_code=204)
    async def answer_ok(request_id: str, body: OkAnswer) -> None:
        """ "Are you OK?" answered from the notification while the app is closed; the answer token
        in the push is the only key (single use, 10 minutes)."""
        if not await hub.answer_ok_by_token(request_id, body.token, body.answer):
            raise HTTPException(404, "this question was answered already or has expired")

    @app.post("/api/drill")
    def drill(body: Drill, _: Console) -> dict[str, str]:
        drills.drill() if body.action == "drill" else drills.all_clear()
        return {"status": "sent"}

    @app.get("/api/replays")
    def list_replays(_: Console) -> list[dict[str, object]]:
        return [
            {
                "id": r.id,
                "title": r.title,
                "summary": r.summary,
                "sources": list(r.sources),
                "alerts": len(r.steps),
                "first": r.steps[0].sent_at.isoformat(),
            }
            for r in replays.replays.values()
        ]

    @app.post("/api/replays/{replay_id}")
    async def play(replay_id: str, _: Console) -> dict[str, str]:
        if replay_id not in replays.replays:
            raise HTTPException(404, "no such replay")
        asyncio.get_running_loop().create_task(replays.play(replay_id, settings.replay_speed))
        return {"status": "playing"}

    @app.post("/api/check-in/{student_id}", status_code=202)
    async def check_in_request(student_id: str, me: Me) -> dict[str, str]:
        """A linked parent asks the student's phone for a band; the answer arrives on the socket."""
        request_id = await hub.request_band(me, student_id)
        if request_id is None:
            raise HTTPException(403, "only a linked parent can ask")
        return {"request_id": request_id}

    @app.post("/api/are-you-ok/{student_id}", status_code=202)
    async def are_you_ok(student_id: str, me: Me) -> dict[str, str]:
        """A linked parent sends "Are you OK?"; the student is asked first."""
        request_id = await hub.ask_ok(me, student_id)
        if request_id is None:
            raise HTTPException(403, "only a linked parent can ask")
        return {"request_id": request_id}

    @app.get("/api/console/reassurance")
    def reassurance_counts(_: Console) -> dict[str, dict[str, int]]:
        return hub.reassurance_counts()

    @app.get("/api/latency")
    def latency(_: Console) -> list[dict[str, object]]:
        # Check-ins are counted, never shown: no names, states or places reach the console.
        rows = store.latency()
        return [{**row, "check_ins": len(hub.check_ins(str(row["thread_id"])))} for row in rows]

    @app.websocket("/ws")
    async def ws(websocket: WebSocket, token: str = "") -> None:
        account = account_for(token)
        if account is None:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        await hub.join(account, websocket)
        try:
            while True:
                try:
                    data = json.loads(await websocket.receive_text())
                except ValueError:
                    continue
                if isinstance(data, dict):
                    await hub.message(account, data)
        except WebSocketDisconnect:
            pass
        finally:
            await hub.leave(account, websocket)

    return app
