"""Hosted server operations from the Mac (v23). Nothing here runs on its own: each command is one
step of README "Run it hosted".

- `render`: the VM files from deploy/ with the owner's values -> data/deploy/vm/ (copy them up and
  run setup.sh once as root).
- `server` (make deploy-server): this commit's tracked files plus the newest server bundle, copied
  over SSH to DEPLOY_HOST; the previous copy is kept for a rollback; the service restarts.
- `check` (make deploy-check): reads https://DEPLOY_DOMAIN/api/health; exit 1 unless it is ok.
- `secrets` (make deploy-secrets): the allowlisted names from the local .env, plus the hosted
  settings, into /etc/campus-safety/env on the VM (root only, mode 600) through SSH's stdin.
  Values never appear in commands, output or logs; only names are printed.
- `off` / `on` (make hosted-off / hosted-on): stop and disable, or enable and start, the alert
  service. Data, the database and the VM stay; nothing is deleted.

Values are never secrets; secrets go only through `deploy-secrets` (Task 10).
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy"
OUT = ROOT / "data" / "deploy" / "vm"
TEMPLATES = {
    "setup.sh": "setup.sh",
    "campus-safety.service": "campus-safety.service",
    "Caddyfile.tmpl": "Caddyfile",
    "campus-safety-backup.service": "campus-safety-backup.service",
    "campus-safety-backup.timer": "campus-safety-backup.timer",
}
PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")
HOSTNAME = re.compile(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
IPV4 = re.compile(r"\d{1,3}(\.\d{1,3}){3}(/\d{1,2})?")


Runner = Callable[[list[str], bytes | None], int]  # a command and its stdin -> exit code
Fetch = Callable[[str], bytes]
USER_AGENT = "campus-safety-signal deploy-check"
REMOTE_UPDATE = """set -euo pipefail
cd /opt/campus-safety
rm -rf app.new data.new && mkdir app.new data.new
tar -xzf /tmp/campus-safety-app.tar.gz -C app.new
tar -xzf /tmp/campus-safety-bundle.tar.gz -C data.new --strip-components=1
for f in console_allowlist.yaml pilot_invites.yaml; do
  if [ -f "/tmp/campus-safety-$f" ]; then
    install -m 640 "/tmp/campus-safety-$f" "app.new/configs/$f" && rm -f "/tmp/campus-safety-$f"
  fi
done
echo '{version}' > app.new/VERSION
chown -R campus:campus app.new data.new
rm -rf app.old data.old
if [ -d app ]; then mv app app.old; fi
if [ -d data ]; then mv data data.old; fi
mv app.new app && mv data.new data
sudo -u campus -H bash -c 'cd /opt/campus-safety/app && ~/.local/bin/uv sync --frozen --no-dev -q'
systemctl restart campus-safety
rm -f /tmp/campus-safety-app.tar.gz /tmp/campus-safety-bundle.tar.gz
echo "deployed {version}"
"""


def run(command: list[str], stdin: bytes | None = None) -> int:
    return subprocess.run(command, input=stdin, check=False).returncode  # noqa: S603


def setting(name: str, value: str | None) -> str:
    """A required deploy setting from the command line or the environment."""
    found = value or os.environ.get(name, "")
    if not found:
        raise DeployError(f'{name} is not set (see README "Run it hosted")')
    return found


class DeployError(ValueError):
    """A deploy step cannot run; the message says which setting, never a secret."""


def render(text: str, values: Mapping[str, str]) -> str:
    """Fill {{NAME}} placeholders; every placeholder must have a value."""
    missing = sorted({m for m in PLACEHOLDER.findall(text) if m not in values})
    if missing:
        raise DeployError(f"no value for {', '.join(missing)}")
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], text)


def vm_values(domain: str, owner_ip: str, port: str = "8100") -> dict[str, str]:
    if not HOSTNAME.fullmatch(domain):
        raise DeployError("DEPLOY_DOMAIN: a hostname like campus-safety.example.org")
    if not IPV4.fullmatch(owner_ip):
        raise DeployError("OWNER_IP: your public IPv4 address (SSH is allowed from it only)")
    if not port.isdigit():
        raise DeployError("DEMO_PORT: a port number")
    return {"DOMAIN": domain, "OWNER_IP": owner_ip, "PORT": port}


def render_vm(values: Mapping[str, str], out: Path = OUT) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for source, target in TEMPLATES.items():
        path = out / target
        path.write_text(render((DEPLOY / source).read_text(), values))
        written.append(path)
    (out / "setup.sh").chmod(0o755)
    return written


def latest_bundle(folder: Path = ROOT / "data" / "deploy") -> Path:
    found = sorted(folder.glob("server-bundle-*.tar.gz"))
    if not found:
        raise DeployError("no server bundle: run make server-bundle first")
    return found[-1]


def clean_version(runner: Callable[[list[str]], str]) -> str:
    """This commit's short id; refused when tracked files have changes not committed."""
    if runner(["git", "status", "--porcelain", "--untracked-files=no"]).strip():
        raise DeployError("commit your changes first: a deploy is exactly one commit")
    return runner(["git", "rev-parse", "--short", "HEAD"]).strip()


