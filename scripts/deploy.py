"""Hosted server operations from the Mac (v23). Nothing here runs on its own: each command is one
step of README "Run it hosted".

- `render`: the VM files from deploy/ with the owner's values -> data/deploy/vm/ (copy them up and
  run setup.sh once as root).
- `server` (make deploy-server): this commit's tracked files plus the newest server bundle, copied
  over SSH to DEPLOY_HOST; the previous copy is kept for a rollback; the service restarts.
- `check` (make deploy-check): reads https://DEPLOY_DOMAIN/api/health; exit 1 unless it is ok.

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


def deploy_server(
    host: str,
    bundle: Path,
    version: str,
    runner: Runner = run,
    workdir: Path | None = None,
) -> None:
    """Copy this commit and the bundle to the VM, swap them in, restart; stops at a failed step."""
    with tempfile.TemporaryDirectory(prefix="deploy-") as tmp:
        app = Path(workdir or tmp) / "app.tar.gz"
        steps: list[tuple[list[str], bytes | None]] = [
            (["git", "archive", "--format=tar.gz", "-o", str(app), "HEAD"], None),
            (["scp", "-q", str(app), f"{host}:/tmp/campus-safety-app.tar.gz"], None),
            (["scp", "-q", str(bundle), f"{host}:/tmp/campus-safety-bundle.tar.gz"], None),
            (["ssh", host, "sudo bash -s"], REMOTE_UPDATE.format(version=version).encode()),
        ]
        for command, stdin in steps:
            if runner(command, stdin) != 0:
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
    except DeployError as e:
        print(f"not done: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
