import * as THREE from "three";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";

/**
 * An original brain, generated from formulas: smooth unions of ellipsoids for the lobes, winding noise contours
 * for the folds. No model files, textures or movie assets. Axes: x left/right, y up, z towards the forehead.
 */
type V3 = readonly [number, number, number];

export interface BrainGeometry {
  body: THREE.BufferGeometry;
  points: THREE.BufferGeometry;
  links: THREE.BufferGeometry;
  pointCount: number;
}

export function random(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function smoothstep(a: number, b: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

function hash(x: number, y: number, z: number): number {
  let h = Math.imul(x, 374761393) ^ Math.imul(y, 668265263) ^ Math.imul(z, 2147483647);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
}

function noise(x: number, y: number, z: number): number {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const zi = Math.floor(z);
  const fade = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
  const u = fade(x - xi);
  const v = fade(y - yi);
  const w = fade(z - zi);
  const mix = (a: number, b: number, t: number) => a + (b - a) * t;
  const edge = (dy: number, dz: number) => mix(hash(xi, yi + dy, zi + dz), hash(xi + 1, yi + dy, zi + dz), u);
  return mix(mix(edge(0, 0), edge(1, 0), v), mix(edge(0, 1), edge(1, 1), v), w);
}

/** 0 on top of a fold, 1 at the bottom of a groove. */
function groove(x: number, y: number, z: number): number {
  const wx = x + 0.22 * noise(x * 3 + 7, y * 3, z * 3);
  const wy = y + 0.22 * noise(x * 3, y * 3 + 19, z * 3);
  const wz = z + 0.22 * noise(x * 3, y * 3, z * 3 + 31);
  const v = noise(wx * 3.1 + 11, wy * 3.1 + 5, wz * 3.1 + 3) + 0.3 * noise(wx * 5.5, wy * 5.5, wz * 5.5);
  return 1 - smoothstep(0, 0.62, Math.abs(Math.sin(v * 14)));
}

function ellipsoid(p: V3, c: V3, r: V3): number {
  const x = p[0] - c[0];
  const y = p[1] - c[1];
  const z = p[2] - c[2];
  const k0 = Math.hypot(x / r[0], y / r[1], z / r[2]);
  const k1 = Math.hypot(x / (r[0] * r[0]), y / (r[1] * r[1]), z / (r[2] * r[2]));
  return k1 === 0 ? -Math.min(...r) : (k0 * (k0 - 1)) / k1;
}

function union(a: number, b: number, k: number): number {
  const h = Math.max(k - Math.abs(a - b), 0) / k;
  return Math.min(a, b) - (h * h * k) / 4;
}

/** Signed distance to one hemisphere (right side; the left is its mirror). Negative is inside. */
function hemisphere(p: V3): number {
  let d = ellipsoid(p, [0.27, 0.12, -0.02], [0.5, 0.64, 0.98]);
  d = union(d, ellipsoid(p, [0.24, 0.08, 0.58], [0.4, 0.48, 0.47]), 0.12);
  d = union(d, ellipsoid(p, [0.23, 0.02, -0.68], [0.37, 0.43, 0.4]), 0.12);
  d = union(d, ellipsoid(p, [0.5, -0.36, 0.2], [0.24, 0.23, 0.56]), 0.05);
  return Math.max(d, 0.022 - p[0]);
}

const cerebellum = (p: V3) => ellipsoid(p, [0, -0.52, -0.66], [0.56, 0.27, 0.36]);

function stem(p: V3): number {
  const t = Math.min(1, Math.max(0, (-0.3 - p[1]) / 0.85));
  const radius = 0.17 - 0.07 * t;
  const d = Math.hypot(p[0], p[2] + 0.22 + 0.2 * t) - radius;
  return Math.max(d, -1.15 - p[1], p[1] + 0.25);
}

/** Wraps a sphere of directions onto the outermost surface of `field` seen from `centre`. */
function wrap(
  detail: number,
  centre: V3,
  field: (p: V3) => number,
  crease: (p: V3) => number,
  depth: number,
  mirror: boolean,
): THREE.BufferGeometry {
  const raw = new THREE.IcosahedronGeometry(1, detail);
  raw.deleteAttribute("uv");
  raw.deleteAttribute("normal");
  const g = mergeVertices(raw, 1e-5);
  const pos = g.getAttribute("position");
  const creases = new Float32Array(pos.count);
  for (let i = 0; i < pos.count; i++) {
    const d: V3 = [pos.getX(i), pos.getY(i), pos.getZ(i)];
    const at = (t: number): V3 => [centre[0] + d[0] * t, centre[1] + d[1] * t, centre[2] + d[2] * t];
    let outside = 1.6;
    while (outside > 0.05 && field(at(outside)) > 0) outside -= 0.05;
    let inside = outside;
    outside += 0.05;
    for (let k = 0; k < 9; k++) {
      const m = (inside + outside) / 2;
      if (field(at(m)) > 0) outside = m;
      else inside = m;
    }
    const c = crease(at(inside));
    const p = at(inside - depth * c);
    pos.setXYZ(i, mirror ? -p[0] : p[0], p[1], p[2]);
    creases[i] = c;
  }
  g.setAttribute("crease", new THREE.BufferAttribute(creases, 1));
  if (mirror) {
    const index = g.getIndex();
    if (index) {
      for (let i = 0; i < index.count; i += 3) {
        const a = index.getX(i);
        index.setX(i, index.getX(i + 1));
        index.setX(i + 1, a);
      }
    }
  }
  g.computeVertexNormals();
  return g;
}

function merge(parts: readonly THREE.BufferGeometry[]): THREE.BufferGeometry {
  const position: number[] = [];
  const normal: number[] = [];
  const crease: number[] = [];
  const index: number[] = [];
  for (const g of parts) {
    const base = position.length / 3;
    for (const v of g.getAttribute("position").array) position.push(v);
    for (const v of g.getAttribute("normal").array) normal.push(v);
    for (const v of g.getAttribute("crease").array) crease.push(v);
    for (const v of g.getIndex()?.array ?? []) index.push(v + base);
  }
  const out = new THREE.BufferGeometry();
  out.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  out.setAttribute("normal", new THREE.Float32BufferAttribute(normal, 3));
  out.setAttribute("crease", new THREE.Float32BufferAttribute(crease, 1));
  out.setIndex(index);
  return out;
}

/** Points spread evenly over the surface, in random order so any prefix still covers the whole brain. */
function scatter(body: THREE.BufferGeometry, count: number, rnd: () => number): THREE.BufferGeometry {
  const pos = body.getAttribute("position");
  const cr = body.getAttribute("crease");
  const nor = body.getAttribute("normal");
  const index = body.getIndex();
  if (!index) throw new Error("brain mesh must be indexed");
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  const c = new THREE.Vector3();
  const triangles = index.count / 3;
  const area = new Float64Array(triangles);
  let total = 0;
  for (let t = 0; t < triangles; t++) {
    a.fromBufferAttribute(pos, index.getX(t * 3));
    b.fromBufferAttribute(pos, index.getX(t * 3 + 1)).sub(a);
    c.fromBufferAttribute(pos, index.getX(t * 3 + 2)).sub(a);
    total += b.cross(c).length();
    area[t] = total;
  }
  const position = new Float32Array(count * 3);
  const normal = new Float32Array(count * 3);
  const crease = new Float32Array(count);
  const seed = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    const want = rnd() * total;
    let lo = 0;
    let hi = triangles - 1;
    while (lo < hi) {
      const m = (lo + hi) >> 1;
      if ((area[m] ?? 0) < want) lo = m + 1;
      else hi = m;
    }
    const ia = index.getX(lo * 3);
    const ib = index.getX(lo * 3 + 1);
    const ic = index.getX(lo * 3 + 2);
    let u = rnd();
    let v = rnd();
    if (u + v > 1) {
      u = 1 - u;
      v = 1 - v;
    }
    const w = 1 - u - v;
    a.fromBufferAttribute(nor, ia);
    const lift = 0.006 + 0.012 * rnd();
    position[i * 3] = pos.getX(ia) * w + pos.getX(ib) * u + pos.getX(ic) * v + a.x * lift;
    position[i * 3 + 1] = pos.getY(ia) * w + pos.getY(ib) * u + pos.getY(ic) * v + a.y * lift;
    position[i * 3 + 2] = pos.getZ(ia) * w + pos.getZ(ib) * u + pos.getZ(ic) * v + a.z * lift;
    a.toArray(normal, i * 3);
    crease[i] = cr.getX(ia);
    seed[i] = rnd();
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(position, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(normal, 3));
  g.setAttribute("crease", new THREE.BufferAttribute(crease, 1));
  g.setAttribute("seed", new THREE.BufferAttribute(seed, 1));
  return g;
}

/** Neuron-like links between neighbouring surface points. */
function connect(points: THREE.BufferGeometry, nodes: number, reach: number, rnd: () => number): THREE.BufferGeometry {
  const src = points.getAttribute("position");
  const nor = points.getAttribute("normal");
  const p = Array.from({ length: Math.min(nodes, src.count) }, (_, i) =>
    new THREE.Vector3().fromBufferAttribute(src, i).addScaledVector(new THREE.Vector3().fromBufferAttribute(nor, i), 0.02),
  );
  const position: number[] = [];
  const phase: number[] = [];
  const degree = new Uint8Array(p.length);
  for (let i = 0; i < p.length; i++) {
    for (let j = i + 1; j < p.length; j++) {
      const a = p[i];
      const b = p[j];
      if (!a || !b || (degree[i] ?? 0) >= 3 || (degree[j] ?? 0) >= 3 || a.distanceTo(b) > reach) continue;
      degree[i] = (degree[i] ?? 0) + 1;
      degree[j] = (degree[j] ?? 0) + 1;
      const f = rnd();
      position.push(a.x, a.y, a.z, b.x, b.y, b.z);
      phase.push(f, f + 0.2);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  g.setAttribute("phase", new THREE.Float32BufferAttribute(phase, 1));
  return g;
}

const cache = new Map<boolean, BrainGeometry>();

/** Built once per window and kept: generating the full brain takes a moment. Do not dispose the result. */
export function getBrain(compact: boolean): BrainGeometry {
  const cached = cache.get(compact);
  if (cached) return cached;
  const rnd = random(1977);
  const folds = (p: V3) => groove(p[0], p[1], p[2]);
  const detail = compact ? 26 : 56;
  const body = merge([
    wrap(detail, [0.34, 0.02, 0], hemisphere, folds, 0.055, false),
    // Different folds on the left: real hemispheres are not mirror images.
    wrap(detail, [0.34, 0.02, 0], hemisphere, (p) => groove(p[0] + 4.3, p[1], p[2]), 0.055, true),
    wrap(compact ? 14 : 34, [0, -0.52, -0.66], cerebellum, (p) => 0.5 + 0.5 * Math.sin(p[1] * 85 + p[2] * 22), 0.02, false),
    wrap(compact ? 8 : 16, [0, -0.7, -0.31], stem, () => 0.15, 0, false),
  ]);
  const pointCount = compact ? 7_000 : 60_000;
  const points = scatter(body, pointCount, rnd);
  const links = connect(points, compact ? 260 : 1_800, compact ? 0.22 : 0.105, rnd);
  const brain = { body, points, links, pointCount };
  cache.set(compact, brain);
  return brain;
}
