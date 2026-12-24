import * as THREE from "three";
import type { Point } from "./head";

/** Repeatable random numbers, so V.O.I.D. looks the same every time. */
export function randomizer(seed: number): () => number {
  let s = seed;
  return () => {
    s = (s * 16807) % 2147483647;
    return s / 2147483647;
  };
}

// Height of the hairline by angle around the head: 0 is the forehead, pi the back of the neck.
const HAIRLINE: readonly (readonly [number, number])[] = [
  [0, 0.86], [0.35, 0.87], [0.62, 0.865], [0.82, 0.8], [0.98, 0.66], [1.12, 0.56], [1.26, 0.3], [1.42, 0.3],
  [1.52, 0.5], [2.05, 0.52], [2.25, 0.34], [2.5, 0.06], [Math.PI, -0.02],
];

function hairline(angle: number): number {
  for (let i = 1; i < HAIRLINE.length; i++) {
    const [a0, h0] = HAIRLINE[i - 1] ?? [0, 0];
    const [a1, h1] = HAIRLINE[i] ?? [0, 0];
    if (angle <= a1) return h0 + (h1 - h0) * THREE.MathUtils.smoothstep(angle, a0, a1);
  }
  return -0.02;
}

/** How much hair grows at a point of the skin, from 0 to 1. */
export function hairAt(x: number, y: number, z: number): number {
  if (Math.abs(x) > 0.565 && y < 0.62) return 0; // ears
  const wave = 0.012 * Math.sin(x * 31) + 0.01 * Math.sin(z * 43 + x * 17);
  return THREE.MathUtils.smoothstep(y - hairline(Math.atan2(Math.abs(x), z + 0.25)) + wave, -0.015, 0.07);
}

interface Growth {
  /** Points on the skin where hairs start, with their normals. */
  root: THREE.Vector3;
  normal: THREE.Vector3;
  comb: THREE.Vector3;
  length: number;
  lift: number;
  width: number;
  shade: number;
  /** Nearest skin vertex, for hairs that move with an expression. */
  vertex: number;
}

const SEGMENTS = 6;

