"""E1 — measurement accuracy on BodyM (real people, tape-measured).

BodyM (Amazon, CC BY-NC 4.0) is used for evaluation only: nothing in the
engine is fitted to it. Each test photo gives a front and a side silhouette
and the subject's recorded height, which stands in for the height a user
types into the app. Two settings: silhouettes alone, and silhouettes with
the 2D joint detector run on them (the app runs it on the real photos).

Writes results/bodym_predictions.csv (one row per photo and measurement:
prediction, confidence, tape truth) and results/bodym_accuracy.csv.
"""

from __future__ import annotations

import time

import cv2
import numpy as np

from common import BODYM, ROOT, load_script, write_csv

V = load_script("validate_bodym", ROOT / "scripts" / "validate-bodym.py")
from app.scan import measure as M  # noqa: E402
from app.scan import pose as P  # noqa: E402

MAPPING = V.MAPPING
NOT_COMPARABLE = set(V.NOT_COMPARABLE)


def main() -> None:
    photo_to_subject = {r["photo_id"]: r["subject_id"] for r in V.read_csv("subject_to_photo_map.csv")}
    truth = {r["subject_id"]: r for r in V.read_csv("measurements.csv")}
    hwg = {r["subject_id"]: r for r in V.read_csv("hwg_metadata.csv")}

    rows, timing = [], {}
    for setting in ("silhouette", "silhouette+pose"):
        started = time.perf_counter()
        n_ok = n_fail = 0
        for mask_path in sorted((BODYM / "mask").glob("*.png")):
            pid = mask_path.stem
            sid = photo_to_subject.get(pid)
            side_path = BODYM / "mask_left" / mask_path.name
            if sid is None or sid not in truth or sid not in hwg or not side_path.exists():
                continue
            front = (cv2.imread(str(mask_path), 0) > 127).astype(np.uint8) * 255
            side = (cv2.imread(str(side_path), 0) > 127).astype(np.uint8) * 255
            front, side = P.largest_component(front), P.largest_component(side)
            pose = V.silhouette_pose(front) if setting == "silhouette+pose" else None
            try:
                meas = M.extract({"front": M.ViewData("front", front, pose), "left": M.ViewData("left", side)},
                                 float(hwg[sid]["height_cm"]))
            except ValueError:
                n_fail += 1
                continue
            n_ok += 1
            for ours, theirs in MAPPING.items():
                if ours not in meas:
                    continue
                rows.append({
                    "setting": setting, "photo": pid, "subject": sid, "gender": hwg[sid].get("gender", ""),
                    "height_cm": hwg[sid]["height_cm"], "measurement": ours,
                    "pred_cm": round(meas[ours].value, 2), "confidence": round(meas[ours].confidence, 3),
                    "true_cm": float(truth[sid][theirs]),
                })
        timing[setting] = (n_ok, n_fail, time.perf_counter() - started)
        print(f"{setting}: {n_ok} photos measured, {n_fail} failed, {timing[setting][2]:.1f}s")

    write_csv("bodym_predictions.csv", rows)

    summary = []
    for setting in ("silhouette", "silhouette+pose"):
        n_ok, n_fail, secs = timing[setting]
        for k in MAPPING:
            e = np.array([r["pred_cm"] - r["true_cm"] for r in rows if r["setting"] == setting and r["measurement"] == k])
            if len(e) == 0:
                continue
            a = np.abs(e)
            summary.append({
                "setting": setting, "measurement": k, "n": len(e),
                "mae_cm": round(float(a.mean()), 2), "median_abs_cm": round(float(np.median(a)), 2),
                "bias_cm": round(float(e.mean()), 2), "within_2cm": round(float((a <= 2).mean()), 3),
                "within_4cm": round(float((a <= 4).mean()), 3), "comparable": int(k not in NOT_COMPARABLE),
                "photos": n_ok, "failed": n_fail, "seconds": round(secs, 1),
            })
    write_csv("bodym_accuracy.csv", summary)
    for s in summary:
        print(f"{s['setting']:16s} {s['measurement']:14s} n={s['n']:4d} MAE {s['mae_cm']:5.2f}  "
              f"<=2cm {s['within_2cm']:.0%}  <=4cm {s['within_4cm']:.0%}")


if __name__ == "__main__":
    main()
