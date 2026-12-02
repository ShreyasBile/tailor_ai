"""The 3D catalogue: every garment has a usable model, and the helper layers
the garments hang on follow the shopper's body."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[3]
CATALOG = ROOT / "apps" / "api" / "prisma" / "catalog.json"
MODELS = ROOT / "apps" / "web" / "public" / "garments" / "3d"
N_BODY, N_HELPERS = 13718, 5440


def _arr(b64: str, dtype) -> np.ndarray:
    return np.frombuffer(base64.b64decode(b64), dtype=dtype)


def test_every_catalogue_garment_has_a_cc0_3d_model():
    garments = json.loads(CATALOG.read_text(encoding="utf-8"))["garments"]
    assert len(garments) >= 20
    for g in garments:
        m = json.loads((MODELS / f"{g['slug']}.json").read_text(encoding="utf-8"))
        assert m["license"] == "CC0", g["slug"]
        refs = _arr(m["refs"], np.int32)
        assert len(refs) == 3 * m["count"]
        assert refs.min() >= 0 and refs.max() < N_BODY + N_HELPERS
        idx = _arr(m["index"], np.uint32)
        assert len(idx) % 3 == 0 and idx.max() < m["count"]
        assert (MODELS / m["texture"]).exists() if m["texture"] else True
        assert (ROOT / "apps" / "web" / "public" / "garments" / f"{g['slug']}.jpg").exists(), "catalogue photo"


@pytest.fixture(scope="module")
def body_and_helpers():
    from app.bodymodel import anny_body as ab
    from app.bodymodel import mh_helpers

    shape = ab.to_shape(ab.default_params()) if hasattr(ab, "to_shape") else list(ab.default_params())
    body = ab.build(shape, 1.0).vertices
    return body, mh_helpers.helpers(shape, 1.0)


def test_helper_layers_follow_the_body(body_and_helpers):
    body, helpers = body_and_helpers
    assert helpers.shape == (N_HELPERS, 3)
    # The tights layer (base vertices 15328-18001) sits just off the skin.
    from app.bodymodel import anny_body as ab

    bidx = ab._model().base_mesh_vertex_indices.numpy()
    in_body = np.zeros(19158, bool)
    in_body[bidx] = True
    extra = np.nonzero(~in_body)[0]
    tights = helpers[(extra >= 15328) & (extra < 18002)]
    d, _ = cKDTree(body).query(tights)
    assert np.median(d) < 0.015 and np.percentile(d, 95) < 0.04


def test_learned_helpers_match_the_exact_ones(body_and_helpers):
    body, helpers = body_and_helpers
    reg = json.loads((MODELS / "helpers.json").read_text(encoding="utf-8"))
    k = reg["k"]
    nb = _arr(reg["neighbours"], np.int32).reshape(-1, k)
    w = _arr(reg["weights"], np.float32).reshape(-1, k)
    approx = np.einsum("ek,ekc->ec", w, body[nb])
    err = np.linalg.norm(approx - helpers, axis=1)
    assert np.median(err) < 0.01  # under a centimetre for the default body
