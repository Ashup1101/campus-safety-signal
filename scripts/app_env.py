"""Point the website and the iPhone app at the hosted pieces (v23): `make app-env`.

Writes apps/web/.env.local and apps/mobile/.env (both gitignored) from the root .env, using only
values that are public by design: the server and website addresses, the Supabase project URL and
its publishable (anon) key. A service-role or secret key is refused even if it is put in the wrong
place. Prints names only. `make app-env-local` removes the two files: the apps go back to the Mac.
"""

import argparse
import base64
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps" / "web" / ".env.local"
MOBILE = ROOT / "apps" / "mobile" / ".env"
HTTPS = re.compile(r"https://[A-Za-z0-9.-]+(:\d{1,5})?")


class AppEnvError(ValueError):
    """A value is missing or must not reach an app; names only."""


def read_dotenv(path: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            name, sep, value = line.partition("=")
            name, value = name.strip(), value.strip().strip("\"'")
            if sep and name and not name.startswith("#") and value:
                found[name] = value
    return found


def publishable(key: str) -> str:
    """The Supabase key apps may carry: sb_publishable_... or a legacy JWT whose role is anon."""
    if key.startswith("sb_publishable_"):
        return key
    if key.startswith("sb_secret_"):
        raise AppEnvError("the Supabase key in .env is a secret key: apps get the publishable one")
    parts = key.split(".")
    if len(parts) == 3:
        try:
            claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        except ValueError:
            claims = {}
        if isinstance(claims, dict) and claims.get("role") == "anon":
            return key
    raise AppEnvError("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY is not a publishable (anon) key")


def values(
    dotenv: Mapping[str, str], server: str, website: str
) -> tuple[dict[str, str], dict[str, str]]:
    for name, url in (("HOSTED_SERVER", server), ("HOSTED_ORIGINS", website)):
        if not HTTPS.fullmatch(url):
            raise AppEnvError(f"{name}: an https address like https://campus-safety.example.org")
    project = dotenv.get("NEXT_PUBLIC_SUPABASE_URL") or dotenv.get("SUPABASE_URL", "")
    if not HTTPS.fullmatch(project.rstrip("/")):
        raise AppEnvError("NEXT_PUBLIC_SUPABASE_URL: set the project URL in .env")
    key = publishable(dotenv.get("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", ""))
    web = {
        "NEXT_PUBLIC_DEMO_SERVER": server,
        "NEXT_PUBLIC_AUTH_MODE": "supabase",
        "NEXT_PUBLIC_SUPABASE_URL": project.rstrip("/"),
        "NEXT_PUBLIC_SUPABASE_ANON_KEY": key,
    }
    mobile = {
        "EXPO_PUBLIC_DEMO_SERVER": server,
        "EXPO_PUBLIC_DEMO_WEB": website,
        "EXPO_PUBLIC_AUTH_MODE": "supabase",
        "EXPO_PUBLIC_SUPABASE_URL": project.rstrip("/"),
        "EXPO_PUBLIC_SUPABASE_ANON_KEY": key,
    }
    return web, mobile


def write(path: Path, found: Mapping[str, str]) -> None:
    header = "# Written by make app-env (public values only); make app-env-local removes it.\n"
    path.write_text(header + "".join(f"{k}={v}\n" for k, v in found.items()))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app_env", description=__doc__)
    parser.add_argument("--server", default=os.environ.get("HOSTED_SERVER", ""))
    parser.add_argument("--website", default=os.environ.get("HOSTED_ORIGINS", ""))
    parser.add_argument("--local", action="store_true", help="remove the files: back to the Mac")
    args = parser.parse_args(argv)
    if args.local:
        for path in (WEB, MOBILE):
            path.unlink(missing_ok=True)
        print("apps point at the Mac again (local demo)")
        return 0
    try:
        web, mobile = values(read_dotenv(ROOT / ".env"), args.server, args.website)
    except AppEnvError as e:
        print(f"not written: {e}", file=sys.stderr)
        return 1
    write(WEB, web)
    write(MOBILE, mobile)
    print(f"apps/web/.env.local: {', '.join(web)}")
    print(f"apps/mobile/.env: {', '.join(mobile)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
