"""E5 — how long each step takes on the development laptop.

  * helper layers for a body (reconstruction service, warm; 20 shapes)
  * size recommendation (API, end to end)
  * photo fitting room preview, fast engine (API; a size not yet cached)
  * four-view scan to body profile (scripts/mvp-e2e.py, three runs)
  * the 3D fitting room in the browser (/dev/fit-bench, saved as
    results/runtime_browser.json by the capture step)

Writes results/runtime.csv and results/runtime_garments.csv.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time

import httpx
import numpy as np

from common import RESULTS, ROOT, write_csv
from app.bodymodel import anny_body as ab  # noqa: E402
from app.bodymodel import mh_helpers  # noqa: E402

API = "http://127.0.0.1:3000/v1"


def stats(name: str, xs: list[float], unit: str = "ms") -> dict:
    a = np.array(xs)
    return {"step": name, "n": len(a), "median": round(float(np.median(a)), 1), "p90": round(float(np.percentile(a, 90)), 1),
            "unit": unit}


def main() -> None:
    rows = []
    # Helper layers: first call builds the model; then warm, distinct shapes.
    t = time.perf_counter()
    mh_helpers.helpers(list(ab.default_params()), 1.0)
    rows.append(stats("helpers_cold", [1000 * (time.perf_counter() - t)]))
    rng = np.random.default_rng(5)
    warm = []
    for _ in range(20):
        p = ab.default_params().copy()
        p[: len(ab.PHENOTYPES)] = rng.uniform(0.2, 0.8, len(ab.PHENOTYPES))
        t = time.perf_counter()
        mh_helpers.helpers(list(p), 1.0)
        warm.append(1000 * (time.perf_counter() - t))
    rows.append(stats("helpers_warm", warm))

    with httpx.Client(base_url=API, timeout=120) as c:
        tok = c.post("/auth/session", json={"token": "shreyas-demo@tailorai.test"}).raise_for_status().json()
        c.headers["authorization"] = f"Bearer {tok['accessToken']}"
        rec_ms, fit_ms = [], []
        for slug in ("northline-crew-tee", "kinfolk-fisherman-sweater", "atelier-nove-shift-dress",
                     "denim-theory-cargo-pant", "northline-long-full-skirt", "atelier-nove-two-piece-suit"):
            for _ in range(3):
                t = time.perf_counter()
                r = c.post(f"/garments/{slug}/recommend", json={}).raise_for_status().json()
                rec_ms.append(1000 * (time.perf_counter() - t))
            for s in r["sizes"]:
                t = time.perf_counter()
                c.post(f"/garments/{slug}/fit-preview",
                       json={"mode": "product", "engine": "fast", "size": s["label"], "view": "back"})
                fit_ms.append(1000 * (time.perf_counter() - t))
        rows.append(stats("recommend_api", rec_ms))
        rows.append(stats("photo_fit_api", fit_ms))

    scans = []
    for _ in range(3):
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "mvp-e2e.py")], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", cwd=ROOT)
        m = re.search(r"scan completed in ([\d.]+)s", out.stdout)
        if m:
            scans.append(float(m.group(1)))
        print("scan run:", m.group(1) if m else "failed", "| passed:", re.findall(r"(\d+) passed, (\d+) failed", out.stdout))
    rows.append(stats("scan_pipeline", scans, "s"))

    browser = json.loads((RESULTS / "runtime_browser.json").read_text(encoding="utf-8"))
    rows.append(stats("browser_avatar_load", [browser["avatar_ms"]]))
    rows.append(stats("browser_helpers_fetch", [browser["helpers_ms"]]))
    g = browser["garments"]
    rows.append(stats("browser_fit", [x["fit_ms"] for x in g]))
    rows.append(stats("browser_fit_size_down", [x["size_down_ms"] for x in g]))
    write_csv("runtime.csv", rows)
    write_csv("runtime_garments.csv", g)
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
