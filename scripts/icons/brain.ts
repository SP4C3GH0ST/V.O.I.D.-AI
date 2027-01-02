/**
 * Draws V.O.I.D.'s brain for the icons and the start screen, as a still picture or one step of a turn.
 *
 * The outline is that of the brain in the window (apps/desktop/src/core/brain.ts), which is only read here and never
 * changed. The folds are drawn bolder than there, because an icon has very few pixels to show them with.
 */
import * as THREE from "three";
import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import { LineSegments2 } from "three/examples/jsm/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { getBrain } from "../../apps/desktop/src/core/brain";

export interface Look {
  /** Side of the picture in pixels. */
  size: number;
  /** How finely the surface is cut up. */
  detail: number;
  /** How many folds: a higher number gives more and narrower ones. */
  folds: number;
  /** Which pattern of folds. */
  seed: number;
  /** How wide and how deep the grooves are. */
  wide: number;
  deep: number;
  /** How wide the long groove at the temple is. */
  temple: number;
  /** Length of the stem. */
  stem: number;
  /** Brightness, and how black the grooves are: small icons need more of both. */
  tone: number;
  ink: number;
  cut: number;
  gloss: number;
  rim: number;
  /** For small icons the little brain at the back gets fewer stripes. */
  small?: boolean;
  /** The net on top: triangles per part, and the thickness of a line. 0: no net. */
  net: number;
  line: number;
  node: number;
  /** The direction it is looked at from. */
  yaw: number;
  pitch: number;
  /** Given for a step of a turn: then the picture does not move or grow with the angle. */
  spin?: number;
  back?: string;
}

const PARTS = ["right", "left", "cerebellum", "stem"].length;
// Where each part starts in the mesh of the window, and how many points it has there.
const COUNTS = [28, 28, 14, 8].map((d) => 10 * (d + 1) ** 2 + 2);
const CENTRES = [[0.34, 0.02, 0], [-0.34, 0.02, 0], [0, -0.52, -0.66], [0, -0.7, -0.31]].map(
  ([x, y, z]) => new THREE.Vector3(x, y, z),
);
const [CEREBELLUM, STEM] = [2, 3];
// The sphere is stretched to the shape of each part, so that the triangles come out about equally large.
const EVEN = [[0.72, 0.95, 1.25], [0.72, 0.95, 1.25], [1.1, 0.85, 1], [0.9, 1.2, 0.9]].map(
  ([x, y, z]) => new THREE.Vector3(x, y, z),
);
const LEAST = [1, 1, 0.55, 0.3];

function ball(detail: number): THREE.BufferGeometry {
  const g = new THREE.IcosahedronGeometry(1, detail - 1);
  g.deleteAttribute("uv");
  g.deleteAttribute("normal");
  return mergeVertices(g, 1e-5);
}

function points(g: THREE.BufferGeometry): THREE.Vector3[] {
  const p = g.getAttribute("position");
  return Array.from({ length: p.count }, (_, i) => new THREE.Vector3().fromBufferAttribute(p, i));
}

/** How far a soft brush around `d` finds the surface. */
function brush(d: THREE.Vector3, dirs: THREE.Vector3[], far: number[], reach: number): number {
  let sum = 0;
  let weight = 0;
  for (let i = 0; i < dirs.length; i++) {
    const near = dirs[i]!.dot(d) - reach;
    if (near <= 0) continue;
    sum += far[i]! * near * near;
    weight += near * near;
  }
  return weight ? sum / weight : 1;
}

const DIRS = points(ball(14));
/** The outline of the brain in the window without its fine folds: a distance for every direction. */
const OUTLINE = (() => {
  const body = getBrain(true).body.getAttribute("position");
  let at = 0;
  return COUNTS.map((count, n) => {
    const real = Array.from({ length: count }, (_, i) =>
      new THREE.Vector3().fromBufferAttribute(body, at + i).sub(CENTRES[n]!),
    );
    at += count;
    const far = real.map((v) => v.length());
    real.forEach((v) => v.normalize());
    return DIRS.map((d) => {
      const crest = Math.max(...far.filter((_, i) => real[i]!.dot(d) > 0.965), 0);
      return 0.5 * brush(d, real, far, 0.965) + 0.5 * crest;
    });
  });
})();

const step = (from: number, to: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - from) / (to - from)));
  return t * t * (3 - 2 * t);
};

