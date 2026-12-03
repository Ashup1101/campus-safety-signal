"""Live comments under an official alert (v24). Students near the named area write a short comment
while the alert is live; everyone viewing that alert sees it at once, labelled unverified. The
phone's location is checked in memory and never saved. Text is filtered, held or refused, never
rewritten, and never logged; logs carry outcomes only. Parents and the console read."""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from campus_safety.geo.place import distance_to_lines
from campus_safety.notes import comments as rules
from campus_safety.notes.config import NotesConfig
from campus_safety.notes.watchdog import Watchdog
from demo_server import consents, limits, notes_api
from demo_server.area import area_for
from demo_server.store import Account, Store
from demo_server.threads import THREAD_GAP

log = logging.getLogger(__name__)
LABEL = "Comments from students nearby (unverified)"
BY = "student nearby"
CLOSED = "Comments are closed for this alert."
SWITCHED_OFF = "Comments are switched off."
Notify = Callable[[str, dict[str, Any], bool], Awaitable[None]]  # thread, message, test only


class CommentBody(BaseModel):
    text: str = Field(max_length=600)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


def shown(comment: dict[str, Any], reader_id: str | None, now: datetime) -> dict[str, Any]:
    """What a viewer sees: the words, how long ago, and "student nearby"; never who."""
    at = datetime.fromisoformat(str(comment["created_at"]))
    return {
        "id": comment["id"],
        "thread_id": comment["thread_id"],
        "text": comment["text"],
        "minutes_ago": max(0, int((now - at).total_seconds() // 60)),
        "by": BY,
        "mine": reader_id is not None and comment["account_id"] == reader_id,
        "state": comment["state"],
    }


def register(
    app: FastAPI,
    me: Callable[..., Any],
    console: Callable[..., Any],
    store: Store,
    geojson: dict[str, Any],
    cfg: NotesConfig,
    event_night: Callable[[], bool],
    notify: Notify,
) -> None:
    Me = Annotated[Account, Depends(me)]
    Console = Annotated[Account, Depends(console)]
    rules_cfg = cfg.comments
    lines = {
        f["properties"]["id"]: tuple(
            tuple((float(x), float(y)) for x, y in line) for line in f["geometry"]["coordinates"]
        )
        for f in geojson["features"]
    }
    names = {f["properties"]["id"]: f["properties"]["name"] for f in geojson["features"]}
    streets_ok = notes_api.names_except_streets(notes_api.street_words(geojson))
    watchdog = Watchdog()  # the spam watchdog: holds junk, pauses repeat offenders
    app.state.watchdog = watchdog

    def enabled() -> bool:
        return rules_cfg.enabled and store.setting("comments_enabled", "on") == "on"

    def thread_for(thread_id: str, who: Account, now: datetime) -> dict[str, Any]:
        info = store.thread_info(thread_id)
        closed = info and (info["closed_at"] or info["last_at"] + THREAD_GAP)
        expired = closed and now - closed > timedelta(hours=rules_cfg.expiry_hours)
        if info is None or expired or (info["test_only"] and not who.is_test):
            raise HTTPException(404, "no such incident")
        return info

    def live(info: dict[str, Any], now: datetime) -> bool:
        return info["closed_at"] is None and now - info["last_at"] <= THREAD_GAP

    def save(thread_id: str, body: CommentBody, student: Account) -> dict[str, Any]:
        now = datetime.now(UTC)
        if student.role != "student":
            raise HTTPException(403, "only students nearby can comment")
        if not enabled():
            raise HTTPException(403, SWITCHED_OFF)
        if not consents.allowed(store, student, "notes"):
            raise HTTPException(403, "turn on community notes in Settings first")
        if store.banned(student.id, now):
            raise HTTPException(403, "posting is paused for this account")
        info = thread_for(thread_id, student, now)
        if not live(info, now):
            raise HTTPException(409, "Comments are for a live alert; this one is over.")
        if not store.comments_open(thread_id):
            raise HTTPException(403, CLOSED)
        area = area_for(info["text"], names)
        if not any(
            distance_to_lines((body.lon, body.lat), lines[s]) <= rules_cfg.nearby_m for s in area
        ):
            raise HTTPException(400, "not near this area")  # the point is used here and dropped
        count, last = store.posted(student.id, thread_id)
        if count >= rules_cfg.per_person_per_alert:
            raise HTTPException(
                429, f"You can post {rules_cfg.per_person_per_alert} comments per alert."
            )
        wait = (
            rules_cfg.event_night_interval_s if event_night() else rules_cfg.per_person_interval_s
        )
        if last is not None and (now - last).total_seconds() < wait:
            raise HTTPException(429, f"One comment every {wait // 60} minutes. Please wait.")
        verdict = rules.check_comment(body.text, True, cfg, streets_ok)
        if verdict.state == "refused":
            log.info("comment refused")
            raise HTTPException(422, verdict.reason)
        state = verdict.state
        flagged, paused = watchdog.review(student.id, thread_id, body.text, now)
        if flagged:
            state = "held"  # a moderator decides; the poster sees "Held for review"
            log.info("comment held by the watchdog: %s", ", ".join(flagged))
        if paused:
            store.ban(student.id, watchdog.paused[student.id][0])
            log.info("an account was paused by the watchdog")
        comment_id = store.add_comment(
            thread_id, student.id, body.text, state, bool(info["test_only"]), now
        )
        log.info("comment saved as %s", state)
        return {"comment": store.comment(comment_id), "test_only": bool(info["test_only"])}

    @app.post(
        "/api/threads/{thread_id}/comments",
        status_code=201,
        dependencies=[Depends(limits.by_ip("comments"))],
    )
    async def post_comment(
        thread_id: str, body: CommentBody, student: Me, response: Response
    ) -> dict[str, Any]:
        app.state.limiter.check("comments:account", student.id)
        saved = await run_in_threadpool(save, thread_id, body, student)  # Presidio off the loop
        comment = saved["comment"]
        if comment["state"] == "held":
            response.status_code = 202
            return {"id": comment["id"], "state": "held", "message": "Held for review"}
        await notify(
            thread_id,
            {
                "type": "comment",
                "comment": shown(comment, None, datetime.now(UTC)),  # the poster's app knows its id
            },
            saved["test_only"],
        )
        return {"id": comment["id"], "state": "visible"}

    @app.get("/api/threads/{thread_id}/comments")
    def read_comments(thread_id: str, who: Me) -> dict[str, Any]:
        """Visible comments newest first, plus the reader's own held ones; never who posted."""
        now = datetime.now(UTC)
        info = thread_for(thread_id, who, now)
        visible = store.comments_of(thread_id) if enabled() else []
        own_held = [c for c in store.comments_of(thread_id, "held") if c["account_id"] == who.id]
        return {
            "label": LABEL,
            "enabled": enabled(),
            "open": store.comments_open(thread_id) and live(info, now),
            "can_post": who.role == "student",
            "text_limit": rules_cfg.text_limit,
            "comments": [shown(c, who.id, now) for c in [*own_held, *visible]],
        }

    @app.post("/api/comments/{comment_id}/report")
    async def report_comment(comment_id: int, who: Me) -> dict[str, bool]:
        """Any viewer may report a comment once; enough reports hide it until a moderator looks."""
        comment = store.comment(comment_id)
        if comment is None or comment["state"] != "visible":
            raise HTTPException(404, "no such comment")
        thread_for(str(comment["thread_id"]), who, datetime.now(UTC))
        if comment["account_id"] == who.id:
            raise HTTPException(400, "you cannot report your own comment")
        count = store.report_comment(comment_id, who.id, datetime.now(UTC))
        if count is None:
            raise HTTPException(409, "already reported")
        hidden = count >= rules_cfg.report_threshold
        if hidden:
            store.set_comment_state(comment_id, "hidden")
            log.info("comment hidden by reports")
            await notify(
                str(comment["thread_id"]),
                {"type": "comment_hidden", "thread_id": comment["thread_id"], "id": comment_id},
                bool(comment["test_only"]),
            )
        return {"hidden": hidden}

    @app.delete("/api/comments/{comment_id}", status_code=204)
    async def withdraw_comment(comment_id: int, who: Me) -> Response:
        comment = store.comment(comment_id)
        if comment is None or not store.withdraw_comment(comment_id, who.id):
            raise HTTPException(404, "no comment of yours like that")
        await notify(
            str(comment["thread_id"]),
            {"type": "comment_hidden", "thread_id": comment["thread_id"], "id": comment_id},
            bool(comment["test_only"]),
        )
        return Response(status_code=204)

    # --- campus police moderation (console only) ---

    @app.get("/api/console/comments")
    def queue(_: Console) -> dict[str, Any]:
        """Held and hidden comments, newest first: the words, the alert, the poster's role only."""
        now = datetime.now(UTC)
        rows = store.comments_in(("held", "hidden"))
        return {
            "enabled": enabled(),
            "comments": [
                {
                    **shown(c, None, now),
                    "role": "student",
                    "open": store.comments_open(c["thread_id"]),
                }
                for c in rows
            ],
        }

    @app.post("/api/console/comments/{comment_id}/{action}")
    async def moderate(
        comment_id: int, action: Literal["show", "hide"], _: Console
    ) -> dict[str, str]:
        comment = store.comment(comment_id)
        if comment is None:
            raise HTTPException(404, "no such comment")
        state = "visible" if action == "show" else "hidden"
        store.set_comment_state(comment_id, state)
        log.info("comment %s by a moderator", state)
        thread = str(comment["thread_id"])
        message: dict[str, Any] = (
            {
                "type": "comment",
                "comment": shown({**comment, "state": state}, None, datetime.now(UTC)),
            }
            if state == "visible"
            else {"type": "comment_hidden", "thread_id": thread, "id": comment_id}
        )
        await notify(thread, message, bool(comment["test_only"]))
        return {"state": state}

    @app.post("/api/console/threads/{thread_id}/comments/{action}")
    async def open_or_close(
        thread_id: str, action: Literal["open", "close"], _: Console
    ) -> dict[str, bool]:
        info = store.thread_info(thread_id)
        if info is None:
            raise HTTPException(404, "no such incident")
        store.set_comments_open(thread_id, action == "open")
        log.info("comments %s on one alert", "opened" if action == "open" else "closed")
        await notify(
            thread_id,
            {"type": "comments_closed", "thread_id": thread_id, "open": action == "open"},
            bool(info["test_only"]),
        )
        return {"open": action == "open"}

    @app.post("/api/console/comments-switch/{state}")
    async def switch(state: Literal["on", "off"], _: Console) -> dict[str, bool]:
        """Comments on or off everywhere (the kill switch); the config can still keep them off."""
        store.set_setting("comments_enabled", state)
        log.info("comments switched %s", state)
        return {"enabled": enabled()}

    @app.get("/api/console/watchdog")
    def watchdog_list(_: Console) -> dict[str, Any]:
        """People the watchdog paused from posting, and why; their role only, never a name."""
        now = datetime.now(UTC)
        paused = []
        for account_id, (until, why) in list(watchdog.paused.items()):
            if until <= now or not store.banned(account_id, now):
                watchdog.lift(account_id)  # expired, or lifted another way
                continue
            account = store.account(account_id)
            paused.append(
                {
                    "account": account_id,
                    "role": account.role if account else "student",
                    "until": until.isoformat(),
                    "reason": why,
                }
            )
        return {"paused": paused}

    @app.post("/api/console/watchdog/{account_id}/lift")
    def watchdog_lift(account_id: str, _: Console) -> dict[str, bool]:
        store.ban(account_id, datetime.now(UTC))  # ends the pause now
        watchdog.lift(account_id)
        log.info("a watchdog pause was lifted by a moderator")
        return {"lifted": True}
