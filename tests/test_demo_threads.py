"""Alert threads: one card per incident. Made-up sources and texts."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from demo_target import store_at

from campus_safety.official.alerts import OfficialAlert
from demo_server.hub import Clock, Hub
from demo_server.seed import ACCOUNTS
from demo_server.sources import DrillSource
from demo_server.store import Store
from demo_server.threads import Threads

T0 = datetime(2026, 10, 4, 5, 0, tzinfo=UTC)


def alert(
    status: str = "Severe", source: str = "feed", external_id: str | None = None
) -> OfficialAlert:
    replay = source == "replay"
    return OfficialAlert(
        source=source,
        kind="replay" if replay else "web_page",
        text="Made-up alert.",
        verification="reconstruction" if replay else "official",
        official_at=T0,
        status=status,
        external_id=external_id,
    )


def test_updates_join_and_the_all_clear_closes_the_thread() -> None:
    threads = Threads()
    first, closed1 = threads.assign(alert(), T0)
    second, closed2 = threads.assign(alert(), T0 + timedelta(minutes=20))
    third, closed3 = threads.assign(alert("Normal"), T0 + timedelta(minutes=40))
    after, _ = threads.assign(alert(), T0 + timedelta(minutes=50))
    assert first == second == third
    assert (closed1, closed2, closed3) == (False, False, True)
    assert after != first  # closed: the next alert opens a new thread


def test_six_quiet_hours_start_a_new_thread() -> None:
    threads = Threads()
    first, _ = threads.assign(alert(), T0)
    late, _ = threads.assign(alert(), T0 + timedelta(hours=6, seconds=1))
    assert late != first


def test_an_all_clear_without_an_open_thread_opens_and_closes_its_own() -> None:
    threads = Threads()
    thread, closed = threads.assign(alert("Normal"), T0)
    assert closed
    assert threads.assign(alert(), T0 + timedelta(minutes=1))[0] != thread


def test_sources_and_replay_runs_never_share_a_thread() -> None:
    threads = Threads()
    feed, _ = threads.assign(alert(), T0)
    drill, _ = threads.assign(alert(source="drill"), T0)
    run1, _ = threads.assign(alert(source="replay", external_id="night:1#0"), T0)
    run1b, _ = threads.assign(alert(source="replay", external_id="night:1#1"), T0)
    run2, _ = threads.assign(alert(source="replay", external_id="night:2#0"), T0)
    assert len({feed, drill, run1, run2}) == 4
    assert run1 == run1b


def test_store_keeps_the_thread_and_upgrades_old_databases(tmp_path: Path) -> None:
    path = tmp_path / "demo.sqlite3"
    with sqlite3.connect(path) as db:  # a database from before threads existed
        db.execute(
            "create table alerts (id text primary key, source text not null, kind text not null,"
            " status text not null, verification text not null, test_only integer not null,"
            " official_at text, received_at text not null, stored_text text not null, link text)"
        )
        db.execute(
            "insert into alerts values ('old1', 'feed', 'web_page', 'Severe', 'official', 0,"
            " null, '2026-10-01T00:00:00+00:00', 'Old.', null)"
        )
    store = Store(path)
    store.add_alert("new1", alert(), T0, thread_id="thr1")
    rows = {r["id"]: r["thread_id"] for r in store.alerts(include_test=True)}
    assert rows == {"old1": "old1", "new1": "thr1"}


class Peer:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: Any, mode: str = "text") -> None:
        self.sent.append(data)


def test_hub_sends_the_drill_and_its_all_clear_on_one_thread(tmp_path: Path) -> None:
    store = Store(store_at(tmp_path))
    for account in ACCOUNTS:
        store.add_account(account)

    async def scenario() -> Peer:
        hub, peer, drills = Hub(store, Clock(), {}), Peer(), DrillSource()
        await hub.join(ACCOUNTS[0], peer)
        drills.drill()
        drills.all_clear()
        stream = drills.alerts()
        for _ in range(2):
            await hub.publish(await anext(stream))
        return peer

    alerts = [m["alert"] for m in asyncio.run(scenario()).sent if m["type"] == "alert"]
    assert alerts[0]["thread_id"] == alerts[1]["thread_id"]
    assert [a["closed"] for a in alerts] == [False, True]
    stored = {r["thread_id"] for r in store.alerts(include_test=True)}
    assert stored == {alerts[0]["thread_id"]}


def cap(status: str) -> OfficialAlert:
    return OfficialAlert(
        source="esu_cap",
        kind="cap_rss",
        text="Made-up alert.",
        verification="official",
        official_at=T0,
        status=status,
        all_clear_words=("Cancel",),
    )


def test_each_source_closes_only_on_its_own_all_clear_word() -> None:
    threads = Threads()
    opened, _ = threads.assign(cap("Alert"), T0)
    same, closed = threads.assign(cap("Normal"), T0 + timedelta(minutes=5))
    assert (same, closed) == (opened, False)  # Rave's word means nothing to a CAP source
    last, closed = threads.assign(cap("cancel"), T0 + timedelta(minutes=9))
    assert (last, closed) == (opened, True)
    assert not threads.assign(alert("Cancel"), T0)[1]  # and CAP's word means nothing to Rave


def warning(identifier: str, status: str = "Extreme", refs: tuple[str, ...] = ()) -> OfficialAlert:
    return OfficialAlert(
        source="fema_ipaws",
        kind="ipaws",
        text="Made-up warning.",
        verification="official",
        official_at=T0,
        status=status,
        external_id=identifier,
        all_clear_words=("Cancel",),
        references=refs,
    )


def test_weather_warnings_thread_by_cap_references() -> None:
    threads = Threads()
    tornado, _ = threads.assign(warning("tor-1"), T0)
    flood, _ = threads.assign(warning("ffw-1"), T0 + timedelta(minutes=1))
    update, closed_update = threads.assign(
        warning("svs-1", refs=("tor-1",)), T0 + timedelta(minutes=10)
    )
    again, _ = threads.assign(warning("svs-2", refs=("svs-1",)), T0 + timedelta(minutes=15))
    assert tornado != flood  # two warnings from one source: two cards
    assert update == again == tornado and not closed_update
    cancel, closed = threads.assign(
        warning("can-1", "Cancel", refs=("svs-2",)), T0 + timedelta(minutes=20)
    )
    assert (cancel, closed) == (tornado, True)
    later, _ = threads.assign(warning("svs-3", refs=("tor-1",)), T0 + timedelta(minutes=25))
    assert later not in (tornado, flood)  # the referenced thread is closed: a new card
    still, _ = threads.assign(warning("ffw-2", refs=("ffw-1",)), T0 + timedelta(minutes=30))
    assert still == flood


def row(thread: str, status: str, at: datetime, **extra: object) -> dict[str, object]:
    found: dict[str, object] = {"thread_id": thread, "source": "drill", "kind": "drill"}
    found |= {"status": status, "external_id": None, "test_only": 1, "received_at": at.isoformat()}
    return found | extra


def test_restore_reopens_only_threads_the_store_shows_open() -> None:
    now = T0 + timedelta(hours=1)
    threads = Threads()
    live = threads.restore(
        [
            row("old", "Severe", T0 - timedelta(hours=6)),  # quiet for over six hours
            row("done", "Severe", T0, source="feed", kind="web_page"),
            row("done", "Normal", T0 + timedelta(minutes=5), source="feed", kind="web_page"),
            row("run", "Severe", T0, source="replay", kind="replay", external_id="night:1#0"),
            row("drill", "Severe", T0 + timedelta(minutes=10)),
        ],
        now,
        {},
    )
    assert live == {"drill": True}
    drill = alert(source="drill")
    assert threads.assign(alert("Normal", source="drill"), now) == ("drill", True)
    assert threads.assign(drill, now)[0] != "drill"  # closed: the next drill is a new card
    assert threads.assign(alert(source="feed"), now)[0] != "done"
    replay = alert(source="replay", external_id="night:1#0")
    assert threads.assign(replay, now)[0] != "run"  # run numbers start again after a restart


def test_restore_uses_each_sources_own_words_and_cap_references() -> None:
    now = T0 + timedelta(minutes=30)
    threads = Threads()
    feed = {"source": "esu_cap", "kind": "cap_rss"}
    fema = {"source": "fema_ipaws", "kind": "ipaws", "test_only": 0}
    live = threads.restore(
        [
            row("cap", "Normal", T0, **feed),  # "Normal" is not this source's all-clear
            row("tor", "Extreme", T0, external_id="tor-1", **fema),
            row("tor", "Extreme", T0 + timedelta(minutes=5), external_id="svs-1", **fema),
        ],
        now,
        {"esu_cap": ("Cancel",), "fema_ipaws": ("Cancel",)},
    )
    assert live == {"cap": True, "tor": False}
    assert threads.assign(warning("svs-2", refs=("svs-1",)), now) == ("tor", False)
    assert threads.assign(warning("can-1", "Cancel", refs=("svs-2",)), now) == ("tor", True)
    assert threads.assign(cap("Cancel"), now) == ("cap", True)


def test_an_all_clear_after_a_restart_closes_the_open_drill_card(tmp_path: Path) -> None:
    store = Store(store_at(tmp_path))
    for account in ACCOUNTS:
        store.add_account(account)
    drills = DrillSource()

    async def publish_next(hub: Hub) -> dict[str, Any]:
        return await hub.publish(await anext(drills.alerts()))

    async def scenario() -> tuple[dict[str, Any], dict[str, Any], int]:
        drills.drill()
        opened = await publish_next(Hub(store, Clock(), {}))
        restarted = Hub(store, Clock(), {})  # memory starts empty, the store does not
        restored = restarted.restore_threads({})
        drills.all_clear()
        return opened, await publish_next(restarted), restored

    opened, cleared, restored = asyncio.run(scenario())
    assert restored == 1
    assert cleared["thread_id"] == opened["thread_id"] and cleared["closed"] is True
    assert Hub(store, Clock(), {}).restore_threads({}) == 0  # closed for good