/** Waves of one length from all sides. Where they cancel out, long winding lines appear: the grooves. */
function waves(seed: number): { way: THREE.Vector3; shift: number }[] {
  const count = 14;
  let s = seed;
  const random = () => (s = (s * 16807) % 2147483647) / 2147483647;
  return Array.from({ length: count }, (_, i) => {
    const y = 1 - (2 * (i + 0.5)) / count;
    const turn = i * 2.39996 + random();
    const r = Math.sqrt(1 - y * y);
    return { way: new THREE.Vector3(r * Math.cos(turn), y, r * Math.sin(turn)), shift: random() * 2 * Math.PI };
  });
}

/** 1 on top of a fold, 0 at the bottom of a groove. */
function height(l: Look, part: number, p: THREE.Vector3, d: THREE.Vector3, all: ReturnType<typeof waves>): number {
  if (part === STEM) return 1;
  if (part === CEREBELLUM) {
    return step(0, 0.55, Math.abs(Math.sin(p.y * (l.small ? 12 : 22) + Math.abs(p.x) * 2.2)));
  }
  const q = new THREE.Vector3(
    p.x + 0.1 * Math.sin(5.1 * p.y + 1.3),
    p.y + 0.1 * Math.sin(4.3 * p.z + 0.4),
    p.z + 0.1 * Math.sin(4.7 * p.y + 2.1),
  );
  const sum = all.reduce((s, w) => s + Math.cos(w.way.dot(q) * l.folds + w.shift), 0) / Math.sqrt(all.length / 2);
  const flat = Math.min(1, Math.abs(sum) / l.wide);
  const round = Math.sqrt(1 - (1 - flat) ** 2);
  // The long groove above the temple. With it the shape reads as a brain at once.
  const line = -0.16 - 0.36 * p.z + 0.05 * Math.sin(p.z * 7);
  const there = step(0.25, 0.6, Math.abs(d.x)) * step(-0.5, -0.3, p.z) * (1 - step(0.62, 0.8, p.z));
  return Math.min(round, 1 - there * (1 - step(0, l.temple, Math.abs(p.y - line))));
}

/** The point of the surface in the direction of `on`, a point of the sphere, and how high it lies. */
function place(l: Look, part: number, on: THREE.Vector3, all: ReturnType<typeof waves>, lift = 0) {
  const d = on.clone().multiply(EVEN[part]!).normalize();
  const full = brush(d, DIRS, OUTLINE[part]!, 0.965);
  const r = part === STEM ? Math.min(full, l.stem) : full;
  const p = d.clone().multiplyScalar(r).add(CENTRES[part]!);
  if (part === 1) p.x = -p.x; // both halves have the same folds
  const high = height(l, part, p, d, all);
  const dent = l.deep * (1 - high) * (part === CEREBELLUM ? 0.5 : 1);
  return { at: d.multiplyScalar(r * (1 - dent) + lift).add(CENTRES[part]!), high };
}

function surface(l: Look): THREE.BufferGeometry[] {
  const all = waves(l.seed);
  return Array.from({ length: PARTS }, (_, part) => {
    const g = ball(Math.max(2, Math.round(l.detail * LEAST[part]!)));
    const placed = points(g).map((v) => place(l, part, v, all));
    g.setFromPoints(placed.map((x) => x.at));
    g.setAttribute("high", new THREE.Float32BufferAttribute(placed.map((x) => x.high), 1));
    g.computeVertexNormals();
    return g;
  });
}

/** Few large triangles. Their sides are cut into short pieces that follow every fold. */
function net(l: Look): { lines: number[]; nodes: THREE.Vector3[] }[] {
  const all = waves(l.seed);
  const pieces = 14;
  return Array.from({ length: PARTS }, (_, part) => {
    const g = ball(Math.max(2, Math.round(l.net * LEAST[part]!)));
    const from = points(g);
    const nodes = from.map((v) => place(l, part, v, all, 0.006).at);
    const index = g.getIndex()!;
    const seen = new Set<string>();
    const lines: number[] = [];
    for (let i = 0; i < index.count; i += 3) {
      for (const [a, b] of [[0, 1], [1, 2], [2, 0]] as const) {
        const [u, v] = [index.getX(i + a), index.getX(i + b)].sort((x, y) => x - y) as [number, number];
        if (seen.has(`${u}-${v}`)) continue;
        seen.add(`${u}-${v}`);
        let last = nodes[u]!;
        for (let s = 1; s <= pieces; s++) {
          const on = from[u]!.clone().lerp(from[v]!, s / pieces).normalize();
          const next = s === pieces ? nodes[v]! : place(l, part, on, all, 0.006).at;
          lines.push(...last.toArray(), ...next.toArray());
          last = next;
        }
      }
    }
    return { lines, nodes };
  });
}

