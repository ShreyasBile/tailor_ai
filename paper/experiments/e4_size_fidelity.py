"""E4 — what a size change does to the fitted garment.

The fitting room shows the recommended size as the garment was made, and
other sizes by moving each vertex along its offset from the body by the
difference in ease (a size step of 8 cm girth is 8/2pi = 1.27 cm of radius).
This is a port of apps/web/src/lib/mh-garment.ts' sizing, run on bodies not
seen anywhere else, for every catalogue garment and size steps -2 ... +2.

Measured, per garment vertex, with the signed distance to the body surface
(nearest body vertex, along its outward normal):
  clearance      median standoff from the skin (mm)
  penetrating    share of vertices inside the body (< -1 mm), for
                 naive    offsets shifted by the ease difference only
                 ours     with the 2.5 mm floor and shape-keeping shrink
  visible        share of vertices inside the body *and* over skin that is
                 not hidden (the delete set + skin under the cloth)

Writes results/size_fidelity.csv.
"""

from __future__ import annotations

import base64
import json

import numpy as np
from scipy.spatial import cKDTree

from common import CATALOG, MODELS, ROOT, load_script, write_csv

BG = load_script("build3d", ROOT / "scripts" / "build-3d-garments.py")
from app.bodymodel import anny_body as ab  # noqa: E402

STEPS = (-2, -1, 0, 1, 2)
GIRTH_PER_STEP_CM = 8.0
N_BODIES = 12


def b64(s: str, dt) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), dtype=dt)


def normals(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    vn = np.zeros_like(v)
    for k in range(3):
        np.add.at(vn, f[:, k], fn)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
    if float(np.mean(np.sum(vn * (v - v.mean(axis=0)), axis=1))) < 0:
        vn = -vn
    return vn


def smooth_normals(pos: np.ndarray, m: dict) -> np.ndarray:
    idx = b64(m["index"], np.uint32).reshape(-1, 3)
    orig = b64(m["orig"], np.int32)
    fn = np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]])
    acc = np.zeros((orig.max() + 1, 3))
    for k in range(3):
        np.add.at(acc, orig[idx[:, k]], fn)
    n = acc[orig]
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def sized(ext: np.ndarray, m: dict, step: int, mode: str, bn: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """mode: naive (offset direction, nothing else), offset (offset direction,
    2.5 mm floor, shape-keeping shrink: the first deployed version), normal
    (the garment's own normal, standoff from the nearest body point: final)."""
    refs = b64(m["refs"], np.int32).reshape(-1, 3)
    w = b64(m["weights"], np.float32).reshape(-1, 3)
    off = b64(m["offsets"], np.float32).reshape(-1, 3).astype(np.float64)
    sc = []
    for i, ax in enumerate("xyz"):
        a, b, d = m["scale"][ax]
        sc.append(abs(ext[a, i] - ext[b, i]) / (d or 1))
    anchor = np.einsum("nk,nkc->nc", w, ext[refs])
    o = off * np.array(sc)
    p0 = anchor + o
    on_arm = np.abs(anchor[:, 0]) > 0.2 * (np.ptp(ext[:13718, 1]) / 1.75)
    d = np.full(len(o), step * GIRTH_PER_STEP_CM / (2 * np.pi) / 100)
    d[on_arm] *= 0.5
    if mode in ("naive", "offset"):
        length = np.linalg.norm(o, axis=1)
        if mode == "naive":
            target = length + d
        else:
            shrink = np.where(d < 0, np.clip((0.025 - length) / 0.015, 0, 1), 1.0)
            target = np.maximum(0.0025, length + d * shrink)
        k = np.where(length > 1e-9, target / np.maximum(length, 1e-9), 1.0)
        return anchor + o * k[:, None], anchor
    near = b64(m["near"], np.int32)
    n0 = smooth_normals(p0, m)
    if np.sum(n0[::7] * bn[near[::7]]) < 0:
        n0 = -n0
    body = ext[:13718]
    standoff = np.sum((p0 - body[near]) * bn[near], axis=1)
    d = np.where(d < 0, d * np.clip((0.025 - standoff) / 0.015, 0, 1), d)
    target = standoff + d
    target = np.where(d < 0, np.maximum(target, np.minimum(standoff, 0.0025)), target)
    return p0 + n0 * (target - standoff)[:, None], anchor


def main() -> None:
    std, full = BG.models()
    bidx = std.base_mesh_vertex_indices.numpy()
    fidx = full.base_mesh_vertex_indices.numpy()
    row_of = np.full(int(fidx.max()) + 1, -1)
    row_of[fidx] = np.arange(len(fidx))
    in_body = np.zeros(len(row_of), bool)
    in_body[bidx] = True
    ext_rows = np.concatenate([row_of[bidx], row_of[np.nonzero(~in_body)[0]]])
    faces = ab.faces()
    rng = np.random.default_rng(99)
    bodies = []
    for _ in range(N_BODIES):
        p = np.zeros_like(ab.default_params())
        p[: len(ab.PHENOTYPES)] = rng.uniform(0.0, 1.0, len(ab.PHENOTYPES))
        p[len(ab.PHENOTYPES):] = rng.uniform(-0.8, 0.8, len(ab.LOCAL_CHANGES))
        ext = ab._to_pipeline_frame(BG.rest(full, p))[ext_rows]
        body = ext[: len(bidx)]
        bodies.append((ext, body, normals(body, faces), cKDTree(body)))

    cat = json.loads(CATALOG.read_text(encoding="utf-8"))["garments"]
    rows = []
    for g in cat:
        m = json.loads((MODELS / f"{g['slug']}.json").read_text(encoding="utf-8"))
        hide = np.zeros(len(bidx), bool)
        hide[b64(m["hide"], np.int32)] = True
        for step in STEPS:
            acc = {f"{k}_{mode}": [] for k in ("clear", "in", "visible") for mode in ("naive", "offset", "normal")}
            for ext, body, bn, tree in bodies:
                for mode in ("naive", "offset", "normal"):
                    pos, _ = sized(ext, m, step, mode, bn)
                    _, nn = tree.query(pos)
                    sd = np.sum((pos - body[nn]) * bn[nn], axis=1)
                    inside = sd < -0.001
                    acc[f"in_{mode}"].append(inside.mean())
                    acc[f"clear_{mode}"].append(np.median(sd))
                    acc[f"visible_{mode}"].append((inside & ~hide[nn]).mean())
            row = {"slug": g["slug"], "category": g["subcategory"], "step": step}
            for mode in ("naive", "offset", "normal"):
                row[f"clearance_mm_{mode}"] = round(1000 * float(np.mean(acc[f"clear_{mode}"])), 2)
                row[f"penetrating_{mode}"] = round(float(np.mean(acc[f"in_{mode}"])), 4)
                row[f"visible_{mode}"] = round(float(np.mean(acc[f"visible_{mode}"])), 4)
            rows.append(row)
        r = [x for x in rows if x["slug"] == g["slug"]]
        print(f"{g['slug']:34s} clear(normal) " + " ".join(f"{x['clearance_mm_normal']:6.1f}" for x in r)
              + "  | clear(offset) " + " ".join(f"{x['clearance_mm_offset']:6.1f}" for x in r)
              + f"  | in(-2) naive {r[0]['penetrating_naive']:.1%} offset {r[0]['penetrating_offset']:.1%}"
              f" normal {r[0]['penetrating_normal']:.1%} visible {r[0]['visible_normal']:.2%}")
    write_csv("size_fidelity.csv", rows)


if __name__ == "__main__":
    main()
