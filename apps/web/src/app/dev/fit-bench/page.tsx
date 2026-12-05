'use client';

/**
 * Timing of the 3D fitting room's work in this browser, for the paper:
 * loading the signed-in user's avatar, its helper layers (API), and fitting
 * every catalogue garment (as modelled, and one size down) — median of 15 runs.
 * Results appear as JSON in #out.
 *
 *   /dev/fit-bench
 */

import { useEffect, useState } from 'react';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { api } from '@/lib/api';
import { decodeHelpers, extended, fitMhGarment, loadMhGarment } from '@/lib/mh-garment';
import { DEFAULT_LANDMARKS } from '@/lib/tryon';
import type { AvatarRender, FitDimension } from '@/lib/types';

const median = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)]!;
};

const dim = (name: string, outsideCm: number) =>
  ({ name, label: name, body: 0, range: [0, 0], weight: 1, score: 1, verdict: 'good fit', roomCm: -outsideCm, outsideCm }) as FitDimension;

export default function FitBench() {
  const [out, setOut] = useState('running…');
  useEffect(() => {
    (async () => {
      const t0 = performance.now();
      const avatar = await api<AvatarRender>('/me/avatar');
      const gltf = await new GLTFLoader().loadAsync(avatar.assets.glb!.url);
      let mesh: THREE.Mesh | null = null;
      gltf.scene.traverse((o) => {
        if ((o as THREE.Mesh).isMesh && !mesh) mesh = o as THREE.Mesh;
      });
      const geo = (mesh as unknown as THREE.Mesh).geometry.clone();
      geo.computeVertexNormals();
      const tAvatar = performance.now() - t0;
      const t1 = performance.now();
      const h = await api<{ positions: string }>('/me/avatar/helpers');
      const helpers = decodeHelpers(h.positions);
      const tHelpers = performance.now() - t1;
      const body = geo.getAttribute('position').array as Float32Array;
      const bodyNormals = geo.getAttribute('normal').array as Float32Array;
      const ext = extended(body, helpers);
      geo.computeBoundingBox();
      const y0 = geo.boundingBox!.min.y,
        H = geo.boundingBox!.max.y - y0;
      const catalog: { slug: string }[] = await fetch('/garments/3d/catalog-slugs.json')
        .then((r) => r.json())
        .catch(() => []);
      const rows = [];
      for (const { slug } of catalog) {
        const g = await loadMhGarment(slug);
        if (!g) continue;
        const base = { landmarks: DEFAULT_LANDMARKS, y0, H, bodyNormals, lengthCm: 0 };
        const rec = [dim('chest', 0), dim('waist', 0), dim('hip', 0)];
        const down = [dim('chest', 8), dim('waist', 8), dim('hip', 8)];
        const asModelled: number[] = [];
        const sizeDown: number[] = [];
        for (let r = 0; r < 15; r++) {
          let s = performance.now();
          fitMhGarment(ext, g, { ...base, dims: rec, recDims: rec });
          asModelled.push(performance.now() - s);
          s = performance.now();
          fitMhGarment(ext, g, { ...base, dims: down, recDims: rec, lengthCm: -4 });
          sizeDown.push(performance.now() - s);
        }
        rows.push({
          slug,
          vertices: g.count,
          triangles: g.index.length / 3,
          fit_ms: +median(asModelled).toFixed(2),
          size_down_ms: +median(sizeDown).toFixed(2),
        });
      }
      setOut(
        JSON.stringify(
          {
            userAgent: navigator.userAgent,
            avatar_ms: +tAvatar.toFixed(1),
            helpers_ms: +tHelpers.toFixed(1),
            body_vertices: body.length / 3,
            helper_vertices: helpers.length / 3,
            garments: rows,
          },
          null,
          1,
        ),
      );
    })().catch((e) => setOut(`error: ${String(e)}`));
  }, []);
  return (
    <pre id="out" style={{ padding: 16, fontSize: 12 }}>
      {out}
    </pre>
  );
}
