"""python -m demo_server serve | seed | drill | all-clear | replay <id> | crowd --area <id>

drill, all-clear, replay and crowd talk to the running local server as the demo console account.
"""

import argparse
import json
import logging
import os
import sys
import urllib.request
from typing import Any

from campus_safety.env import load_keys
from demo_server.seed import Settings, SettingsError, seed
from demo_server.store import Store

# 8100 / 3100: ports 8000 and 3000 are often taken by other local projects.
PORT = 8100
SERVER = f"http://127.0.0.1:{PORT}"


def _post(
    path: str, body: dict[str, Any], token: str | None = None, method: str = "POST"
) -> dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(  # noqa: S310 (fixed loopback URL)
        SERVER + path, json.dumps(body).encode(), headers, method=method
    )
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
        data: dict[str, Any] = json.loads(response.read())
        return data


def _as_console(path: str, body: dict[str, Any] | None = None) -> None:
    token = _post("/api/login", {"account_id": "console"})["token"]
    print(_post(path, body or {}, token)["status"])


def _crowd(area: str, people: int, clear: bool) -> None:
    token = _post("/api/login", {"account_id": "console"})["token"]
    if clear:
        removed = _post("/api/console/demo-crowd", {}, token, "DELETE")["removed"]
        print(f"Removed {removed} test reports.")
        return
    made = _post("/api/console/demo-crowd", {"area": area, "people": people}, token)
    print(f"{made['people']} test students say {made['place']} is crowded.")


def live_feed_on(no_live_feed: bool) -> bool:
    """IU's live alert watcher runs in the demo unless --no-live-feed or DEMO_LIVE_FEED=0."""
    return not no_live_feed and os.environ.get("DEMO_LIVE_FEED", "1") != "0"


DATABASE_KEYS = ("DEMO_DATABASE_URL",)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="demo_server")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser(
        "serve", help="run the server (127.0.0.1:8100 unless DEMO_HOST / DEMO_PORT say otherwise)"
    )
    serve.add_argument("--no-live-feed", action="store_true", help="do not poll IU's alert feed")
    commands.add_parser("seed", help="(re)build demo accounts and activity levels")
    commands.add_parser("drill", help='send "DRILL: Shelter in place, avoid Kirkwood Avenue."')
    commands.add_parser("all-clear", help="send the drill all-clear")
    replay = commands.add_parser("replay", help="replay a past night (test accounts only)")
    replay.add_argument("replay_id")
    crowd = commands.add_parser(
        "crowd", help="test students report an area as crowded (local demo only)"
    )
    crowd.add_argument("--area", default="kirkwood", help="a busy_areas id in configs/campus.yaml")
    crowd.add_argument("--people", type=int, default=5, help="1 to 20 (5 makes it show)")
    crowd.add_argument("--clear", action="store_true", help="take every test report back")
    args = parser.parse_args(argv)
    if args.command == "crowd" and not 1 <= args.people <= 20:
        print("--people must be 1 to 20.")
        return 2
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    load_keys(names=DATABASE_KEYS)  # Postgres (Supabase) when .env sets it; never printed

    if args.command == "serve":
        import uvicorn

        from demo_server.app import create_app
        from demo_server.store import DatabaseUnavailableError
        from demo_server.supabase_auth import SignInSetupError

        try:
            settings = Settings(live_feed=live_feed_on(args.no_live_feed))
            app = create_app(settings)
        except (DatabaseUnavailableError, SignInSetupError, SettingsError) as e:
            print(e)  # plain words only: never the URL or the driver's message
            return 1
        uvicorn.run(
            app, host=settings.host, port=settings.port, access_log=False, ws_max_size=65536
        )
    elif args.command == "seed":
        settings = Settings()
        store = Store(settings.db)
        seed(store, settings)
        store.close()
    elif args.command == "drill":
        _as_console("/api/drill", {"action": "drill"})
    elif args.command == "all-clear":
        _as_console("/api/drill", {"action": "all_clear"})
    elif args.command == "crowd":
        _crowd(args.area, args.people, args.clear)
    else:
        _as_console(f"/api/replays/{args.replay_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
