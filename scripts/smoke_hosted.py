"""Smoke test of the hosted pilot (v23): `make smoke-hosted`. One pass over the real server, as
three signed-in test people, printing pass/fail per beat and nothing else:
health -> the console sends a drill -> a test student and their linked test parent both get it ->
the student's "I'm safe" reaches the parent -> the all-clear closes the card.

Needs HOSTED_SERVER (https) and three Supabase session tokens of test accounts in the environment:
SMOKE_CONSOLE_TOKEN, SMOKE_STUDENT_TOKEN, SMOKE_PARENT_TOKEN (README "Run it hosted" says how to
copy them). Tokens are never printed. Drills reach test accounts only.
"""

import json
import os
import sys
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any
from urllib.parse import urlsplit

from websockets.sync.client import ClientConnection, connect

TOKENS = ("SMOKE_CONSOLE_TOKEN", "SMOKE_STUDENT_TOKEN", "SMOKE_PARENT_TOKEN")
USER_AGENT = "campus-safety-signal smoke-hosted"
Beat = tuple[str, bool]


class SmokeError(ValueError):
    """The smoke test cannot start (a setting is missing); names only."""


def _http(base: str, path: str, token: str | None = None, body: Any = None) -> tuple[int, Any]:
    headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(  # noqa: S310 (https, or http only on this machine)
        base + path, data=data, headers=headers, method="POST" if data is not None else "GET"
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def _until(socket: ClientConnection, kind: str, limit: int = 40) -> dict[str, Any]:
    for _ in range(limit):
        message = json.loads(socket.recv(timeout=20))
        if message.get("type") == kind:
            return dict(message)
    raise TimeoutError(kind)


def check_base(base: str) -> str:
    parts = urlsplit(base)
    local = parts.hostname in ("127.0.0.1", "localhost")
    if parts.scheme != "https" and not (local and parts.scheme == "http"):
        raise SmokeError("HOSTED_SERVER: an https address")
    return base.rstrip("/")


def smoke(
    base: str, tokens: dict[str, str], http: Callable[..., tuple[int, Any]] = _http
) -> list[Beat]:
    base = check_base(base)
    ws = base.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    beats: list[Beat] = []
    status, health = http(base, "/api/health")
    beats.append(
        ("Server answers its health page", status == 200 and bool(health and health["ok"]))
    )
    console, student, parent = (tokens[name] for name in TOKENS)
    try:
        with (
            connect(f"{ws}/ws?token={student}", user_agent_header=USER_AGENT) as sam,
            connect(f"{ws}/ws?token={parent}", user_agent_header=USER_AGENT) as mom,
        ):
            sent, _ = http(base, "/api/drill", console, {"action": "drill"})
            beats.append(("Console sends a drill", sent == 200))
            alert = _until(sam, "alert")["alert"]
            beats.append(("Test student gets the drill", "DRILL" in alert["text"]))
            beats.append(
                (
                    "Linked test parent gets it too",
                    _until(mom, "alert")["alert"]["id"] == alert["id"],
                )
            )
            sam.send(
                json.dumps(
                    {
                        "type": "check_in",
                        "thread_id": alert["thread_id"],
                        "state": "safe",
                        "client_id": "smoke-1",
                    }
                )
            )
            beats.append(
                ("Parent hears 'I'm safe'", _until(mom, "check_in")["check_in"]["state"] == "safe")
            )
            http(base, "/api/drill", console, {"action": "all_clear"})
            beats.append(
                ("All-clear closes the card", bool(_until(sam, "alert")["alert"].get("closed")))
            )
    except (OSError, TimeoutError) as e:
        beats.append((f"Live connection ({type(e).__name__})", False))
    return beats


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    try:
        base = os.environ.get("HOSTED_SERVER", "")
        if not base:
            raise SmokeError("HOSTED_SERVER is not set")
        missing = [name for name in TOKENS if not os.environ.get(name)]
        if missing:
            raise SmokeError(f"set {', '.join(missing)} (test accounts' session tokens)")
        beats = smoke(base, {name: os.environ[name] for name in TOKENS})
    except SmokeError as e:
        print(f"not run: {e}", file=sys.stderr)
        return 1
    for name, ok in beats:
        print(f"{'pass' if ok else 'FAIL'}  {name}")
    failed = sum(not ok for _, ok in beats)
    print(f"{len(beats) - failed} of {len(beats)} beats passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
