"""The paper's figures (figures/*.pdf, *.jpg), from results/*.csv and the
fitting-room renders captured from the running app."""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
FIG = HERE / "figures"
FIG.mkdir(exist_ok=True)
RENDERS = HERE / "renders"

plt.rcParams.update({
    "font.family": "serif", "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8, "legend.fontsize": 7,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.spines.top": False, "axes.spines.right": False,
    "pdf.fonttype": 42,
})
C1, C2, C3, C4 = "#2f5d8a", "#d1843b", "#3c8d5a", "#a23b3b"
COL = 3.45  # IEEE column width, inches


def rd(name):
    with (RES / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fig_overview():
    fig, ax = plt.subplots(figsize=(7.1, 2.6))
    ax.set_xlim(0, 100)
    ax.set_ylim(-1, 35)
    ax.axis("off")

    def box(x, y, w, h, title, body, color):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2", fc=color, ec="#333",
                                    lw=0.6, alpha=0.95))
        ax.text(x + w / 2, y + h - 1.6, title, ha="center", va="top", fontsize=7.2, weight="bold")
        ax.text(x + w / 2, y + h - 5.4, body, ha="center", va="top", fontsize=5.9, linespacing=1.2)

    def arrow(x0, y0, x1, y1):
        ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=8, lw=0.8, color="#333"))

    box(0.5, 10, 13.5, 15, "Capture", "4 phone photos\n(front, back,\nleft, right)\n+ stated height", "#eef3f8")
    box(18, 10, 16.5, 15, "Measurement", "person masks,\n2D joints,\ntape-style girths\nand lengths, each\nwith a confidence", "#eef3f8")
    box(39, 19, 17, 14.5, "Body model", "Anny (MakeHuman\nbase mesh, CC0)\nfitted to all\nmeasurements", "#f3efe6")
    box(39, 0, 17, 15.5, "Size engine", "ease-aware interval\nscoring, confidence-\nweighted, blocks\nsizes that cannot\nclose", "#f3efe6")
    box(62, 19, 18, 14.5, "3D fitting room", "MakeHuman garment\nrecipes rebuilt on\nthe scanned body;\nsize = ease change", "#e8f2ea")
    box(62, 0, 18, 15.5, "Photo fitting room", "the shopper's own\nphoto; each size\ndrawn from the\nsame fit numbers\n(optional AI)", "#e8f2ea")
    box(84.5, 10, 15, 15, "Shopper", "recommended\nsize + reasons;\nevery size seen\non their body", "#f7e9e7")
    arrow(14.6, 17.5, 17.6, 17.5)
    arrow(35.0, 20, 38.6, 25)
    arrow(35.0, 15, 38.6, 9)
    arrow(56.5, 27, 61.6, 27)
    arrow(56.5, 6, 61.6, 6)
    arrow(56.5, 12, 61.6, 21.5)
    arrow(80.5, 26, 84.1, 21)
    arrow(80.5, 7, 84.1, 13)
    ax.text(59.0, 1.5, "fit\nnumbers", fontsize=5.2, ha="center", style="italic", color="#444")
    ax.text(59.0, 28.5, "body +\nhelpers", fontsize=5.2, ha="center", style="italic", color="#444")
    fig.savefig(FIG / "fig1_overview.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_bodym():
    acc = rd("bodym_accuracy.csv")
    order = ["chest", "waist", "hip", "thigh", "calf", "shoulder_width", "arm_length", "inseam"]
    lab = ["Chest", "Waist", "Hip", "Thigh", "Calf", "Shoul-\nder", "Arm", "Inseam"]
    sil = {r["measurement"]: float(r["mae_cm"]) for r in acc if r["setting"] == "silhouette"}
    pose = {r["measurement"]: float(r["mae_cm"]) for r in acc if r["setting"] == "silhouette+pose"}
    w4 = {r["measurement"]: float(r["within_4cm"]) for r in acc if r["setting"] == "silhouette+pose"}
    x = np.arange(len(order))
    fig, ax = plt.subplots(figsize=(COL, 1.9))
    ax.bar(x - 0.19, [sil[k] for k in order], 0.38, color="#b9c7d6", label="silhouettes")
    ax.bar(x + 0.19, [pose[k] for k in order], 0.38, color=C1, label="silhouettes + joints")
    ax.set_xticks(x, lab, rotation=0, fontsize=6.3)
    ax.set_ylabel("MAE (cm)")
    ax.set_ylim(0, 18)
    for i, k in enumerate(order):
        ax.text(i + 0.19, pose[k] + 0.4, f"{100 * w4[k]:.0f}%", ha="center", fontsize=5.5, color="#333")
    ax.legend(frameon=False, loc="upper right")
    ax.set_title("Labels: share within 4 cm (with joints)", fontsize=6.5, loc="left", color="#555")
    fig.savefig(FIG / "fig2_bodym.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_sizes():
    ag = rd("size_agreement.csv")
    cal = [r for r in rd("size_calibration.csv") if r["setting"] == "silhouette+pose"]
    cats = [("TOPS", "Top"), ("BOTTOMS", "Bottom"), ("DRESSES", "Dress"), ("OUTERWEAR", "Suit"), ("ALL", "All")]
    fig, (a, b) = plt.subplots(1, 2, figsize=(COL, 1.85), gridspec_kw={"width_ratios": [1.45, 1]})
    x = np.arange(len(cats))
    for j, (setting, color, name) in enumerate((("silhouette", "#b9c7d6", "silh."), ("silhouette+pose", C1, "silh.+joints"))):
        ex = [next(float(r["exact"]) for r in ag if r["setting"] == setting and r["variant"] == "full" and r["category"] == c) for c, _ in cats]
        w1 = [next(float(r["within1"]) for r in ag if r["setting"] == setting and r["variant"] == "full" and r["category"] == c) for c, _ in cats]
        off = -0.19 if j == 0 else 0.19
        a.bar(x + off, w1, 0.38, color=color, alpha=0.35)
        a.bar(x + off, ex, 0.38, color=color, label=name)
    a.set_xticks(x, [n for _, n in cats], fontsize=6.3)
    a.set_ylim(0, 1)
    a.set_ylabel("agreement with tape")
    a.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=6)
    a.text(0.0, -0.3, "solid: exact; pale: within one size", transform=a.transAxes, fontsize=5.6, color="#555")
    mc = [float(r["mean_conf"]) for r in cal]
    ex = [float(r["exact"]) for r in cal]
    n = [int(r["n"]) for r in cal]
    b.plot(mc, ex, "-o", color=C2, ms=3, lw=1)
    for xi, yi, ni in zip(mc, ex, n):
        b.text(xi, yi + 0.04, f"n={ni}", fontsize=5.3, ha="center")
    b.set_xlabel("engine's stated confidence")
    b.set_ylabel("exact agreement")
    b.set_ylim(0.3, 1.0)
    b.set_title("with joints", fontsize=6.3, loc="left", color="#555")
    b.set_xlim(0.2, 0.8)
    fig.tight_layout(w_pad=0.8)
    fig.savefig(FIG / "fig3_sizes.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_helpers():
    hk = rd("helpers_k.csv")
    fig, ax = plt.subplots(figsize=(COL, 1.8))
    for g, c, name in (("tights", C1, "tights layer"), ("skirt", C2, "skirt layer"), ("other", C3, "other")):
        rs = sorted((r for r in hk if r["group"] == g), key=lambda r: int(r["k"]))
        k = [int(r["k"]) for r in rs]
        ax.plot(k, [float(r["median_mm"]) for r in rs], "-o", color=c, ms=3, lw=1, label=name)
        ax.plot(k, [float(r["p95_mm"]) for r in rs], "--", color=c, lw=0.8)
    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xticks([4, 8, 16, 32, 48], ["4", "8", "16", "32", "48"])
    ax.set_xlabel("neighbouring body vertices $K$")
    ax.set_ylabel("helper error (mm)")
    ax.axvline(32, color="#999", lw=0.5, ls=":")
    ax.legend(frameon=False, fontsize=6, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    ax.text(4.1, 0.13, "solid: median; dashed: 95th percentile", fontsize=5.6, color="#555")
    fig.savefig(FIG / "fig4_helpers.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_fidelity():
    fid = rd("size_fidelity.csv")
    steps = [-2, -1, 0, 1, 2]
    fig, (a, b) = plt.subplots(1, 2, figsize=(COL, 1.85), gridspec_kw={"width_ratios": [1.3, 1]})
    for mode, c, name in (("offset", C2, "along offset"), ("normal", C1, "along normal")):
        med, lo, hi = [], [], []
        for s in steps:
            v = [float(r[f"clearance_mm_{mode}"]) for r in fid if int(r["step"]) == s]
            med.append(np.median(v))
            lo.append(np.min(v))
            hi.append(np.max(v))
        a.plot(steps, med, "-o", color=c, ms=3, lw=1, label=name)
        a.fill_between(steps, lo, hi, color=c, alpha=0.12, lw=0)
    a.axhline(0, color="#999", lw=0.5)
    a.set_xlabel("size step from recommended")
    a.set_ylabel("clearance (mm)")
    a.legend(frameon=False, fontsize=5.6, loc="upper left")
    modes = [("naive", "naive"), ("offset", "offset"), ("normal", "normal")]
    pen = [np.mean([float(r[f"penetrating_{m}"]) for r in fid if int(r["step"]) == -2]) for m, _ in modes]
    vis = [np.mean([float(r[f"visible_{m}"]) for r in fid if int(r["step"]) == -2]) for m, _ in modes]
    x = np.arange(3)
    b.bar(x - 0.18, [100 * p for p in pen], 0.36, color=C4, alpha=0.8, label="inside body")
    b.bar(x + 0.18, [100 * v for v in vis], 0.36, color="#555", label="visible")
    b.set_yscale("log")
    b.set_xticks(x, [n for _, n in modes], fontsize=6.3)
    b.set_ylabel("% of garment vertices")
    b.set_title("two sizes down", fontsize=6.5, loc="left", color="#555")
    b.legend(frameon=False, fontsize=5.6)
    fig.tight_layout(w_pad=0.8)
    fig.savefig(FIG / "fig5_fidelity.pdf", bbox_inches="tight")
    plt.close(fig)


def renders():
    for name in ("fig6_sizes.jpg", "fig7_garments.jpg", "fig8_catalog.jpg"):
        src = RENDERS / name
        if src.exists():
            shutil.copy(src, FIG / name)


def main():
    fig_overview()
    fig_bodym()
    fig_sizes()
    fig_helpers()
    fig_fidelity()
    renders()
    print(sorted(p.name for p in FIG.iterdir()))


if __name__ == "__main__":
    main()