def _git(command: list[str]) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout  # noqa: S603


# The people lists live only on the Mac (the invite list is gitignored; the console allowlist is
# empty in git): a deploy copies the local copies next to the app.
PEOPLE_LISTS = ("console_allowlist.yaml", "pilot_invites.yaml")


def local_lists(folder: Path | None = None) -> list[Path]:
    found = folder or ROOT / "configs"
    return [found / name for name in PEOPLE_LISTS if (found / name).is_file()]


def deploy_server(
    host: str,
    bundle: Path,
    version: str,
    runner: Runner | None = None,
    workdir: Path | None = None,
) -> None:
    """Copy this commit and the bundle to the VM, swap them in, restart; stops at a failed step."""
    with tempfile.TemporaryDirectory(prefix="deploy-") as tmp:
        app = Path(workdir or tmp) / "app.tar.gz"
        steps: list[tuple[list[str], bytes | None]] = [
            (["git", "archive", "--format=tar.gz", "-o", str(app), "HEAD"], None),
            (["scp", "-q", str(app), f"{host}:/tmp/campus-safety-app.tar.gz"], None),
            (["scp", "-q", str(bundle), f"{host}:/tmp/campus-safety-bundle.tar.gz"], None),
            *(
                (["scp", "-q", str(path), f"{host}:/tmp/campus-safety-{path.name}"], None)
                for path in local_lists()
            ),
            (["ssh", host, "sudo bash -s"], REMOTE_UPDATE.format(version=version).encode()),
        ]
        for command, stdin in steps:
            if (runner or run)(command, stdin) != 0:
                raise DeployError(f"stopped at: {' '.join(command[:2])}")


def deploy_check(domain: str, fetch: Fetch | None = None) -> str:
    """Plain words about the hosted server, from its public health page; DeployError if not ok."""
    url = f"https://{domain}/api/health"

    def get(target: str) -> bytes:
        request = urllib.request.Request(target, headers={"User-Agent": USER_AGENT})  # noqa: S310
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 (https only)
            return bytes(response.read())

    try:
        found = json.loads((fetch or get)(url))
    except (OSError, ValueError) as e:
        raise DeployError(f"no answer from {url} ({type(e).__name__})") from None
    if not isinstance(found, dict) or found.get("ok") is not True:
        raise DeployError(f"{url} did not say ok")
    return (
        f"ok: version {found.get('version')}, database {found.get('database')}"
        f" (schema {found.get('schema_version')}), sign-in {found.get('auth')},"
        f" watcher {found.get('watcher')}"
    )


# Copied from the local .env when set; nothing else is ever sent.
SECRET_NAMES = (
    "DEMO_DATABASE_URL",
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_JWT_SECRET",
    "EXPO_ACCESS_TOKEN",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "EMAIL_FROM",
)
REQUIRED = ("DEMO_DATABASE_URL", "SUPABASE_URL")


def read_dotenv(path: Path) -> dict[str, str]:
    """KEY=value lines (never sourced or executed); quotes around a value are removed."""
    found: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            name, sep, value = line.partition("=")
            name, value = name.strip(), value.strip().strip("\"'")
            if sep and name and not name.startswith("#") and value:
                found[name] = value
    return found


