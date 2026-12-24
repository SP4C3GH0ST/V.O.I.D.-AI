import * as THREE from "three";

export type PartName = "skin" | "mouth" | "gums" | "teeth" | "eyeL" | "eyeR";

interface Header {
  count: number;
  arrays: Record<string, [offset: number, length: number]>;
  parts: Record<PartName, number>;
  shapes: Record<string, { step: number; count: number }>;
  marks: Head["marks"];
}

export type Point = [x: number, y: number, z: number];

export interface Head {
  parts: Record<PartName, THREE.BufferGeometry>;
  /** Shape names in the order of each part's morph targets. */
  shapes: Record<PartName, string[]>;
  /** Points along each eyebrow and eyelid. */
  marks: Record<`${"brow" | "upperLid" | "lowerLid"}${"L" | "R"}`, Point[]>;
}

/** Shapes turn the eyeballs along straight lines; the scene rotates them properly instead. */
const RIGID: ReadonlySet<PartName> = new Set(["eyeL", "eyeR"]);

/** Reads the file written by scripts/build_head.py. */
export function readHead(file: ArrayBuffer): Head {
  const size = new DataView(file).getUint32(0, true);
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(file, 4, size))) as Header;
  const at = (name: string) => {
    const [offset, length] = header.arrays[name] ?? [0, 0];
    return { offset: 4 + size + offset, length };
  };
  const p = at("position");
  const all = new Float32Array(file, p.offset, p.length);
  const l = at("lips");
  const lips = new Float32Array(file, l.offset, l.length);
  const parts = {} as Head["parts"];
  const shapes = {} as Head["shapes"];

  for (const part of Object.keys(header.parts) as PartName[]) {
    const i = at(part);
    const source = new Uint16Array(file, i.offset, i.length);
    const local = new Map<number, number>();
    const index = new Uint16Array(source.length);
    source.forEach((v, k) => {
      let n = local.get(v);
      if (n === undefined) local.set(v, (n = local.size));
      index[k] = n;
    });
    const position = new Float32Array(local.size * 3);
    for (const [from, to] of local) position.set(all.subarray(from * 3, from * 3 + 3), to * 3);
    const weld = weldMap(position);
    const normal = normals(position, index, weld);

    const g = new THREE.BufferGeometry();
    g.setIndex(new THREE.BufferAttribute(index, 1));
    g.setAttribute("position", new THREE.BufferAttribute(position, 3));
    g.setAttribute("normal", new THREE.BufferAttribute(normal, 3));
    if (part === "skin") {
      const mask = new Float32Array(local.size);
      for (const [from, to] of local) mask[to] = lips[from] ?? 0;
      g.setAttribute("lips", new THREE.BufferAttribute(mask, 1));
    }
    shapes[part] = [];
    const moves: THREE.BufferAttribute[] = [];
    const turns: THREE.BufferAttribute[] = [];
    for (const [name, { step }] of Object.entries(header.shapes)) {
      if (RIGID.has(part)) break;
      const which = at(`${name}.index`);
      const how = at(`${name}.delta`);
      const moved = new Uint16Array(file, which.offset, which.length);
      const delta = new Int16Array(file, how.offset, how.length);
      const move = new Float32Array(position.length);
      let touched = false;
      moved.forEach((v, k) => {
        const n = local.get(v);
        if (n === undefined) return;
        touched = true;
        for (let c = 0; c < 3; c++) move[n * 3 + c] = (delta[k * 3 + c] ?? 0) * step;
      });
      if (!touched) continue;
      const turn = normals(position.map((v, k) => v + (move[k] ?? 0)), index, weld);
      for (let k = 0; k < turn.length; k++) turn[k] = (turn[k] ?? 0) - (normal[k] ?? 0);
      moves.push(new THREE.BufferAttribute(move, 3));
      turns.push(new THREE.BufferAttribute(turn, 3));
      shapes[part].push(name);
    }
    if (moves.length > 0) {
      g.morphAttributes.position = moves;
      g.morphAttributes.normal = turns;
      g.morphTargetsRelative = true;
    }
    parts[part] = g;
  }
  return { parts, shapes, marks: header.marks };
}

/** Vertices in the same place, so that separate pieces of skin shade as one surface. */
function weldMap(position: Float32Array): Uint32Array {
  const seen = new Map<string, number>();
  const map = new Uint32Array(position.length / 3);
  for (let v = 0; v < map.length; v++) {
    const key = [0, 1, 2].map((c) => Math.round((position[v * 3 + c] ?? 0) * 20000)).join();
    const first = seen.get(key);
    if (first === undefined) seen.set(key, v);
    map[v] = first ?? v;
  }
  return map;
}

function normals(p: Float32Array, index: Uint16Array, weld: Uint32Array): Float32Array {
  const n = new Float32Array(p.length);
  const at = (i: number) => p[i] ?? 0;
  for (let t = 0; t < index.length; t += 3) {
    const [a, b, c] = [(index[t] ?? 0) * 3, (index[t + 1] ?? 0) * 3, (index[t + 2] ?? 0) * 3];
    const [ux, uy, uz] = [at(b) - at(a), at(b + 1) - at(a + 1), at(b + 2) - at(a + 2)];
    const [vx, vy, vz] = [at(c) - at(a), at(c + 1) - at(a + 1), at(c + 2) - at(a + 2)];
    const face = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx];
    for (const v of [a, b, c]) {
      const w = (weld[v / 3] ?? 0) * 3;
      for (let k = 0; k < 3; k++) n[w + k] = (n[w + k] ?? 0) + (face[k] ?? 0);
    }
  }
  for (let v = 0; v < weld.length; v++) {
    const w = (weld[v] ?? 0) * 3;
    const length = Math.hypot(n[w] ?? 0, n[w + 1] ?? 0, n[w + 2] ?? 0) || 1;
    if (w === v * 3) for (let k = 0; k < 3; k++) n[w + k] = (n[w + k] ?? 0) / length;
    else for (let k = 0; k < 3; k++) n[v * 3 + k] = n[w + k] ?? 0;
  }
  return n;
}
