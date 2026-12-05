"""Render main.tex to an IEEE-styled Word document (TailorAI-paper.docx).

A convenience artefact: main.tex remains the canonical paper and is what should
be compiled for submission. The converter understands the subset of LaTeX the
paper uses -- sectioning, emphasis, citations, lists, figures, tables and
equations. Display equations are typeset by pdfLaTeX itself (so cases and
aligned systems come out exactly as in the PDF); short inline mathematics goes
through matplotlib's mathtext. Vector figures are rasterised with pdftoppm.

Needs python-docx, matplotlib and Pillow, plus pdflatex and pdftoppm (MiKTeX).
Run:  python build_docx.py
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from docx import Document  # noqa: E402
from docx.enum.section import WD_SECTION  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Inches, Pt  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

HERE = Path(__file__).resolve().parent
FIGDIR = HERE / "figures"
EQDIR = HERE / "_equations"
RASTER = HERE / "_figpng"
OUT = HERE / "TailorAI-paper.docx"

PDFLATEX = shutil.which("pdflatex") or r"C:\Users\shrey\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
PDFTOPPM = shutil.which("pdftoppm") or r"C:\Users\shrey\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdftoppm.exe"

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


# ---------------------------------------------------------------------------
# LaTeX preprocessing
# ---------------------------------------------------------------------------
def load_macros() -> dict[str, str]:
    out = {}
    for line in (HERE / "numbers.tex").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\\newcommand\{\\(\w+)\}\{(.*)\}\s*$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def bib_order(tex: str) -> dict[str, int]:
    keys = re.findall(r"\\bibitem\{([^}]+)\}", tex)
    return {k: i + 1 for i, k in enumerate(keys)}


def label_map(tex: str) -> dict[str, str]:
    """\\label -> the number a LaTeX compile would assign (figures and tables in
    order of appearance, sections in Roman numerals, subsections by letter)."""
    body = tex.split(r"\maketitle", 1)[1].split(r"\begin{thebibliography}", 1)[0]
    out: dict[str, str] = {}
    fig_n = tab_n = sec_n = eq_n = sub_n = 0
    token = re.compile(r"\\begin\{(figure\*?|table\*?|equation|align)\}"
                       r"|\\(section|subsection)\{|\\label\{([^}]*)\}")
    pending = None
    for m in token.finditer(body):
        if m.group(1):
            if m.group(1).startswith("figure"):
                fig_n += 1
                pending = ("fig", str(fig_n))
            elif m.group(1).startswith("table"):
                tab_n += 1
                pending = ("tab", ROMAN[tab_n - 1])
            else:
                eq_n += 1
                pending = ("eq", str(eq_n))
        elif m.group(2) == "section":
            sec_n += 1
            sub_n = 0
            pending = ("sec", ROMAN[sec_n - 1])
        elif m.group(2) == "subsection":
            sub_n += 1
            pending = ("sec", f"{ROMAN[sec_n - 1]}-{chr(64 + sub_n)}")
        elif m.group(3) is not None and pending:
            out[m.group(3)] = pending[1]
    return out


def strip_comments(tex: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", ln) for ln in tex.splitlines())


def inline_inputs(tex: str) -> str:
    """Splice in \\input{table_*} so the tables appear in the Word build too."""
    def sub(m):
        f = HERE / f"{m.group(1)}.tex"
        return strip_comments(f.read_text(encoding="utf-8")) if f.exists() else ""
    return re.sub(r"\\input\{(table_[A-Za-z0-9_]+)\}", sub, tex)


SIMPLE_MATH = {
    r"$p$": "p", r"$K$": "K", r"$n$": "n", r"$t$": "t", r"$f$": "f", r"$y$": "y", r"$w$": "w", r"$d$": "d",
    r"$\tau$": "\u03c4", r"$\pm$": "\u00b1", r"$\le$": "\u2264", r"$^\star$": "*", r"$^\dagger$": "\u2020",
    r"$\rightarrow$": "\u2192", r"$K=32$": "K = 32",
}

TEXT_SUBS = [
    (r"\\%", "%"), (r"\\&", "&"), (r"\\_", "_"), (r"\\#", "#"),
    (r"---", "\u2014"), (r"--", "\u2013"), (r"``", "\u201c"), (r"''", "\u201d"),
    (r"\\ldots", "\u2026"), (r"\\emph\{([^{}]*)\}", r"\1"), (r"\\textit\{([^{}]*)\}", r"\1"),
    (r"\\textbf\{([^{}]*)\}", r"\1"), (r"\\texttt\{([^{}]*)\}", r"\1"), (r"\\url\{([^{}]*)\}", r"\1"),
    (r"\\sloppy", ""), (r"\\,", "\u2009"), (r"\\ ", " "), (r"\\@", ""),
    (r"\\'e", "\u00e9"), (r"\\`e", "\u00e8"), (r"\\'a", "\u00e1"), (r'\\"o', "\u00f6"), (r'\\"u', "\u00fc"),
    (r"\{,\}", ","), (r"\{\}", ""), (r"`", "\u2018"), (r"~", "\u00a0"),
]

LABELS: dict[str, str] = {}


def expand(text: str, macros: dict[str, str], bib: dict[str, int]) -> str:
    for _ in range(4):
        before = text
        for name, val in macros.items():
            text = re.sub(rf"\\{name}(?![A-Za-z])(\{{\}})?", lambda _m, v=val: v, text)
        if text == before:
            break

    def cite(m):
        nums = sorted(bib.get(k.strip(), 0) for k in m.group(1).split(","))
        return "[" + ", ".join(str(n) for n in nums if n) + "]"

    text = re.sub(r"\\cite\{([^}]+)\}", cite, text)
    text = re.sub(r"\\ref\{([^}]+)\}", lambda m: LABELS.get(m.group(1), "?"), text)
    text = re.sub(r"\\label\{[^}]+\}", "", text)
    return text


_GREEK = {"alpha": "\u03b1", "beta": "\u03b2", "delta": "\u03b4", "eta": "\u03b7", "lambda": "\u03bb",
          "rho": "\u03c1", "sigma": "\u03c3", "tau": "\u03c4", "omega": "\u03c9", "ell": "\u2113",
          "Delta": "\u0394", "pi": "\u03c0"}
_OPS = {"le": "\u2264", "ge": "\u2265", "times": "\u00d7", "cdot": "\u00b7", "pm": "\u00b1", "in": "\u2208",
        "ldots": "\u2026", "star": "*", "dagger": "\u2020", "rightarrow": "\u2192", "odot": "\u2299"}
_SUB = str.maketrans("0123456789+-=()", "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089"
                                        "\u208a\u208b\u208c\u208d\u208e")


def math_to_text(src: str) -> str:
    """Best-effort unicode rendering for math kept inline as text."""
    s = re.sub(r"\\(?:mathbf|mathrm|text|hat)\{([^{}]*)\}", r"\1", src)
    s = re.sub(r"_\{([^{}]*)\}", lambda m: m.group(1).translate(_SUB), s)
    s = re.sub(r"_(\w)", lambda m: m.group(1).translate(_SUB), s)
    for name, ch in {**_GREEK, **_OPS}.items():
        s = re.sub(rf"\\{name}(?![A-Za-z])", ch, s)
    s = re.sub(r"\\[A-Za-z]+", "", s)
    return s.replace("{", "").replace("}", "").replace("\\", "").replace("^", "").strip()


def demath(text: str) -> str:
    return re.sub(r"\$([^$]+)\$", lambda m: math_to_text(m.group(1)), text)


def detex(text: str) -> str:
    for src, dst in SIMPLE_MATH.items():
        text = text.replace(src, dst)
    for pat, rep in TEXT_SUBS:
        text = re.sub(pat, rep, text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# Equations and figures
# ---------------------------------------------------------------------------
EQDIR.mkdir(exist_ok=True)
RASTER.mkdir(exist_ok=True)
EQ_DPI = 400


def crop(path: Path) -> None:
    im = Image.open(path).convert("RGB")
    bg = Image.new("RGB", im.size, (255, 255, 255))
    box = ImageChops.difference(im, bg).getbbox()
    if box:
        pad = 12
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad), min(im.height, box[3] + pad))
        im.crop(box).save(path)


def render_display(src: str) -> Path | None:
    """Typeset one display equation with pdfLaTeX, as a cropped PNG."""
    key = hashlib.md5(src.encode()).hexdigest()[:16]
    png = EQDIR / f"eqd_{key}.png"
    if png.exists():
        return png
    body = (r"\documentclass[10pt]{article}\usepackage{amsmath,amssymb}\pagestyle{empty}"
            r"\begin{document}\[" + src + r"\]\end{document}")
    tex = EQDIR / f"eqd_{key}.tex"
    tex.write_text(body, encoding="utf-8")
    try:
        subprocess.run([PDFLATEX, "-interaction=nonstopmode", "-output-directory", str(EQDIR), str(tex)],
                       capture_output=True, timeout=120, check=False)
        pdf = EQDIR / f"eqd_{key}.pdf"
        if not pdf.exists():
            return None
        subprocess.run([PDFTOPPM, "-r", str(EQ_DPI), "-png", "-singlefile", str(pdf), str(png.with_suffix(""))],
                       capture_output=True, timeout=120, check=True)
        crop(png)
        return png
    except Exception:
        return None
    finally:
        for ext in (".aux", ".log", ".tex", ".pdf"):
            (EQDIR / f"eqd_{key}{ext}").unlink(missing_ok=True)


def render_inline(latex: str, fontsize: int = 10) -> Path | None:
    src = latex.strip()
    if not src:
        return None
    key = hashlib.md5(f"{src}|{fontsize}".encode()).hexdigest()[:16]
    path = EQDIR / f"eq_{key}.png"
    if path.exists():
        return path
    fig = plt.figure(figsize=(0.01, 0.01))
    try:
        fig.text(0, 0, f"${src}$", fontsize=fontsize, math_fontfamily="stix")
        fig.savefig(path, dpi=400, bbox_inches="tight", pad_inches=0.02, transparent=True)
    except Exception:
        plt.close(fig)
        path.unlink(missing_ok=True)
        return None
    plt.close(fig)
    return path


def clean_inline(src: str) -> str:
    src = re.sub(r"\\!", "", src)
    src = re.sub(r"\\big[glr]?", "", src)
    src = src.replace(r"\tfrac", r"\frac").replace(r"\;", r"\,").replace(r"\quad", r"\ \ ")
    src = re.sub(r"\\mathrm\{clip\}", r"\\mathrm{clip}", src)
    return src.strip()


def figure_png(name: str, ext: str) -> Path | None:
    src = FIGDIR / f"{name}.{ext}"
    if not src.exists():
        return None
    if ext != "pdf":
        return src
    png = RASTER / f"{name}.png"
    if not png.exists() or png.stat().st_mtime < src.stat().st_mtime:
        subprocess.run([PDFTOPPM, "-r", "300", "-png", "-singlefile", str(src), str(png.with_suffix(""))],
                       capture_output=True, timeout=120, check=True)
    return png


# ---------------------------------------------------------------------------
# Document construction
# ---------------------------------------------------------------------------
PAGE_W, PAGE_H = Inches(8.5), Inches(11)
MARGIN = Inches(0.625)


def set_columns(section, n: int, space_in: float = 0.25) -> None:
    cols = section._sectPr.xpath("./w:cols")[0]
    cols.set(qn("w:num"), str(n))
    cols.set(qn("w:space"), str(int(space_in * 1440)))
    cols.set(qn("w:equalWidth"), "1")


def new_section(doc: Document, n_cols: int):
    sec = doc.add_section(WD_SECTION.CONTINUOUS)
    sec.page_width, sec.page_height = PAGE_W, PAGE_H
    sec.top_margin, sec.bottom_margin = Inches(0.75), Inches(1.0)
    sec.left_margin = sec.right_margin = MARGIN
    set_columns(sec, n_cols)
    return sec


def column_width_in(n_cols: int, space_in: float = 0.25) -> float:
    text_w = (PAGE_W - 2 * MARGIN) / 914400
    return text_w if n_cols <= 1 else (text_w - space_in * (n_cols - 1)) / n_cols


def style_doc(doc: Document) -> None:
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(10)
    st._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    pf = st.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing = 1.0
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def para(doc, text: str, size=10, bold=False, italic=False, align=None, first_indent=0.2, space_before=0,
         space_after=0):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.alignment = align if align is not None else WD_ALIGN_PARAGRAPH.JUSTIFY
    pf.first_line_indent = Inches(first_indent)
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    r = p.add_run(text)
    r.font.size = Pt(size)
    r.bold = bold
    r.italic = italic
    r.font.name = "Times New Roman"
    return p


def add_inline(doc, text: str, size=10, first_indent=0.2):
    """Paragraph whose inline math is rendered as small images (text if that fails)."""
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf.first_line_indent = Inches(first_indent)
    for part in re.split(r"(\$[^$]+\$)", text):
        if part.startswith("$") and part.endswith("$") and len(part) > 2:
            img = render_inline(clean_inline(part[1:-1]))
            if img:
                try:
                    p.add_run().add_picture(str(img), height=Pt(9))
                    continue
                except Exception:
                    pass
            r = p.add_run(math_to_text(part[1:-1]))
            r.italic = True
            r.font.size = Pt(size)
        elif part:
            r = p.add_run(part)
            r.font.size = Pt(size)
            r.font.name = "Times New Roman"
    return p


def set_table_width(table, total_width_in: float) -> None:
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    old = tbl_pr.find(qn("w:tblW"))
    if old is not None:
        tbl_pr.remove(old)
    tbl_w = OxmlElement("w:tblW")
    tbl_w.set(qn("w:w"), str(int(total_width_in * 1440)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_pr.append(tbl_w)
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)
    col_w = Inches(total_width_in / len(table.columns))
    for col in table.columns:
        col.width = col_w
    for row in table.rows:
        for cell in row.cells:
            cell.width = col_w


def add_table(doc, payload: str, macros, bib, table_width_in: float):
    """A booktabs-style LaTeX table as a Word table."""
    cap_m = re.search(r"\\caption\{(.*?)\}\s*\\label", payload, re.S)
    lab_m = re.search(r"\\label\{([^}]*)\}", payload)
    body_m = re.search(r"\\begin\{tabular\}\s*\{(?:[^{}]|\{[^{}]*\})*\}(.*?)\\end\{tabular\}", payload, re.S)
    if not body_m:
        return
    roman = LABELS.get(lab_m.group(1), "") if lab_m else ""
    caption = demath(detex(expand(cap_m.group(1), macros, bib))) if cap_m else ""
    cp = doc.add_paragraph()
    cp.paragraph_format.first_line_indent = Inches(0)
    cp.paragraph_format.space_before = Pt(8)
    cp.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cp.add_run(f"TABLE {roman}\n")
    r.font.size = Pt(8)
    r2 = cp.add_run(caption)
    r2.font.size = Pt(8)

    rows = []
    for raw in body_m.group(1).split(r"\\"):
        line = re.sub(r"\\(?:toprule|midrule|bottomrule|hline)", "", raw)
        line = re.sub(r"\\cmidrule(\([^)]*\))?\{[^}]*\}", "", line).strip()
        if not line:
            continue
        line = re.sub(r"\\multicolumn\{(\d+)\}\{[^{}]*\}\{([^{}]*)\}",
                      lambda m: m.group(2) + " &" * (int(m.group(1)) - 1), line)
        rows.append([demath(detex(expand(c, macros, bib))) for c in line.split("&")])
    if not rows:
        return
    width = max(len(r) for r in rows)
    t = doc.add_table(rows=len(rows), cols=width)
    t.style = "Table Grid"
    set_table_width(t, table_width_in)
    header_rows = 2 if len(rows) > 1 and not rows[0][0] else 1
    for i, cells in enumerate(rows):
        for jx in range(width):
            cell = t.cell(i, jx)
            cell.text = cells[jx] if jx < len(cells) else ""
            for par in cell.paragraphs:
                par.paragraph_format.first_line_indent = Inches(0)
                if jx > 0:
                    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                for run in par.runs:
                    run.font.size = Pt(7.5)
                    run.bold = i < header_rows
    foot = re.search(r"\\footnotesize\s*(.*?)\s*$", payload.split(r"\end{tabular}", 1)[1], re.S)
    if foot and foot.group(1).strip():
        para(doc, demath(detex(expand(foot.group(1), macros, bib))), size=7.5, first_indent=0, space_before=2)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def add_figure(doc, png: Path, caption: str, width_in: float):
    p = doc.add_paragraph()
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.first_line_indent = Inches(0)
    p.add_run().add_picture(str(png), width=Inches(width_in))
    c = doc.add_paragraph()
    c.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    c.paragraph_format.space_after = Pt(9)
    c.paragraph_format.first_line_indent = Inches(0)
    r = c.add_run(caption)
    r.font.size = Pt(8)


def parse_body(tex: str) -> list[tuple]:
    body = tex.split(r"\maketitle", 1)[1].split(r"\begin{thebibliography}", 1)[0]
    blocks: list[tuple] = []
    pos = 0
    pattern = re.compile(r"\\begin\{(abstract|IEEEkeywords|figure\*?|table\*?|enumerate|itemize|equation|align)\}"
                         r"(.*?)\\end\{\1\}|\\(section\*?|subsection)\{([^}]*)\}", re.S)
    for m in pattern.finditer(body):
        chunk = body[pos:m.start()]
        if chunk.strip():
            blocks.append(("text", chunk))
        pos = m.end()
        blocks.append((m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4)))
    if body[pos:].strip():
        blocks.append(("text", body[pos:]))
    return blocks


def build() -> None:
    tex = inline_inputs(strip_comments((HERE / "main.tex").read_text(encoding="utf-8")))
    macros = load_macros()
    bib = bib_order(tex)
    LABELS.clear()
    LABELS.update(label_map(tex))

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = PAGE_W, PAGE_H
    sec.top_margin, sec.bottom_margin = Inches(0.75), Inches(1.0)
    sec.left_margin = sec.right_margin = MARGIN
    style_doc(doc)

    title = re.search(r"\\title\{(.*?)\}\s*\n", tex, re.S).group(1)
    para(doc, detex(expand(title.replace("\\\\", " "), macros, bib)), size=22,
         align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0, space_after=10)
    names = re.findall(r"\\IEEEauthorblockN\{([^}]*)\}", tex)
    affs = re.findall(r"\\IEEEauthorblockA\{(.*?)\}\s*(?:\\and|\})", tex, re.S)
    for i, name in enumerate(names):
        para(doc, name, size=11, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0)
        if i < len(affs):
            aff = detex(expand(affs[i].replace("\\\\", ", "), macros, bib))
            para(doc, aff, size=9, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0, space_after=6)

    new_section(doc, 2)
    sec_no = sub_no = fig_seq = 0
    for kind, payload in parse_body(tex):
        if kind == "abstract":
            p = doc.add_paragraph()
            p.paragraph_format.first_line_indent = Inches(0.2)
            r = p.add_run("Abstract\u2014")
            r.bold = r.italic = True
            r.font.size = Pt(9)
            r2 = p.add_run(demath(detex(expand(payload, macros, bib))))
            r2.bold = True
            r2.font.size = Pt(9)
        elif kind == "IEEEkeywords":
            p = doc.add_paragraph()
            p.paragraph_format.first_line_indent = Inches(0.2)
            p.paragraph_format.space_before = Pt(6)
            r = p.add_run("Index Terms\u2014")
            r.bold = r.italic = True
            r.font.size = Pt(9)
            r2 = p.add_run(demath(detex(expand(payload, macros, bib))))
            r2.italic = True
            r2.font.size = Pt(9)
        elif kind in ("section", "section*"):
            t = demath(detex(expand(payload, macros, bib)))
            if kind == "section":
                sec_no += 1
                sub_no = 0
                t = f"{ROMAN[sec_no - 1]}.  {t.upper()}"
            else:
                t = t.upper()
            para(doc, t, size=10, align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0, space_before=10, space_after=3)
        elif kind == "subsection":
            sub_no += 1
            para(doc, f"{chr(64 + sub_no)}.  {detex(expand(payload, macros, bib))}", size=10, italic=True,
                 first_indent=0, space_before=6, space_after=2)
        elif kind in ("figure", "figure*"):
            m = re.search(r"figures/([A-Za-z0-9_]+)\.(pdf|jpg|png)", payload)
            cap = re.search(r"\\caption\{(.*?)\}\s*\\label", payload, re.S)
            if not m:
                continue
            fig_seq += 1
            png = figure_png(m.group(1), m.group(2))
            caption = f"Fig. {fig_seq}. " + (demath(detex(expand(cap.group(1), macros, bib))) if cap else "")
            if png is None:
                continue
            if kind == "figure*":
                new_section(doc, 1)
                add_figure(doc, png, caption, column_width_in(1) - 0.05)
                new_section(doc, 2)
            else:
                add_figure(doc, png, caption, column_width_in(2) - 0.1)
        elif kind in ("table", "table*"):
            add_table(doc, payload, macros, bib, column_width_in(2) - 0.05)
        elif kind in ("enumerate", "itemize"):
            for i, it in enumerate(re.split(r"\\item\s", payload)[1:], 1):
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Inches(0.18)
                p.paragraph_format.space_after = Pt(3)
                r = p.add_run((f"{i})  " if kind == "enumerate" else "\u2022  ") + demath(detex(expand(it, macros, bib))))
                r.font.size = Pt(10)
        elif kind in ("equation", "align"):
            lab = re.search(r"\\label\{([^}]+)\}", payload)
            src = re.sub(r"\\label\{[^}]+\}", "", payload)
            src = expand(src, macros, bib).replace(r"\nonumber", "").strip()
            if kind == "align":
                src = r"\begin{aligned}" + src + r"\end{aligned}"
            img = render_display(src)
            p = doc.add_paragraph()
            p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Inches(0)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(4)
            if img:
                w_px, _ = Image.open(img).size
                p.add_run().add_picture(str(img), width=Inches(min(w_px / EQ_DPI, column_width_in(2) - 0.45)))
            else:
                r = p.add_run(math_to_text(src))
                r.italic = True
            if lab:
                r = p.add_run(f"\u2003({LABELS.get(lab.group(1), '?')})")
                r.font.size = Pt(10)
        elif kind == "text":
            for chunk in re.split(r"\n\s*\n", payload):
                t = detex(expand(chunk, macros, bib))
                if t:
                    add_inline(doc, t)

    para(doc, "REFERENCES", size=10, align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0, space_before=10, space_after=3)
    bibsec = tex.split(r"\begin{thebibliography}", 1)[1].split(r"\end{thebibliography}", 1)[0]
    for m in re.finditer(r"\\bibitem\{([^}]+)\}(.*?)(?=\\bibitem|\Z)", bibsec, re.S):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.25)
        p.paragraph_format.first_line_indent = Inches(-0.25)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(f"[{bib[m.group(1)]}]  {detex(expand(m.group(2), macros, bib))}")
        r.font.size = Pt(8)

    doc.save(OUT)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    build()
