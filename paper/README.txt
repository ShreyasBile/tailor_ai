TailorAI -- research paper
==========================

Authors: Shreyas Bile, Tejas Shidam, Ashay Jambhorkar, Vipul Phatangare
         Dept. of Computer Science and Engineering (AI & ML),
         Pimpri Chinchwad College of Engineering, Pune

Deliverables
  main.pdf                      the paper (IEEE conference format, compiled)
  TailorAI-paper.docx           Word version of the same paper
  TailorAI-paper-overleaf.zip   LaTeX source; upload to Overleaf as a new project
  main.tex                      LaTeX source (canonical)

How the numbers get into the paper
  Nothing in main.tex is typed by hand. The pipeline is:

    experiments/e1_bodym.py         E1 measurement accuracy on BodyM test-A
    experiments/e2_sizes.py         E2 size agreement scan vs tape (+ variants)
    experiments/e3_helpers.py       E3 learned vs exact helper layers
    experiments/e4_size_fidelity.py E4 what a size change does to the garment
    experiments/e5_runtime.py       E5 latency (needs the stack running)
        -> results/*.csv

    make_numbers.py   results -> numbers.tex (every number, as a macro)
    make_tables.py    results -> table_*.tex
    make_figures.py   results -> figures/*.pdf (+ renders/ -> figures/*.jpg)
    build_docx.py     main.tex -> TailorAI-paper.docx
    make_bundle.py    main.tex + inputs -> submission/ + Overleaf zip

  Rebuild after re-running experiments (from this folder, MiKTeX on PATH):
    python make_numbers.py
    python make_tables.py
    python make_figures.py
    pdflatex main
    pdflatex main
    python build_docx.py          (needs python-docx; C:\Python313 has it)
    python make_bundle.py

  The experiments run with the reconstruction service's virtualenv:
    ..\services\reconstruction\.venv\Scripts\python experiments\e1_bodym.py
  E2 and E5 need the API running (scripts\start-tailorai.ps1).

Data
  BodyM (Ruiz et al., 3DV 2022) is licensed CC BY-NC 4.0 and is used here for
  evaluation only; download it separately to .data/bodym (see common.py).
  results/bodym_predictions.csv contains BodyM's tape measurements for the
  test-A subjects, redistributed under that licence with attribution.

  The 3D garments are MakeHuman community assets (CC0). The renders in
  figures/ show a scanned body (a mesh, not a photo); no photo of a person is
  included in the paper.
