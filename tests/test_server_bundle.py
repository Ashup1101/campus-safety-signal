"""`make server-bundle` (v23): only the tables and files the server reads, no person-like columns,
descriptions stripped from replays, a manifest with sizes and hashes, and the server starts from it.
A small made-up warehouse; never the real data."""

import hashlib
import importlib.util
import json
import tarfile
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
from fastapi.testclient import TestClient

from demo_server.app import create_app
from demo_server.seed import Settings

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "server_bundle", ROOT / "scripts" / "server_bundle.py"
)
assert spec and spec.loader
bundle: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)

REPLAYS = """
incidents:
  - id: test_night
    title: Made-up night
    occurred_at: 2026-10-04T01:30:00
    category: theft
    segments: []
    summary: Made-up summary.
    sources: [https://example.test/a]
    alerts:
      - sent_at: 2026-10-04T01:31:00
        status: Severe
        text: "Made-up alert. Suspect described as a white male, 6 feet, red hoodie."
"""


def warehouse(path: Path, extra: str = "") -> Path:
    with duckdb.connect(str(path)) as con:
        for schema in ("gold", "silver", "bronze"):
            con.execute(f"create schema {schema}")
        con.execute("create table gold.tonight (zonecode text, night date, level text)")
        con.execute("insert into gold.tonight values ('Z1', '2026-12-01', 'quiet')")
        con.execute(  # the real column names; made-up rows only
            "create table silver.incidents (incident_id text, source text, source_ref text,"
            " source_record_id text, run_id text, ingested_at timestamp, incident_type text,"
            " offense_raw text, severity_tier int, count int, date_reported date,"
            " occurred_from timestamp, occurred_to timestamp, time_precision text,"
            " location_text text, location_type text, business_name text, lat double,"
            " lon double, geocode_quality text, zone_id text, disposition text,"
            " is_sensitive boolean, injuries int, deaths int, weapon_involved boolean,"
            " summary text, confidence double, gap_id text, seed int)"
        )
        con.execute("create table silver.geo_law_zones (zonecode text)")
        con.execute("create table silver.news_items (title text, body text)")  # never bundled
        con.execute("create table bronze.pages (body text)")  # never bundled
        if extra:
            con.execute(extra)
    return path


def unpack(archive: Path, into: Path) -> Path:
    with tarfile.open(archive) as tar:
        tar.extractall(into, filter="data")
    return into / "bundle"


def test_the_bundle_holds_only_what_the_server_reads(tmp_path: Path) -> None:
    tiles = tmp_path / "tiles"
    tiles.mkdir()
    (tiles / "bloomington.pmtiles").write_bytes(b"made-up tiles")
    replays = tmp_path / "demo_incidents.yaml"
    replays.write_text(REPLAYS)
    archive = bundle.build(
        warehouse=warehouse(tmp_path / "w.duckdb"),
        tiles=tiles,
        replays=replays,
        out_dir=tmp_path / "deploy",
        today=date(2026, 12, 1),
    )
    assert archive.name == "server-bundle-2026-12-01.tar.gz"
    root = unpack(archive, tmp_path / "out")
    with duckdb.connect(str(root / "warehouse.duckdb"), read_only=True) as con:
        tables = {
            f"{s}.{t}"
            for s, t in con.execute(
                "select table_schema, table_name from information_schema.tables"
            ).fetchall()
        }
    assert tables == {"gold.tonight", "silver.incidents", "silver.geo_law_zones"}
    text = (root / "manual" / "demo_incidents.yaml").read_text()
    assert "Made-up alert." in text and "hoodie" not in text and "white male" not in text
    manifest = json.loads((root / "manifest.json").read_text())
    for entry in manifest["files"]:
        data = (root / entry["path"]).read_bytes()
        assert (len(data), hashlib.sha256(data).hexdigest()) == (entry["bytes"], entry["sha256"])
    assert {e["path"] for e in manifest["files"]} >= {
        "warehouse.duckdb",
        "tiles/bloomington.pmtiles",
    }


def test_a_person_like_column_stops_the_bundle(tmp_path: Path) -> None:
    source = warehouse(
        tmp_path / "w.duckdb", "alter table gold.tonight add column suspect_name text"
    )
    with pytest.raises(bundle.BundleError, match="person-like"):
        bundle.build(
            source, tmp_path / "t", tmp_path / "none.yaml", tmp_path / "deploy", date.today()
        )
    assert (
        not list((tmp_path / "deploy").glob("*.tar.gz")) if (tmp_path / "deploy").exists() else True
    )


def test_the_server_starts_from_the_unpacked_bundle(tmp_path: Path) -> None:
    replays = tmp_path / "demo_incidents.yaml"
    replays.write_text(REPLAYS)
    archive = bundle.build(
        warehouse(tmp_path / "w.duckdb"), tmp_path / "t", replays, tmp_path / "deploy", date.today()
    )
    root = unpack(archive, tmp_path / "out")
    settings = Settings(
        data_dir=tmp_path / "state",
        warehouse=root / "warehouse.duckdb",
        tiles=root / "tiles",
        manual=root / "manual" / "demo_incidents.yaml",
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").json()["ok"] is True
        token = client.post("/api/login", json={"account_id": "console"}).json()["token"]
        rows = client.get("/api/replays", headers={"Authorization": f"Bearer {token}"}).json()
    assert [r["id"] for r in rows] == ["test_night"]


def test_person_words_match_whole_words_only() -> None:
    assert bundle.person_like("suspect_name") and bundle.person_like("Victim_Age")
    assert bundle.person_like("reporting_party_phone") and bundle.person_like("first_name")
    assert not bundle.person_like("injection_suspected_items")
    assert not bundle.person_like("business_name") and not bundle.person_like("zonecode")


def test_the_bundle_lists_every_table_the_server_queries() -> None:
    import re

    sources = [*(ROOT / "apps" / "server" / "demo_server").glob("*.py")]
    sources.append(ROOT / "src" / "campus_safety" / "geo" / "segments.py")
    used = {
        m for path in sources for m in re.findall(r"\b(?:gold|silver)\.[a-z_]+", path.read_text())
    }
    assert used <= set(bundle.SERVER_TABLES), sorted(used - set(bundle.SERVER_TABLES))