/** Flat ribbons turned towards the viewer by the shader. `follow` adds how expression shapes move each root. */
function ribbons(hairs: readonly Growth[], skin: THREE.BufferGeometry, follow: readonly number[]): THREE.BufferGeometry {
  const n = hairs.length * (SEGMENTS + 1) * 2;
  const data = {
    position: new Float32Array(n * 3),
    along: new Float32Array(n * 3),
    normal: new Float32Array(n * 3),
    /** Side of the ribbon, distance along it, width, shade. */
    strand: new Float32Array(n * 4),
  };
  const moves = follow.map(() => new Float32Array(n * 3));
  const index = new Uint32Array(hairs.length * SEGMENTS * 6);
  const p = new THREE.Vector3();
  const d = new THREE.Vector3();
  let v = 0;
  let k = 0;
  for (const h of hairs) {
    p.copy(h.root);
    for (let s = 0; s <= SEGMENTS; s++) {
      const t = s / SEGMENTS;
      // Stands up at the root, then lies down along the way it is combed.
      d.copy(h.comb).addScaledVector(h.normal, h.lift * (1 - t) ** 1.5 - 0.12 * t).normalize();
      for (const side of [-1, 1]) {
        p.toArray(data.position, v * 3);
        d.toArray(data.along, v * 3);
        h.normal.toArray(data.normal, v * 3);
        data.strand.set([side, t, h.width, h.shade], v * 4);
        follow.forEach((shape, m) => {
          const from = skin.morphAttributes.position?.[shape];
          if (from) for (let c = 0; c < 3; c++) (moves[m] as Float32Array)[v * 3 + c] = from.array[h.vertex * 3 + c] ?? 0;
        });
        v++;
      }
      if (s < SEGMENTS) {
        const a = v - 2;
        index.set([a, a + 1, a + 2, a + 2, a + 1, a + 3], k);
        k += 6;
      }
      p.addScaledVector(d, h.length / SEGMENTS);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setIndex(new THREE.BufferAttribute(index, 1));
  g.setAttribute("position", new THREE.BufferAttribute(data.position, 3));
  g.setAttribute("along", new THREE.BufferAttribute(data.along, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(data.normal, 3));
  g.setAttribute("strand", new THREE.BufferAttribute(data.strand, 4));
  moves.forEach((m, i) => g.setAttribute(`move${i}`, new THREE.BufferAttribute(m, 3)));
  return g;
}

/** Short hair, longer on top and swept back. */
export function growHair(skin: THREE.BufferGeometry, count: number): THREE.BufferGeometry {
  const random = randomizer(11);
  const position = skin.getAttribute("position");
  const normal = skin.getAttribute("normal");
  const index = skin.getIndex();
  if (!index) throw new Error("skin has no index");
  const corners = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()] as const;
  const edges = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()] as const;
  // Triangles that carry hair, with running totals of their area so that hair is spread evenly.
  const triangles: number[] = [];
  const totals: number[] = [];
  let total = 0;
  for (let t = 0; t < index.count; t += 3) {
    corners.forEach((c, i) => c.fromBufferAttribute(position, index.getX(t + i)));
    const density = Math.max(...corners.map((c) => hairAt(c.x, c.y, c.z)));
    if (density <= 0) continue;
    total += edges[0].subVectors(corners[1], corners[0]).cross(edges[1].subVectors(corners[2], corners[0])).length();
    triangles.push(t);
    totals.push(total);
  }
  const hairs: Growth[] = [];
  for (let i = 0; i < count; i++) {
    const at = random() * total;
    let low = 0;
    let high = totals.length - 1;
    while (low < high) {
      const mid = (low + high) >> 1;
      if ((totals[mid] ?? 0) < at) low = mid + 1;
      else high = mid;
    }
    const t = triangles[low] ?? 0;
    let [u, w] = [random(), random()];
    if (u + w > 1) [u, w] = [1 - u, 1 - w];
    const root = new THREE.Vector3();
    const out = new THREE.Vector3();
    [1 - u - w, u, w].forEach((share, c) => {
      const vertex = index.getX(t + c);
      root.addScaledVector(corners[0].fromBufferAttribute(position, vertex), share);
      out.addScaledVector(corners[1].fromBufferAttribute(normal, vertex), share);
    });
    const density = hairAt(root.x, root.y, root.z);
    if (random() > density * 1.4) continue;
    out.normalize();
    const top = THREE.MathUtils.smoothstep(root.y, 0.74, 1.0);
    const front = THREE.MathUtils.smoothstep(root.z, -0.15, 0.3) * top;
    // Neighbouring hairs share a direction, which is what makes locks.
    const lock = Math.sin(root.x * 47 + root.z * 13) * 0.5 + Math.sin(root.z * 61 - root.x * 29 + 1.7) * 0.5;
    // Swept across from a soft side parting.
    const part = THREE.MathUtils.lerp(-1, 0.7, THREE.MathUtils.smoothstep(root.x + 0.03 * lock, 0.24, 0.4));
    const comb = new THREE.Vector3(
      part * 0.75 * top + 0.2 * lock * top,
      -0.75 * (1 - top) + 0.2 * front,
      -0.75 - 0.25 * lock,
    ).add(new THREE.Vector3(random() - 0.5, random() - 0.5, random() - 0.5).multiplyScalar(0.3));
    comb.addScaledVector(out, -comb.dot(out)).normalize();
    const edge = 0.55 + 0.45 * density;
    hairs.push({
      root: root.addScaledVector(out, -0.004),
      normal: out,
      comb,
      length: (0.05 + 0.15 * top + 0.05 * front) * (0.75 + 0.5 * random()) * edge,
      lift: 0.24 + 0.06 * top + 0.34 * front * edge,
      width: (0.0016 + 0.001 * random()) * edge,
      shade: random(),
      vertex: 0,
    });
  }
  return ribbons(hairs, skin, []);
}

/** Where a hair starts: the nearest skin vertex, and the point moved onto the skin there. */
function settle(root: THREE.Vector3, near: readonly number[], position: THREE.BufferAttribute | THREE.InterleavedBufferAttribute): number {
  let vertex = 0;
  let best = Infinity;
  for (const v of near) {
    const dist = (position.getX(v) - root.x) ** 2 + (position.getY(v) - root.y) ** 2 + (position.getZ(v) - root.z) ** 2;
    if (dist < best) [best, vertex] = [dist, v];
  }
  return vertex;
}

function around(skin: THREE.BufferGeometry, low: number, high: number): number[] {
  const position = skin.getAttribute("position");
  const near: number[] = [];
  for (let v = 0; v < position.count; v++) {
    if (position.getY(v) > low && position.getY(v) < high && position.getZ(v) > 0.05) near.push(v);
  }
  return near;
}

/** Eyelashes along the lids, which carry them when they close. */
export function growLashes(
  skin: THREE.BufferGeometry,
  lids: readonly { marks: readonly Point[]; upper: boolean }[],
  follow: readonly number[],
): THREE.BufferGeometry {
  const random = randomizer(3);
  const position = skin.getAttribute("position");
  const near = around(skin, 0.3, 0.46);
  const hairs: Growth[] = [];
  for (const { marks, upper } of lids) {
    const points = marks.map((m) => new THREE.Vector3(...m)).sort((a, b) => Math.abs(a.x) - Math.abs(b.x));
    const curve = new THREE.CatmullRomCurve3(points);
    const side = Math.sign(points[0]?.x ?? 1);
    const count = upper ? 90 : 45;
    for (let i = 0; i < count; i++) {
      const t = 0.06 + 0.92 * ((i + random()) / count);
      const root = curve.getPoint(t);
      const vertex = settle(root, near, position);
      const fan = (t - 0.4) * 1.3 + (random() - 0.5) * 0.25;
      const comb = new THREE.Vector3(side * fan, upper ? 0.55 : -0.6, 0.75).normalize();
      hairs.push({
        root,
        // Curls away from the eye.
        normal: new THREE.Vector3(0, upper ? -1 : 1, 0.2).normalize(),
        comb,
        length: (upper ? 0.03 : 0.014) * (0.55 + 0.75 * Math.sin(Math.PI * (0.15 + 0.75 * t))) * (0.75 + 0.4 * random()),
        lift: upper ? 0.5 : 0.3,
        width: upper ? 0.0012 : 0.0007,
        shade: 0,
        vertex,
      });
    }
  }
  return ribbons(hairs, skin, follow);
}

/** Eyebrows along the model's own landmarks. They follow the named shapes. */
export function growBrows(
  skin: THREE.BufferGeometry,
  brows: readonly (readonly Point[])[],
  follow: readonly number[],
): THREE.BufferGeometry {
  const random = randomizer(5);
  const position = skin.getAttribute("position");
  const normal = skin.getAttribute("normal");
  const hairs: Growth[] = [];
  const near = around(skin, 0.4, 0.72);
  for (const marks of brows) {
    // From the middle of the face outwards.
    const points = [...marks].sort((a, b) => Math.abs(a[0]) - Math.abs(b[0])).map((m) => new THREE.Vector3(...m));
    const curve = new THREE.CatmullRomCurve3(points);
    const side = Math.sign(points[0]?.x ?? 1);
    for (let i = 0; i < 620; i++) {
      const t = random() ** 0.9;
      const thick = 0.03 * THREE.MathUtils.smoothstep(t, -0.12, 0.2) * (1 - 0.82 * THREE.MathUtils.smoothstep(t, 0.45, 1));
      const across = (random() + random() - 1) * thick;
      const root = curve.getPoint(t);
      root.y += across - 0.014;
      const vertex = settle(root, near, position);
      const out = new THREE.Vector3().fromBufferAttribute(normal, vertex);
      // Onto the skin's plane at the nearest vertex.
      const base = new THREE.Vector3().fromBufferAttribute(position, vertex);
      root.z = base.z - ((root.x - base.x) * out.x + (root.y - base.y) * out.y) / Math.max(0.3, out.z);
      const up = 0.95 * (1 - THREE.MathUtils.smoothstep(t, 0, 0.45)) - 0.25 * t - across * 14;
      const comb = new THREE.Vector3(side, up + (random() - 0.5) * 0.35, 0);
      comb.addScaledVector(out, -comb.dot(out)).normalize();
      hairs.push({ root, normal: out, comb, length: 0.036 + 0.026 * random(), lift: 0.2, width: 0.0015, shade: random(), vertex });
    }
  }
  return ribbons(hairs, skin, follow);
}