const VERTEX = `
attribute float high; varying vec3 vNormal; varying float vHigh;
void main() {
  vNormal = normalize(mat3(modelMatrix) * normal); vHigh = high;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
}`;
// Light from the upper left, black in the grooves, and V.O.I.D.'s yellow on the folds.
const FRAGMENT = `
varying vec3 vNormal; varying float vHigh; uniform float uTone, uInk, uCut, uGloss, uRim;
void main() {
  vec3 n = normalize(vNormal), key = normalize(vec3(-.5, .8, .65));
  float shine = pow(max(dot(n, normalize(key + vec3(0., 0., 1.))), 0.), 28.), edge = pow(1. - max(n.z, 0.), 2.5);
  float open = mix(uInk, 1., smoothstep(0., uCut, vHigh));
  float s = (.20 + .66 * max(dot(n, key), 0.) + .16 * (n.y * .5 + .5)) * uTone * open;
  vec3 a = vec3(.07, .03, 0.), b = vec3(.60, .33, 0.), c = vec3(1., .79, 0.), d = vec3(1., .95, .28);
  vec3 gold = s < .3 ? mix(a, b, s / .3) : s < .68 ? mix(b, c, (s - .3) / .38) : mix(c, d, clamp((s - .68) / .3, 0., 1.));
  gl_FragColor = vec4(gold + vec3(1., .95, .7) * shine * uGloss * open + vec3(1., .55, .05) * edge * .35 * uRim * open, 1.);
}`;

let renderer: THREE.WebGLRenderer | undefined;
let made: { key: string; group: THREE.Group; box: THREE.Vector3[] } | undefined;

function build(l: Look): { group: THREE.Group; box: THREE.Vector3[] } {
  const key = JSON.stringify({ ...l, yaw: 0, pitch: 0, spin: 0 });
  if (made?.key === key) return made;
  const group = new THREE.Group();
  const box: THREE.Vector3[] = [];
  const skin = new THREE.ShaderMaterial({
    polygonOffset: true,
    polygonOffsetFactor: 1.5,
    polygonOffsetUnits: 2,
    uniforms: {
      uTone: { value: l.tone },
      uInk: { value: l.ink },
      uCut: { value: l.cut },
      uGloss: { value: l.gloss },
      uRim: { value: l.rim },
    },
    vertexShader: VERTEX,
    fragmentShader: FRAGMENT,
  });
  for (const g of surface(l)) {
    group.add(new THREE.Mesh(g, skin));
    box.push(...points(g));
  }
  for (const { lines, nodes } of l.line ? net(l) : []) {
    const material = new LineMaterial({ color: 0xffe200, linewidth: l.line });
    material.resolution.set(l.size, l.size);
    group.add(new LineSegments2(new LineSegmentsGeometry().setPositions(lines), material));
    const dots = new THREE.InstancedMesh(
      new THREE.SphereGeometry(l.node, 12, 10),
      new THREE.MeshBasicMaterial({ color: 0xfff9c0 }),
      nodes.length,
    );
    nodes.forEach((v, i) => dots.setMatrixAt(i, new THREE.Matrix4().makeTranslation(v)));
    group.add(dots);
  }
  made = { key, group, box };
  return made;
}

function draw(l: Look): string {
  renderer ??= new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(l.size, l.size);
  renderer.setClearColor(l.back ?? "#000000", l.back ? 1 : 0);
  const { group, box } = build(l);
  const scene = new THREE.Scene();
  scene.add(group);
  group.rotation.set(l.pitch, l.yaw + (l.spin ?? 0), 0, "XYZ");
  group.updateMatrixWorld(true);
  const all = new THREE.Box3();
  if (l.spin === undefined) {
    const v = new THREE.Vector3();
    for (const p of box) all.expandByPoint(v.copy(p).applyMatrix4(group.matrixWorld));
  } else {
    all.set(new THREE.Vector3(-1.13, -1.2, 0), new THREE.Vector3(1.13, 1.06, 0));
  }
  const mid = all.getCenter(new THREE.Vector3());
  const half = (Math.max(all.max.x - all.min.x, all.max.y - all.min.y) / 2) * 1.02;
  const camera = new THREE.OrthographicCamera(mid.x - half, mid.x + half, mid.y + half, mid.y - half, 0.1, 20);
  camera.position.z = 6;
  renderer.render(scene, camera);
  return renderer.domElement.toDataURL("image/png");
}

(window as unknown as { draw: typeof draw }).draw = draw;
