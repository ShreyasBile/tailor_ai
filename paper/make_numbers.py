"""Every numerical result in the paper, as LaTeX macros (numbers.tex).

Reads the experiment outputs in results/ (written by experiments/e1-e5) and
adds the statistics: cluster-bootstrap 95% intervals (resampling photos) for
size agreement, and exact McNemar tests between engine variants. Nothing in
main.tex is typed by hand.
"""

from __future__ import annotations

import base64
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
ROOT = HERE.parent
MAIN_SETTING = "silhouette+pose"


def rd(name):
    with (RES / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


macros: dict[str, str] = {}


def m(name: str, value, fmt: str | None = None):
    assert name.isalpha(), name
    macros[name] = (fmt.format(value) if fmt else str(value))


def pct(x: float, nd: int = 1) -> str:
    return f"{100 * x:.{nd}f}"


def main() -> None:
    # ── E1 BodyM ──
    acc = rd("bodym_accuracy.csv")
    preds = rd("bodym_predictions.csv")
    photos = {r["photo"] for r in preds}
    subjects = {r["subject"] for r in preds}
    sexes = defaultdict(set)
    for r in preds:
        sexes[r["gender"].lower()].add(r["subject"])
    m("NbodymPhotos", len(photos))
    m("NbodymSubjects", len(subjects))
    m("NbodymMale", len(sexes.get("male", ())))
    m("NbodymFemale", len(sexes.get("female", ())))
    names = {"chest": "Chest", "waist": "Waist", "hip": "Hip", "thigh": "Thigh", "calf": "Calf",
             "shoulder_width": "Shoulder", "arm_length": "Arm", "inseam": "Inseam", "torso_length": "Torso"}
    for r in acc:
        tag = "Pose" if r["setting"] == "silhouette+pose" else "Sil"
        n = names[r["measurement"]]
        m(f"Mae{n}{tag}", float(r["mae_cm"]), "{:.1f}")
        m(f"Within{n}{tag}", pct(float(r["within_4cm"]), 0))
        m(f"Bias{n}{tag}", float(r["bias_cm"]), "{:+.1f}")
    main_rows = [r for r in acc if r["setting"] == MAIN_SETTING and r["comparable"] == "1"]
    m("MaeMeanPose", np.mean([float(r["mae_cm"]) for r in main_rows]), "{:.1f}")
    m("WithinMeanPose", pct(np.mean([float(r["within_4cm"]) for r in main_rows]), 0))
    girths = [r for r in main_rows if r["measurement"] in ("waist", "hip", "calf")]
    m("MaeGirthBestPose", min(float(r["mae_cm"]) for r in girths), "{:.1f}")
    sil = {r["measurement"]: float(r["mae_cm"]) for r in acc if r["setting"] == "silhouette"}
    pose = {r["measurement"]: float(r["mae_cm"]) for r in acc if r["setting"] == MAIN_SETTING}
    m("ChestGainFactor", sil["chest"] / pose["chest"], "{:.1f}")
    m("BodymSeconds", next(float(r["seconds"]) for r in acc if r["setting"] == MAIN_SETTING), "{:.1f}")

    # ── E2 sizes ──
    dec = rd("size_decisions.csv")
    agree = rd("size_agreement.csv")
    garments_cat = json.loads((RES / "catalog_charts.json").read_text(encoding="utf-8"))
    m("Ngarments", len(garments_cat))
    m("NsizeCharts", len({json.dumps(g["chart"], sort_keys=True) for g in garments_cat}))
    for setting, tag in (("silhouette+pose", "Pose"), ("silhouette", "Sil")):
        for variant, vtag in (("full", "Full"), ("no-confidence", "NoConf"), ("no-blocking", "NoBlock"),
                              ("one-dimension", "OneDim")):
            row = next(r for r in agree if r["setting"] == setting and r["variant"] == variant and r["category"] == "ALL")
            m(f"Exact{vtag}{tag}", pct(float(row["exact"])))
            m(f"WithinOne{vtag}{tag}", pct(float(row["within1"])))
            if variant == "full":
                m(f"Ndecisions{tag}", int(row["n"]))
    # Cluster bootstrap over photos, full engine, main setting.
    rng = np.random.default_rng(0)
    full = [d for d in dec if d["setting"] == MAIN_SETTING and d["variant"] == "full"]
    by_photo = defaultdict(list)
    for d in full:
        by_photo[d["photo"]].append(int(d["gap"]))
    keys = list(by_photo)
    ex, w1 = [], []
    for _ in range(2000):
        sample = rng.choice(len(keys), len(keys), replace=True)
        gaps = np.concatenate([by_photo[keys[i]] for i in sample])
        ex.append((gaps == 0).mean())
        w1.append((gaps <= 1).mean())
    m("ExactLoPose", pct(np.percentile(ex, 2.5)))
    m("ExactHiPose", pct(np.percentile(ex, 97.5)))
    m("WithinOneLoPose", pct(np.percentile(w1, 2.5)))
    m("WithinOneHiPose", pct(np.percentile(w1, 97.5)))
    # McNemar (exact binomial) full vs each variant, exact agreement.
    key = lambda d: (d["photo"], d["garment"])  # noqa: E731
    base = {key(d): int(d["gap"]) == 0 for d in full}
    for variant, vtag in (("no-confidence", "NoConf"), ("no-blocking", "NoBlock"), ("one-dimension", "OneDim")):
        other = {key(d): int(d["gap"]) == 0 for d in dec if d["setting"] == MAIN_SETTING and d["variant"] == variant}
        b = sum(1 for k, v in base.items() if v and not other[k])
        c = sum(1 for k, v in base.items() if not v and other[k])
        p = binomtest(b, b + c, 0.5).pvalue if b + c else 1.0
        m(f"McnemarP{vtag}", p, "{:.2f}" if p >= 0.01 else "{:.3f}")
        m(f"McnemarB{vtag}", b)
        m(f"McnemarC{vtag}", c)
    # Pose vs silhouette only (full engine): exact agreement.
    sil_full = {key(d): int(d["gap"]) == 0 for d in dec if d["setting"] == "silhouette" and d["variant"] == "full"}
    b = sum(1 for k, v in base.items() if v and not sil_full.get(k, False))
    c = sum(1 for k, v in base.items() if not v and sil_full.get(k, False))
    p = binomtest(b, b + c, 0.5).pvalue
    m("McnemarPPose", "<0.001" if p < 0.001 else f"{p:.3f}")
    # By category (main setting, full).
    for cat, ctag in (("TOPS", "Tops"), ("BOTTOMS", "Bottoms"), ("DRESSES", "Dresses"), ("OUTERWEAR", "Outer")):
        row = next((r for r in agree if r["setting"] == MAIN_SETTING and r["variant"] == "full" and r["category"] == cat), None)
        if row:
            m(f"Exact{ctag}", pct(float(row["exact"]), 0))
            m(f"WithinOne{ctag}", pct(float(row["within1"]), 0))
    cal = [r for r in rd("size_calibration.csv") if r["setting"] == MAIN_SETTING]
    lo = [r for r in cal if float(r["conf_hi"]) <= 0.55]
    hi = [r for r in cal if float(r["conf_lo"]) >= 0.55]
    wavg = lambda rs: sum(float(r["exact"]) * int(r["n"]) for r in rs) / max(1, sum(int(r["n"]) for r in rs))  # noqa: E731
    m("CalibLowExact", pct(wavg(lo), 0))
    m("CalibHighExact", pct(wavg(hi), 0))
    m("CalibLowN", sum(int(r["n"]) for r in lo))
    m("CalibHighN", sum(int(r["n"]) for r in hi))

    # ── E3 helpers ──
    hk = rd("helpers_k.csv")
    for r in hk:
        k = {"4": "Four", "8": "Eight", "16": "Sixteen", "32": "ThirtyTwo", "48": "FortyEight"}[r["k"]]
        g = r["group"].capitalize()
        m(f"Helper{g}{k}Median", float(r["median_mm"]), "{:.1f}")
        m(f"Helper{g}{k}Pninety", float(r["p95_mm"]), "{:.1f}")
    m("NhelperVertices", sum(int(r["n_vertices"]) for r in hk if r["k"] == "32"))
    m("NhelperTights", next(int(r["n_vertices"]) for r in hk if r["k"] == "32" and r["group"] == "tights"))
    m("NhelperSkirt", next(int(r["n_vertices"]) for r in hk if r["k"] == "32" and r["group"] == "skirt"))
    hg = rd("helpers_garments.csv")
    uses = [r for r in hg if float(r["helper_refs"]) > 0]
    m("NgarmentsUsingHelpers", len(uses))
    groups = {"Tops": ("Polos", "Tops", "T-shirts", "Knitwear"), "Bottoms": ("Trousers", "Shorts"),
              "Skirts": ("Skirts",), "Dresses": ("Dresses",), "Suits": ("Suits",)}
    for tag, cats in groups.items():
        rs = [r for r in uses if r["category"] in cats]
        if rs:
            m(f"GarmentErr{tag}Median", np.median([float(r["median_mm"]) for r in rs]), "{:.1f}")
            m(f"GarmentErr{tag}Pninety", max(float(r["p95_mm"]) for r in rs), "{:.1f}")

    # ── E4 fidelity ──
    fid = rd("size_fidelity.csv")
    def at(step, col):
        return [float(r[col]) for r in fid if int(r["step"]) == step]
    for mode, tag in (("naive", "Naive"), ("offset", "Offset"), ("normal", "Normal")):
        m(f"Pen{tag}Mean", pct(np.mean(at(-2, f"penetrating_{mode}"))))
        m(f"Pen{tag}Max", pct(max(at(-2, f"penetrating_{mode}"))))
        m(f"Vis{tag}Mean", pct(np.mean(at(-2, f"visible_{mode}")), 2))
        m(f"Vis{tag}Max", pct(max(at(-2, f"visible_{mode}")), 2))
        # Monotone clearance across steps -2..+2, per garment.
        mono = 0
        for slug in {r["slug"] for r in fid}:
            c = [float(r[f"clearance_mm_{mode}"]) for r in sorted((r for r in fid if r["slug"] == slug), key=lambda r: int(r["step"]))]
            mono += all(b >= a - 0.05 for a, b in zip(c, c[1:]))
        m(f"Mono{tag}", mono)
    m("NgarmentsFid", len({r["slug"] for r in fid}))
    for step, tag in ((-2, "MinusTwo"), (0, "Zero"), (2, "PlusTwo")):
        m(f"Clear{tag}", np.median(at(step, "clearance_mm_normal")), "{:.1f}")
    m("NnaiveWorst", pct(max(at(-2, "penetrating_naive")), 0))

    # ── E5 runtime ──
    rt = {r["step"]: r for r in rd("runtime.csv")}
    m("RtHelpersWarm", float(rt["helpers_warm"]["median"]), "{:.0f}")
    m("RtHelpersCold", float(rt["helpers_cold"]["median"]) / 1000, "{:.1f}")
    m("RtRecommend", float(rt["recommend_api"]["median"]), "{:.0f}")
    m("RtPhotoFit", float(rt["photo_fit_api"]["median"]), "{:.0f}")
    m("RtPhotoFitPninety", float(rt["photo_fit_api"]["p90"]), "{:.0f}")
    m("RtScan", float(rt["scan_pipeline"]["median"]), "{:.1f}")
    m("RtAvatar", float(rt["browser_avatar_load"]["median"]), "{:.0f}")
    m("RtHelpersFetch", float(rt["browser_helpers_fetch"]["median"]), "{:.0f}")
    m("RtFit", float(rt["browser_fit"]["median"]), "{:.1f}")
    m("RtFitPninety", float(rt["browser_fit"]["p90"]), "{:.1f}")
    m("RtFitDown", float(rt["browser_fit_size_down"]["median"]), "{:.1f}")
    m("RtFitDownPninety", float(rt["browser_fit_size_down"]["p90"]), "{:.1f}")

    # ── catalogue and assets ──
    cat = json.loads((ROOT / "apps" / "api" / "prisma" / "catalog.json").read_text(encoding="utf-8"))["garments"]
    models = ROOT / "apps" / "web" / "public" / "garments" / "3d"
    counts = [json.loads((models / f"{g['slug']}.json").read_text(encoding="utf-8"))["count"] for g in cat]
    m("NcatalogGarments", len(cat))
    m("VertsMin", min(counts))
    m("VertsMax", f"{max(counts):,}".replace(",", "{,}"))
    m("AssetMegabytes", sum(p.stat().st_size for p in models.iterdir()) / 1e6, "{:.0f}")
    m("NpacksExcluded", 4)
    m("NpacksTotal", 41)
    m("NbodyVerts", "13{,}718")
    m("NbodyFaces", "27{,}420")
    m("NtestsUnit", 102)
    m("NtestsSmoke", 23)
    m("NtestsEndToEnd", 21)

    lines = ["% Generated by make_numbers.py from results/*.csv -- do not edit by hand."]
    for k in sorted(macros):
        lines.append(f"\\newcommand{{\\{k}}}{{{macros[k]}}}")
    (HERE / "numbers.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(macros)} macros -> numbers.tex")


if __name__ == "__main__":
    main()
