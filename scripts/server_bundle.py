"""The data a hosted alert server reads, in one archive (v23): `make server-bundle`.

Only derived public data goes in:
- the warehouse tables the server queries (SERVER_TABLES), nothing else;
- the map tiles;
- the demo replays, with suspect descriptions removed;
- the weather replays and the question-answering index, when present.

No raw pages (bronze), no news text and no people's names: the tables here passed name removal
before silver, and a check refuses any column that looks like a person (suspect, victim, ...).
Writes data/deploy/server-bundle-<date>.tar.gz with manifest.json (files, sizes, sha256).
Unpacked, it is a DEMO_DATA_DIR: warehouse.duckdb, tiles/, manual/, rag/.
"""

import hashlib
import json
import re
import shutil
import sys
import tarfile
import tempfile
from datetime import date
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from campus_safety.official.descriptors import strip_descriptors  # noqa: E402

# Every table the server queries (a test checks the server code against this list).
SERVER_TABLES = (
    "gold.archive_coverage",
    "gold.bpd_cfs_rows_per_year",
    "gold.calibration_bpd_cfs_check",
    "gold.console_cross_check",
    "gold.console_weekly_trends",
    "gold.gap_report",
    "gold.incident_points",
    "gold.incidents_real",
    "gold.iu_crime_log_coverage",
    "gold.tonight",
    "silver.geo_law_zones",
    "silver.geo_streets",
    "silver.incidents",
)
# Column words that would mean a person is described; matched against whole words of a column.
PERSON_WORDS = frozenset(
    {
        "suspect",
        "suspects",
        "victim",
        "victims",
        "arrestee",
        "offender",
        "complainant",
        "officer",
        "witness",
        "dob",
    }
)
PERSON_PAIRS = (
    "first_name",
    "last_name",
    "full_name",
    "person_name",
    "reporting_party",
    "date_of_birth",
)
MAX_BYTES = 60 * 1024 * 1024
IDENTIFIER = re.compile(r"(gold|silver)\.[a-z_][a-z0-9_]*")


class BundleError(RuntimeError):
    """The bundle would carry something it must not (plain words, names the table or file)."""


def _tables(source: Path) -> list[str]:
    with duckdb.connect(str(source), read_only=True) as con:
        present = {
            f"{schema}.{name}"
            for schema, name in con.execute(
                "select table_schema, table_name from information_schema.tables"
            ).fetchall()
        }
    return [t for t in SERVER_TABLES if t in present]


def person_like(column: str) -> bool:
    lowered = column.lower()
    return bool(PERSON_WORDS & set(lowered.split("_"))) or any(p in lowered for p in PERSON_PAIRS)


def copy_warehouse(source: Path, target: Path) -> list[str]:
    """Copy only the tables the server reads; refuse any person-like column."""
    tables = _tables(source)
    with duckdb.connect(str(target), config={"memory_limit": "1GB", "threads": 2}) as con:
        con.execute(f"attach '{source}' as src (read_only)")
        for schema in ("gold", "silver"):
            con.execute(f"create schema if not exists {schema}")
        for table in tables:
            if not IDENTIFIER.fullmatch(table):  # names come from the catalog; still checked
                raise BundleError(f"unexpected table name {table!r}")
            columns = [row[0] for row in con.execute(f"describe src.{table}").fetchall()]
            if bad := [c for c in columns if person_like(c)]:
                raise BundleError(f"{table} has a person-like column ({bad[0]}): not bundled")
            con.execute(f"create table {table} as select * from src.{table}")  # noqa: S608
        con.execute("detach src")
    return tables


def clean_replays(source: Path, target: Path) -> int:
    """The demo replay file with every alert text's suspect descriptions removed."""
    data = yaml.safe_load(source.read_text()) or {}
    count = 0
    for incident in data.get("incidents", []):
        for alert in incident.get("alerts", []):
            alert["text"] = strip_descriptors(str(alert["text"]))
            count += 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    return count


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build(
    warehouse: Path,
    tiles: Path,
    replays: Path,
    out_dir: Path,
    today: date,
    weather_replays: Path | None = None,
    rag_index: Path | None = None,
) -> Path:
    """Build the archive and return its path. BundleError when it would be unsafe or too big."""
    with tempfile.TemporaryDirectory(prefix="server-bundle-") as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        copy_warehouse(warehouse, stage / "warehouse.duckdb")
        if tiles.is_dir():
            shutil.copytree(tiles, stage / "tiles")
        if replays.is_file():
            clean_replays(replays, stage / "manual" / "demo_incidents.yaml")
        if weather_replays is not None and weather_replays.is_file():
            (stage / "manual").mkdir(exist_ok=True)
            shutil.copy2(weather_replays, stage / "manual" / "weather_replays.yaml")
        if rag_index is not None and rag_index.is_file():
            (stage / "rag").mkdir()
            shutil.copy2(rag_index, stage / "rag" / "index.duckdb")
        files = sorted(p for p in stage.rglob("*") if p.is_file())
        manifest = {
            "built": today.isoformat(),
            "files": [
                {
                    "path": str(p.relative_to(stage)),
                    "bytes": p.stat().st_size,
                    "sha256": _sha256(p),
                }
                for p in files
            ],
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        out_dir.mkdir(parents=True, exist_ok=True)
        archive = out_dir / f"server-bundle-{today.isoformat()}.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(stage, arcname="bundle")
    if archive.stat().st_size > MAX_BYTES:
        archive.unlink()
        raise BundleError(f"the bundle is over {MAX_BYTES // (1024 * 1024)} MB")
    return archive


def main() -> int:
    data = ROOT / "data"
    try:
        archive = build(
            warehouse=data / "warehouse" / "warehouse.duckdb",
            tiles=data / "demo" / "tiles",
            replays=data / "manual" / "demo_incidents.yaml",
            weather_replays=data / "manual" / "weather_replays.yaml",
            rag_index=data / "rag" / "index.duckdb",
            out_dir=data / "deploy",
            today=date.today(),
        )
    except (BundleError, duckdb.Error) as e:
        print(f"no bundle: {e}")
        return 1
    size = archive.stat().st_size / (1024 * 1024)
    print(f"wrote {archive.relative_to(ROOT)} ({size:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
