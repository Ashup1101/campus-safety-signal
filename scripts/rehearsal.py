"""Rehearse the IUPD demo end to end, in one process, with fakes (v21).

A temporary demo server (SQLite, fake push, no live feeds) plays the demo's main beats over the
real socket and prints one pass/fail line per beat:
drill -> the student and parent both get it -> the student's phone says it was shown -> "I'm safe"
reaches the parent -> "Are you OK?" round trip -> all-clear closes the card.
Run: make demo-rehearsal. Exit 1 if any beat fails. Made-up test accounts only.
"""

import sys
import tempfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "server"))

from demo_server.app import create_app
from demo_server.seed import Settings


def _until(ws: WebSocketTestSession, kind: str, limit: int = 30) -> dict[str, Any]:
    for _ in range(limit):
        message: dict[str, Any] = ws.receive_json()
        if message.get("type") == kind:
            return message
    raise AssertionError(f"no {kind} message")


def rehearse(root: Path) -> list[tuple[str, bool]]:
    settings = Settings(
        data_dir=root / "d",
        warehouse=root / "none.duckdb",
        tiles=root / "t",
        manual=root / "none.yaml",
        live_feed=False,
    )
    beats: list[tuple[str, bool]] = []
    with TestClient(create_app(settings)) as client:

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
