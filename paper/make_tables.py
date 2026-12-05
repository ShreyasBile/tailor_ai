"""The paper's tables (table_*.tex), generated from results/*.csv."""

from __future__ import annotations

import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE / "results"


def rd(name):
    with (RES / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


NAMES = {"chest": "Chest girth", "waist": "Waist girth", "hip": "Hip girth", "thigh": "Thigh girth",
         "calf": "Calf girth", "shoulder_width": "Shoulder breadth", "arm_length": "Arm length",
         "inseam": "Inseam (leg length)", "torso_length": "Torso length$^\\dagger$"}


def table_bodym():
    acc = rd("bodym_accuracy.csv")
    sil = {r["measurement"]: r for r in acc if r["setting"] == "silhouette"}
    pose = {r["measurement"]: r for r in acc if r["setting"] == "silhouette+pose"}
    rows = []
    for k, label in NAMES.items():
        s, p = sil[k], pose[k]
        rows.append(f"{label} & {float(s['mae_cm']):.1f} & {float(p['mae_cm']):.1f} & {float(p['bias_cm']):+.1f} & "
                    f"{100 * float(p['within_2cm']):.0f} & {100 * float(p['within_4cm']):.0f} \\\\")
    return r"""\begin{table}[t]
\caption{Measurement error on BodyM test-A (real subjects, tape-measured ground truth), in cm.
MAE with silhouettes alone and with the 2D joint detector; bias and hit rates for the latter.}
\label{tab:bodym}
\centering
\small
\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}lrrrrr@{}}
\toprule
 & \multicolumn{1}{c}{Silh.} & \multicolumn{4}{c}{Silhouettes + joints} \\
\cmidrule(lr){2-2}\cmidrule(l){3-6}
Measurement & MAE & MAE & Bias & $\le$2\,cm\,\% & $\le$4\,cm\,\% \\
\midrule
""" + "\n".join(rows) + r"""
\bottomrule
\end{tabular}

\smallskip
\footnotesize $^\dagger$BodyM's shoulder-to-crotch starts from a different shoulder landmark
than the garment-industry torso length; its error measures the definition gap.
\end{table}
"""


def table_sizes():
    ag = rd("size_agreement.csv")
    labels = {"full": "Full engine", "no-confidence": "No confidence weighting", "no-blocking": "No blocking rule",
              "one-dimension": "One-dimension lookup"}
    pmac = {"no-confidence": r"\McnemarPNoConf", "no-blocking": r"\McnemarPNoBlock", "one-dimension": r"\McnemarPOneDim"}
    rows = []
    for v, label in labels.items():
        s = next(r for r in ag if r["setting"] == "silhouette" and r["variant"] == v and r["category"] == "ALL")
        p = next(r for r in ag if r["setting"] == "silhouette+pose" and r["variant"] == v and r["category"] == "ALL")
        rows.append(f"{label} & {100 * float(s['exact']):.1f} & {100 * float(p['exact']):.1f} & "
                    f"{100 * float(p['within1']):.1f} & {pmac.get(v, '--')} \\\\")
    return r"""\begin{table}[t]
\caption{Agreement between the size recommended from the scan and from the tape measurements
(\NdecisionsPose{} garment--subject decisions). Each variant is compared with itself on tape
measurements; $p$ is an exact McNemar test against the full engine (exact agreement, with joints).}
\label{tab:sizes}
\centering
\small
\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}lrrrr@{}}
\toprule
 & Silh. & \multicolumn{2}{c}{Silh.\ + joints} & \\
\cmidrule(lr){2-2}\cmidrule(lr){3-4}
Variant & Exact\,\% & Exact\,\% & $\pm$1\,\% & $p$ \\
\midrule
""" + "\n".join(rows) + r"""
\bottomrule
\end{tabular}
\end{table}
"""


def table_helpers():
    hk = rd("helpers_k.csv")
    rows = []
    for k in ("4", "8", "16", "32", "48"):
        cells = []
        for g in ("tights", "skirt", "other"):
            r = next(x for x in hk if x["k"] == k and x["group"] == g)
            cells.append(f"{float(r['median_mm']):.1f} / {float(r['p95_mm']):.1f}")
        mark = r"$^\star$" if k == "32" else ""
        rows.append(f"{k}{mark} & " + " & ".join(cells) + " \\\\")
    return r"""\begin{table}[t]
\caption{Learned helper layers against exact ones on 60 unseen random bodies: median / 95th
percentile error (mm) by layer and neighbourhood size $K$ ($^\star$\,deployed).}
\label{tab:helpers}
\centering
\small
\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}rccc@{}}
\toprule
$K$ & Tights (\NhelperTights) & Skirt (\NhelperSkirt) & Other \\
\midrule
""" + "\n".join(rows) + r"""
\bottomrule
\end{tabular}
\end{table}
"""


def table_runtime():
    rt = {r["step"]: r for r in rd("runtime.csv")}
    spec = [
        ("Four-view scan $\\rightarrow$ body profile", "scan_pipeline", "s", "server"),
        ("Size recommendation (API)", "recommend_api", "ms", "server"),
        ("Helper layers for a body (warm)", "helpers_warm", "ms", "server"),
        ("Photo fitting-room preview", "photo_fit_api", "ms", "server"),
        ("Avatar GLB download + parse", "browser_avatar_load", "ms", "browser"),
        ("Helper layers download", "browser_helpers_fetch", "ms", "browser"),
        ("Garment fit, recommended size", "browser_fit", "ms", "browser"),
        ("Garment fit, one size down", "browser_fit_size_down", "ms", "browser"),
    ]
    rows = []
    for label, key, unit, where in spec:
        r = rt[key]
        p90 = f"{float(r['p90']):.1f}" if int(r["n"]) > 1 else "--"
        rows.append(f"{label} & {where} & {float(r['median']):.1f} & {p90} & {unit} \\\\")
    return r"""\begin{table}[t]
\caption{Latency on the development laptop (Intel CPU, no GPU used): median and 90th percentile.}
\label{tab:runtime}
\centering
\small
\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}llrrl@{}}
\toprule
Step & Where & Median & P90 & \\
\midrule
""" + "\n".join(rows) + r"""
\bottomrule
\end{tabular}
\end{table}
"""


def main():
    for name, fn in (("table_bodym", table_bodym), ("table_sizes", table_sizes), ("table_helpers", table_helpers),
                     ("table_runtime", table_runtime)):
        (HERE / f"{name}.tex").write_text(fn(), encoding="utf-8")
        print(name)


if __name__ == "__main__":
    main()