def _quoted(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise DeployError("a value has a line break; fix it in .env")
    if re.fullmatch(r"[A-Za-z0-9_./:@%+=,-]*", value):
        return value
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def env_file(dotenv: Mapping[str, str], origins: str) -> tuple[str, list[str], list[str]]:
    """The VM's env file text, the names in it, and the optional names left out."""
    missing = [name for name in REQUIRED if not dotenv.get(name)]
    if missing:
        raise DeployError(f"set {', '.join(missing)} in .env first")
    hosted = {
        "AUTH_MODE": "supabase",
        "SIGNUP_MODE": "invite",
        "PUSH_MODE": "expo",
        "DEMO_ORIGINS": origins,
    }
    chosen = {**hosted, **{n: dotenv[n] for n in SECRET_NAMES if dotenv.get(n)}}
    text = "".join(f"{name}={_quoted(value)}\n" for name, value in chosen.items())
    left_out = [n for n in SECRET_NAMES if not dotenv.get(n)]
    return text, list(chosen), left_out


def deploy_secrets(host: str, text: str, runner: Runner | None = None) -> None:
    command = ["ssh", host, "sudo install -m 600 -o root -g root /dev/stdin /etc/campus-safety/env"]
    if (runner or run)(command, text.encode()) != 0:
        raise DeployError("could not write the env file on the VM")


SWITCH = {
    # exit 0 only once the service is really stopped
    "off": "sudo systemctl disable --now campus-safety"
    " && ! systemctl is-active --quiet campus-safety",
    "on": "sudo systemctl enable --now campus-safety && systemctl is-active campus-safety",
}


def switch(host: str, state: str, runner: Runner | None = None) -> None:
    """Stop (off) or start (on) the alert service only; nothing is deleted."""
    if (runner or run)(["ssh", host, SWITCH[state]], None) != 0:
        raise DeployError(f"could not switch the server {state}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deploy", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    vm = commands.add_parser("render", help="VM files with your values -> data/deploy/vm/")
    vm.add_argument("--domain", required=True)
    vm.add_argument("--owner-ip", required=True)
    server = commands.add_parser("server", help="copy this commit + bundle to the VM, restart")
    server.add_argument("--host", help="SSH target (default DEPLOY_HOST)")
    check = commands.add_parser("check", help="read the hosted health page")
    check.add_argument("--domain", help="hostname (default DEPLOY_DOMAIN)")
    secrets = commands.add_parser("secrets", help="allowlisted .env names -> the VM's env file")
    secrets.add_argument("--host", help="SSH target (default DEPLOY_HOST)")
    secrets.add_argument("--origins", help="the website's https origin (default HOSTED_ORIGINS)")
    for state in ("off", "on"):
        flip = commands.add_parser(state, help=f"switch the hosted alert service {state}")
        flip.add_argument("--host", help="SSH target (default DEPLOY_HOST)")
    args = parser.parse_args(argv)
    try:
        if args.command == "render":
            for path in render_vm(vm_values(args.domain, args.owner_ip)):
                print(f"wrote {path.relative_to(ROOT)}")
        elif args.command == "server":
            host = setting("DEPLOY_HOST", args.host)
            version = clean_version(_git)
            deploy_server(host, latest_bundle(), version)
            print(f"deployed {version}: now run make deploy-check")
        elif args.command == "check":
            print(deploy_check(setting("DEPLOY_DOMAIN", args.domain)))
        elif args.command in SWITCH:
            switch(setting("DEPLOY_HOST", args.host), args.command)
            print(f"hosted alert service {args.command} (data kept)")
        elif args.command == "secrets":
            host = setting("DEPLOY_HOST", args.host)
            origins = setting("HOSTED_ORIGINS", args.origins)
            text, names, left_out = env_file(read_dotenv(ROOT / ".env"), origins)
            deploy_secrets(host, text)
            print(f"wrote {len(names)} settings to the VM: {', '.join(names)}")
            if left_out:
                print(f"not set in .env (optional): {', '.join(left_out)}")
            print(
                "restart to use them: make deploy-server, or sudo systemctl restart campus-safety"
            )
    except DeployError as e:
        print(f"not done: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
