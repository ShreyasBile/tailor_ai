"""Assemble a self-contained folder (and zip) that compiles on Overleaf as-is:
main.tex, numbers.tex, the generated tables and the figures main.tex uses."""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "submission"
ZIP = HERE / "TailorAI-paper-overleaf.zip"

README = """\
TailorAI -- LaTeX source
========================

To compile on Overleaf (no local install needed):
  1. overleaf.com -> New Project -> Upload Project
  2. Upload TailorAI-paper-overleaf.zip
  3. Main document main.tex, compiler pdfLaTeX, Recompile

To compile locally (MiKTeX or TeX Live):
  pdflatex main
  pdflatex main            # twice, so references resolve

Files
  main.tex            the paper (IEEEtran conference format)
  numbers.tex         every numerical result, as macros
  table_*.tex         the four results tables
  figures/            charts (vector PDF) and renders (JPEG)

numbers.tex and the tables are generated from the experiments' output by
make_numbers.py and make_tables.py in the project's paper/ folder; nothing in
main.tex is a hand-typed result.
"""


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "figures").mkdir(parents=True)
    tex = (HERE / "main.tex").read_text(encoding="utf-8")
    shutil.copy2(HERE / "main.tex", OUT / "main.tex")
    shutil.copy2(HERE / "numbers.tex", OUT / "numbers.tex")
    tables = sorted(set(re.findall(r"\\input\{(table_[A-Za-z0-9_]+)\}", tex)))
    for t in tables:
        shutil.copy2(HERE / f"{t}.tex", OUT / f"{t}.tex")
    figs = sorted(set(re.findall(r"figures/([A-Za-z0-9_]+\.(?:pdf|jpg|png))", tex)))
    missing = [f for f in figs if not (HERE / "figures" / f).exists()]
    for f in figs:
        if f not in missing:
            shutil.copy2(HERE / "figures" / f, OUT / "figures" / f)
    (OUT / "README.txt").write_text(README, encoding="utf-8")
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(OUT.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(OUT).as_posix())
    print(f"bundle  -> {OUT}")
    print(f"zip     -> {ZIP} ({ZIP.stat().st_size / 1024:.0f} KB)")
    print(f"tables  -> {len(tables)}, figures -> {len(figs) - len(missing)}/{len(figs)}")
    if missing:
        raise SystemExit("MISSING FIGURES: " + ", ".join(missing))


if __name__ == "__main__":
    main()
