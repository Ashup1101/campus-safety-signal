"""Hosted server operations from the Mac (v23). Nothing here runs on its own: each command is one
step of README "Run it hosted".

- `render`: the VM files from deploy/ with the owner's values -> data/deploy/vm/ (copy them up and
  run setup.sh once as root).

Values are never secrets; secrets go only through `deploy-secrets` (Task 10).
"""

import argparse
import re
import sys
from collections.abc import Mapping, Sequence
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deploy", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    vm = commands.add_parser("render", help="VM files with your values -> data/deploy/vm/")
    vm.add_argument("--domain", required=True)
    vm.add_argument("--owner-ip", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "render":
            for path in render_vm(vm_values(args.domain, args.owner_ip)):
                print(f"wrote {path.relative_to(ROOT)}")
    except DeployError as e:
        print(f"not done: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
