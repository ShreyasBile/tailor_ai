"""E3 — rebuilding MakeHuman's helper layers from the body alone.

The 3D garments hang off MakeHuman helper geometry (tights, skirt) that the
shopper's body mesh doesn't carry. The API computes it exactly from the
stored shape; offline, the browser falls back to a learned affine blend of K
nearby body vertices. This measures, on bodies not used for learning:

  * helper error by layer, for K = 4 ... 48 neighbours;
  * how far each catalogue garment's vertices move when fitted with the
    learned helpers (K = 32, deployed) instead of the exact ones.

Writes results/helpers_k.csv and results/helpers_garments.csv.
"""

from __future__ import annotations

import base64
import json
import time

import numpy as np
from scipy.spatial import cKDTree

from common import CATALOG, MODELS, ROOT, load_script, write_csv

BG = load_script("build3d", ROOT / "scripts" / "build-3d-garments.py")
from app.bodymodel import anny_body as ab  # noqa: E402

TRAIN, TEST = 240, 60
KS = (4, 8, 16, 32, 48)
GROUPS = (("tights", 15328, 18002), ("skirt", 18002, 18722), ("other", 0, 15328))


def sample_params(n: int, seed: int) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        p = np.zeros_like(ab.default_params())
        p[: len(ab.PHENOTYPES)] = rng.uniform(0.0, 1.0, len(ab.PHENOTYPES))
        p[len(ab.PHENOTYPES):] = rng.uniform(-0.8, 0.8, len(ab.LOCAL_CHANGES))
        out.append(p)
    return out


def fit_weights(B: np.ndarray, E: np.ndarray, nbr: np.ndarray) -> np.ndarray:
    k = nbr.shape[1]
    W = np.zeros((E.shape[1], k))
    for e in range(E.shape[1]):
        X = B[:, nbr[e], :]
        D = X[:, 1:, :] - X[:, :1, :]
        y = E[:, e, :] - X[:, 0, :]
        A = D.transpose(0, 2, 1).reshape(-1, k - 1)
        t = y.reshape(-1)
        lam = 1e-6 * np.trace(A.T @ A) / (k - 1)
        a = np.linalg.solve(A.T @ A + lam * np.eye(k - 1), A.T @ t)
        W[e] = np.concatenate([[1 - a.sum()], a])
    return W


def b64(s: str, dt) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), dtype=dt)


def fit_garment(ext: np.ndarray, m: dict) -> np.ndarray:
    refs = b64(m["refs"], np.int32).reshape(-1, 3)
    w = b64(m["weights"], np.float32).reshape(-1, 3)
    off = b64(m["offsets"], np.float32).reshape(-1, 3)
    sc = []
    for i, ax in enumerate("xyz"):
        a, b, d = m["scale"][ax]
        sc.append(abs(ext[a, i] - ext[b, i]) / (d or 1))
    return np.einsum("nk,nkc->nc", w, ext[refs]) + off * np.array(sc)


def main() -> None:
    std, full = BG.models()
    bidx = std.base_mesh_vertex_indices.numpy()
    fidx = full.base_mesh_vertex_indices.numpy()
    row_of = np.full(int(fidx.max()) + 1, -1)
    row_of[fidx] = np.arange(len(fidx))
    in_body = np.zeros(len(row_of), bool)
    in_body[bidx] = True
    extra_base = np.nonzero(~in_body)[0]
    body_rows, extra_rows = row_of[bidx], row_of[extra_base]

    def bodies(params):
        Bs, Es = [], []
        for p in params:
            v = BG.rest(full, p)
            Bs.append(v[body_rows])
            Es.append(v[extra_rows])
        return np.stack(Bs), np.stack(Es)

    t0 = time.perf_counter()
    Btr, Etr = bodies([ab.default_params()] + sample_params(TRAIN, seed=7))
    Bte, Ete = bodies(sample_params(TEST, seed=2026))
    print(f"bodies built in {time.perf_counter() - t0:.0f}s")

    tree = cKDTree(Btr[0])
    rows, weights32, nbr32 = [], None, None
    for k in KS:
        _, nbr = tree.query(Etr[0], k=k)
        t1 = time.perf_counter()
        W = fit_weights(Btr, Etr, nbr)
        secs = time.perf_counter() - t1
        pred = np.einsum("ek,sekc->sec", W, Bte[:, nbr, :])
        err = np.linalg.norm(pred - Ete, axis=2) * 1000  # mm, (test, helpers)
        for name, lo, hi in GROUPS:
            sel = (extra_base >= lo) & (extra_base < hi)
            e = err[:, sel].reshape(-1)
            rows.append({"k": k, "group": name, "n_vertices": int(sel.sum()), "median_mm": round(float(np.median(e)), 2),
                         "mean_mm": round(float(e.mean()), 2), "p95_mm": round(float(np.percentile(e, 95)), 2),
                         "max_mm": round(float(e.max()), 2), "fit_seconds": round(secs, 1)})
        print(f"K={k}: " + ", ".join(f"{r['group']} {r['median_mm']}/{r['p95_mm']} mm" for r in rows[-3:]))
        if k == 32:
            weights32, nbr32 = W, nbr
    write_csv("helpers_k.csv", rows)

    # Garments fitted with learned (K = 32) vs exact helpers.
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))["garments"]
    grows = []
    for g in cat:
        m = json.loads((MODELS / f"{g['slug']}.json").read_text(encoding="utf-8"))
        ds = []
        for s in range(TEST):
            # Garment offsets are in MakeHuman's axes (y up): the avatar frame.
            body = ab._to_pipeline_frame(Bte[s])
            exact = np.concatenate([body, ab._to_pipeline_frame(Ete[s])])
            learned = np.concatenate([body, np.einsum("ek,ekc->ec", weights32, body[nbr32])])
            ds.append(np.linalg.norm(fit_garment(learned, m) - fit_garment(exact, m), axis=1) * 1000)
        d = np.concatenate(ds)
        refs = b64(m["refs"], np.int32)
        grows.append({"slug": g["slug"], "category": g["subcategory"], "vertices": m["count"],
                      "helper_refs": round(float((refs >= len(bidx)).mean()), 3),
                      "median_mm": round(float(np.median(d)), 2), "p95_mm": round(float(np.percentile(d, 95)), 2),
                      "max_mm": round(float(d.max()), 2)})
        print(f"  {g['slug']:34s} helper refs {grows[-1]['helper_refs']:.0%}  median {grows[-1]['median_mm']} mm  "
              f"p95 {grows[-1]['p95_mm']} mm")
    write_csv("helpers_garments.csv", grows)


if __name__ == "__main__":
    main()
