"""The IUPD demo rehearsal (scripts/rehearsal.py) passes every beat with fakes (v21)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_demo_beat_passes(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("rehearsal", ROOT / "scripts" / "rehearsal.py")
    assert spec and spec.loader
    rehearsal = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rehearsal)
    beats = rehearsal.rehearse(tmp_path)
    assert len(beats) == 11  # six demo beats, three weather beats, two Crowded here beats
    assert [name for name, ok in beats if not ok] == []
