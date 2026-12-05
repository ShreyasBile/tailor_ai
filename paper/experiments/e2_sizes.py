"""E2 — does the scan pick the size a tape measure would?

For every BodyM test photo (E1's predictions) and every garment in the shop
that suits the subject (men's / women's / unisex), the fit engine recommends
a size twice: from the scan's measurements (with their confidences) and from
the subject's tape measurements. Agreement is exact or within one size.

Variants, each compared with itself on tape measurements:
  full          the engine as deployed
  no-confidence every measurement trusted equally (confidence weighting off)
  no-blocking   a size the body can't close may still win
  one-dimension the classic chart lookup: the size whose range holds the
                key measurement (chest for tops, waist for bottoms)

Also records the engine's own confidence in each scan-based recommendation,
to test whether it predicts agreement.

Needs the API running (reads the catalogue's size charts) and E1's output.
Writes results/size_agreement.csv (per variant) and results/size_calibration.csv.
"""

from __future__ import annotations

import json
from collections import defaultdict

import httpx
import numpy as np

from common import CATALOG, RESULTS, read_csv, write_csv
from app.fit import engine as E  # noqa: E402

API = "http://127.0.0.1:3000/v1"
FIT_DIMS = ("chest", "waist", "hip", "thigh", "shoulder_width", "arm_length", "inseam")


def charts() -> list[dict]:
    path = RESULTS / "catalog_charts.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))["garments"]
    out = []
    with httpx.Client(base_url=API, timeout=30) as c:
        for g in cat:
            d = c.get(f"/garments/{g['slug']}").raise_for_status().json()
            out.append({
                "slug": d["slug"], "category": d["category"], "subcategory": d["subcategory"], "gender": d["gender"],
                "fitIntent": d["fitIntent"], "stretch": d["stretch"],
                "chart": [{"label": s["label"], "measurements": s["measurements"]} for s in d["sizeChart"]["sizes"]],
            })
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def one_dimension(body: dict, g: dict) -> str:
    key = "waist" if g["category"] == "BOTTOMS" else "chest"
    v = body[key]["value"]
    best, best_d = None, 1e9
    for s in g["chart"]:
        lo, hi = s["measurements"].get(key, (None, None)) if key in s["measurements"] else (None, None)
        if lo is None:
            continue
        d = 0.0 if lo <= v <= hi else min(abs(v - lo), abs(v - hi))
        if d < best_d:
            best, best_d = s["label"], d
    return best or g["chart"][len(g["chart"]) // 2]["label"]


def recommend(body: dict, g: dict, variant: str) -> tuple[str, float]:
    garment = {"category": g["category"].lower(), "fitIntent": g["fitIntent"].lower(),
               "stretch": g["stretch"].lower(), "subcategory": g["subcategory"]}
    if variant == "one-dimension":
        return one_dimension(body, g), 1.0
    saved_trust, saved_block = E._trust, set(E.BLOCKING)
    try:
        if variant == "no-confidence":
            E._trust = lambda c: 1.0
            body = {k: {"value": v["value"], "confidence": 1.0} for k, v in body.items()}
        if variant == "no-blocking":
            E.BLOCKING.clear()
        r = E.recommend(body, garment, g["chart"], "regular")
    finally:
        E._trust = saved_trust
        E.BLOCKING.clear()
        E.BLOCKING.update(saved_block)
    return r["recommendedSize"], float(r["confidence"]["value"])


def main() -> None:
    gs = charts()
    preds = read_csv("bodym_predictions.csv")
    by_photo: dict[tuple[str, str], dict] = defaultdict(lambda: {"pred": {}, "true": {}, "gender": ""})
    for r in preds:
        if r["measurement"] not in FIT_DIMS:
            continue
        key = (r["setting"], r["photo"])
        by_photo[key]["pred"][r["measurement"]] = {"value": float(r["pred_cm"]), "confidence": float(r["confidence"])}
        by_photo[key]["true"][r["measurement"]] = {"value": float(r["true_cm"]), "confidence": 1.0}
        by_photo[key]["gender"] = r["gender"]

    variants = ("full", "no-confidence", "no-blocking", "one-dimension")
    tallies = defaultdict(lambda: {"n": 0, "exact": 0, "within1": 0, "dist": []})
    calib, decisions = [], []
    for (setting, photo), d in by_photo.items():
        sex = "men" if d["gender"].lower().startswith("m") else "women"
        if not {"chest", "waist", "hip"} <= set(d["pred"]):
            continue
        for g in gs:
            if g["gender"] not in (sex, "unisex"):
                continue
            labels = [s["label"] for s in g["chart"]]
            for v in variants:
                truth_size, _ = recommend(d["true"], g, v)
                pred_size, conf = recommend(d["pred"], g, v)
                gap = abs(labels.index(pred_size) - labels.index(truth_size))
                decisions.append({"setting": setting, "photo": photo, "garment": g["slug"], "category": g["category"],
                                  "variant": v, "truth": truth_size, "pred": pred_size, "gap": gap,
                                  "confidence": round(conf, 3)})
                t = tallies[(setting, v, g["category"])]
                t["n"] += 1
                t["exact"] += gap == 0
                t["within1"] += gap <= 1
                t["dist"].append(gap)
                tall = tallies[(setting, v, "ALL")]
                tall["n"] += 1
                tall["exact"] += gap == 0
                tall["within1"] += gap <= 1
                tall["dist"].append(gap)
                if v == "full":
                    calib.append({"setting": setting, "confidence": round(conf, 3), "exact": int(gap == 0)})

    rows = []
    for (setting, v, cat), t in sorted(tallies.items()):
        rows.append({"setting": setting, "variant": v, "category": cat, "n": t["n"],
                     "exact": round(t["exact"] / t["n"], 4), "within1": round(t["within1"] / t["n"], 4),
                     "mean_gap": round(float(np.mean(t["dist"])), 3)})
    write_csv("size_agreement.csv", rows)
    write_csv("size_decisions.csv", decisions)

    # Does the engine's stated confidence predict agreement? Bin by confidence.
    crows = []
    for setting in sorted({c["setting"] for c in calib}):
        cs = [c for c in calib if c["setting"] == setting]
        edges = [0.0, 0.4, 0.55, 0.7, 0.85, 1.01]
        for lo, hi in zip(edges[:-1], edges[1:]):
            sel = [c for c in cs if lo <= c["confidence"] < hi]
            if sel:
                crows.append({"setting": setting, "conf_lo": lo, "conf_hi": min(hi, 1.0), "n": len(sel),
                              "mean_conf": round(float(np.mean([c["confidence"] for c in sel])), 3),
                              "exact": round(float(np.mean([c["exact"] for c in sel])), 4)})
    write_csv("size_calibration.csv", crows)
    for r in rows:
        if r["category"] == "ALL":
            print(f"{r['setting']:16s} {r['variant']:14s} n={r['n']:6d} exact {r['exact']:.1%} within1 {r['within1']:.1%}")
    for r in crows:
        print(r)


if __name__ == "__main__":
    main()
