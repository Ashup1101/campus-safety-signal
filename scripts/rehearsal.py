"""Rehearse the IUPD demo end to end, in one process, with fakes (v21).

A temporary demo server (SQLite, fake push, no live feeds) plays the demo's main beats over the
real socket and prints one pass/fail line per beat:
drill -> the student and parent both get it -> the student's phone says it was shown -> "I'm safe"
reaches the parent -> "Are you OK?" round trip -> all-clear closes the card -> a real-shaped NWS
weather replay arrives as a weather warning, its update joins the card, and it closes Expired -> a
made-up warning south-east of campus arrives with its area off the campus view (the app's map must
move to it) and the console lists it ->
5 test students say Kirkwood is crowded and it shows -> IUPD switches reports off and it goes.
Run: make demo-rehearsal. Exit 1 if any beat fails. Made-up test accounts only.
"""

import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "server"))

from campus_safety.official import campus, weather_archive
from demo_server.app import create_app
from demo_server.seed import Settings

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "official" / "ipaws"
WEATHER_ID = "nws-rehearsal"
OFF_CAMPUS_ID = "nws-rehearsal-off-campus"  # v27: made up, test-only, south-east of campus


def _weather_replay(root: Path) -> None:
    """A made-up tornado warning and its update, saved like the archive import would."""
    steps = tuple(
        (FIXTURES / name).read_text() for name in ("cap_tornado.xml", "cap_tornado_update.xml")
    )
    replay = weather_archive.WeatherReplay(WEATHER_ID, "Rehearsal NWS warning", "made up", steps)
    off_campus = weather_archive.WeatherReplay(
        OFF_CAMPUS_ID,
        "Rehearsal NWS warning off campus",
        "made up, test-only",
        ((FIXTURES / "cap_tornado_off_campus.xml").read_text(),),
    )
    weather_archive.write([replay, off_campus], root / "weather_replays.yaml")


def _off_view(rings: list[list[list[float]]], view: tuple[tuple[float, float], ...]) -> bool:
    """Every point of the warning's area lies outside the map's campus view box."""
    (south, west), (north, east) = view
    points = [point for ring in rings for point in ring]
    return bool(points) and all(
        not (south <= lat <= north and west <= lon <= east) for lat, lon in points
    )


def _until(ws: WebSocketTestSession, kind: str, limit: int = 30) -> dict[str, Any]:
    for _ in range(limit):
        message: dict[str, Any] = ws.receive_json()
        if message.get("type") == kind:
            return message
    raise AssertionError(f"no {kind} message")


def rehearse(root: Path) -> list[tuple[str, bool]]:
    _weather_replay(root)
    settings = Settings(
        data_dir=root / "d",
        warehouse=root / "none.duckdb",
        tiles=root / "t",
        manual=root / "none.yaml",
        live_feed=False,
        replay_speed=6000.0,  # 15 real minutes between messages -> 0.15 s
    )
    beats: list[tuple[str, bool]] = []
    app = create_app(settings)
    with TestClient(app) as client:

        def token(account: str) -> str:
            return str(client.post("/api/login", json={"account_id": account}).json()["token"])

        console = {"Authorization": f"Bearer {token('console')}"}
        mom_headers = {"Authorization": f"Bearer {token('parent_mom')}"}
        with (
            client.websocket_connect(f"/ws?token={token('student_sam')}") as sam,
            client.websocket_connect(f"/ws?token={token('parent_mom')}") as mom,
        ):
            sent = client.post("/api/drill", headers=console, json={"action": "drill"})
            beats.append(("Console sends a drill", sent.status_code == 200))
            alert = _until(sam, "alert")["alert"]
            beats.append(("Student gets the drill word for word", "DRILL" in alert["text"]))
            beats.append(
                ("Parent gets the same drill", _until(mom, "alert")["alert"]["id"] == alert["id"])
            )
            sam.send_json({"type": "ack", "alert_id": alert["id"], "client": "ios"})
            thread = alert["thread_id"]
            sam.send_json(
                {"type": "check_in", "thread_id": thread, "state": "safe", "client_id": "r1"}
            )
            check_in = _until(mom, "check_in")["check_in"]
            beats.append(("Parent hears 'I'm safe'", check_in["state"] == "safe"))
            asked = client.post("/api/are-you-ok/student_sam", headers=mom_headers)
            request = _until(sam, "ok_request")
            sam.send_json(
                {"type": "ok_answer", "request_id": request["request_id"], "answer": "ok"}
            )
            result = _until(mom, "ok_result")
            beats.append(("'Are you OK?' round trip", asked.status_code == 202 and bool(result)))
            client.post("/api/drill", headers=console, json={"action": "all_clear"})
            closed = _until(sam, "alert")["alert"]
            beats.append(("All-clear closes the card", bool(closed.get("closed"))))
            client.post(f"/api/replays/{WEATHER_ID}", headers=console)
            warning = _until(sam, "alert")["alert"]
            beats.append(
                ("Weather replay arrives as a warning", warning.get("event") == "Tornado Warning")
            )
            update = _until(sam, "alert")["alert"]
            beats.append(
                ("Its update joins the same card", update["thread_id"] == warning["thread_id"])
            )
            later = datetime.now(UTC) + timedelta(hours=1)  # past its demo-time end
            if client.portal is not None:  # set while the client is open
                client.portal.call(app.state.hub.expire, later)
            ended = _until(sam, "alert")["alert"]
            beats.append(
                (
                    "Weather card closes Expired",
                    ended["status"] == "Expired" and bool(ended["closed"]),
                )
            )
            client.post(f"/api/replays/{OFF_CAMPUS_ID}", headers=console)
            far = _until(sam, "alert")["alert"]
            listed = client.get("/api/console/weather", headers=console).json()["warnings"]
            view = campus.load(settings.campus_config).map.view
            beats.append(
                (
                    "Off-campus warning arrives with its area off the campus view",
                    far.get("event") == "Tornado Warning"
                    and _off_view(far.get("polygons") or [], view)
                    and any(
                        w["thread_id"] == far["thread_id"] and _off_view(w["polygons"], view)
                        for w in listed
                    ),
                )
            )
            client.post(
                "/api/console/demo-crowd", headers=console, json={"area": "kirkwood", "people": 5}
            )
            shown: list[dict[str, Any]] = []
            for _ in range(5):  # skip a busy list sent before the reports (on connect)
                shown = _until(mom, "busy")["reported"]
                if shown:
                    break
            beats.append(
                ("5 crowded reports show the place", "kirkwood" in [p["id"] for p in shown])
            )
            client.post("/api/console/crowd-switch/off", headers=console)
            off = _until(mom, "busy")
            beats.append(
                (
                    "Switching reports off hides it",
                    off["reported"] == [] and not off["reports_enabled"],
                )
            )
    return beats


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="rehearsal-") as tmp:
        beats = rehearse(Path(tmp))
    for name, ok in beats:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    failed = sum(not ok for _, ok in beats)
    print(f"{len(beats) - failed} of {len(beats)} beats passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
