"""Shared paths and helpers for the paper's experiments.

Every number in the paper comes from a CSV these scripts write to
paper/results/; make_numbers.py and make_tables.py turn those into LaTeX.
Run each script from the repo root with the reconstruction venv:

    services/reconstruction/.venv/Scripts/python.exe paper/experiments/e1_bodym.py
"""

from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper"
RESULTS = PAPER / "results"
RESULTS.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "services" / "reconstruction"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

BODYM = ROOT / ".data" / "bodym" / "testA"
CATALOG = ROOT / "apps" / "api" / "prisma" / "catalog.json"
MODELS = ROOT / "apps" / "web" / "public" / "garments" / "3d"


def load_script(name: str, path: Path):
    """Import a repo script whose file name isn't a valid module name."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_csv(name: str, rows: list[dict]) -> Path:
    path = RESULTS / name
    if not rows:
        path.write_text("", encoding="utf-8")
        return path
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return path


def read_csv(name: str) -> list[dict]:
    with (RESULTS / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))
