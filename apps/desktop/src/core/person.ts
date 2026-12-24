import * as THREE from "three";
import { growBrows, growHair, growLashes, hairAt } from "./hair";
import { readHead, type PartName } from "./head";
import { clothMaterial, eyeMaterial, hairMaterial, mouthMaterial, skinMaterial } from "./skin";

const BROW_SHAPES = ["browInnerUp", "browOuterUp", "browDown"] as const;
const LID_SHAPES = ["blink", "lookUp", "lookDown", "squint", "wide"] as const;

/** A close-fitting high-necked top: the skin below the neckline, lifted off the body. */
function sew(skin: THREE.BufferGeometry): THREE.BufferGeometry {
  const from = skin.getAttribute("position");
  const out = skin.getAttribute("normal");
  const position = new Float32Array(from.count * 3);
  // The same line as `below` in the shader, which cuts it cleanly.
  const below = new Float32Array(from.count);
  for (let v = 0; v < from.count; v++) {
    const [x, y, z] = [from.getX(v), from.getY(v), from.getZ(v)];
    // Lower at the throat than at the nape.
    below[v] = -0.5 - 0.1 * THREE.MathUtils.smoothstep(z, -0.6, 0.1) - y;
    const lift = 0.03;
    position.set([x + out.getX(v) * lift, y + out.getY(v) * lift, z + out.getZ(v) * lift], v * 3);
  }
  const index = skin.getIndex();
  const kept: number[] = [];
  for (let t = 0; index && t < index.count; t += 3) {
    const corners = [index.getX(t), index.getX(t + 1), index.getX(t + 2)];
    if (corners.some((v) => (below[v] ?? 0) > 0)) kept.push(...corners);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(position, 3));
  g.setIndex(kept);
  g.computeVertexNormals();
  return g;
}

export type Person = ReturnType<typeof makePerson>;

/** The whole head, ready to be posed: skin, eyes, teeth, lashes, brows and hair. */
export function makePerson(file: ArrayBuffer, compact: boolean) {
  const head = readHead(file);
  const { skin, eyeL, eyeR } = head.parts;
  const p = skin.getAttribute("position");
  const hairy = new Float32Array(p.count);
  for (let v = 0; v < p.count; v++) hairy[v] = hairAt(p.getX(v), p.getY(v), p.getZ(v));
  skin.setAttribute("hair", new THREE.BufferAttribute(hairy, 1));

  const light = {
    uKey: { value: new THREE.Vector3() },
    uRimA: { value: new THREE.Vector3() },
    uRimB: { value: new THREE.Vector3() },
    uRimAColor: { value: new THREE.Color() },
    uRimBColor: { value: new THREE.Color() },
    uLight: { value: 1 },
  };
  const glow = { value: new THREE.Color() };
  const eyes = [eyeL, eyeR].map((g) => {
    g.computeBoundingBox();
    const centre = (g.boundingBox ?? new THREE.Box3()).getCenter(new THREE.Vector3());
    g.translate(-centre.x, -centre.y, -centre.z);
    const mesh = new THREE.Mesh(g, eyeMaterial(glow));
    mesh.position.copy(centre);
    mesh.receiveShadow = true;
    return mesh;
  });
  const materials: Partial<Record<PartName, THREE.Material>> = {
    skin: skinMaterial(),
    mouth: mouthMaterial(0x4a1512, 0.45),
    gums: mouthMaterial(0x8a3a34, 0.4),
    teeth: mouthMaterial(0xcfc6b4, 0.28),
  };
  const group = new THREE.Group();
  group.add(...eyes);
  const shaped: { influence: number[]; names: string[] }[] = [];
  for (const [name, material] of Object.entries(materials) as [PartName, THREE.Material][]) {
    const mesh = new THREE.Mesh(head.parts[name], material);
    mesh.castShadow = name === "skin";
    mesh.receiveShadow = name === "skin";
    group.add(mesh);
    shaped.push({ influence: mesh.morphTargetInfluences ?? [], names: head.shapes[name] });
  }
  const top = new THREE.Mesh(sew(skin), clothMaterial());
  top.castShadow = top.receiveShadow = true;
  group.add(top);

  const { browL, browR, upperLidL, upperLidR, lowerLidL, lowerLidR } = head.marks;
  const lids = [upperLidL, upperLidR].map((marks) => ({ marks, upper: true })).concat([lowerLidL, lowerLidR].map((marks) => ({ marks, upper: false })));
  const moving: { uniform: { value: number }; name: string }[] = [];
  const hairs = (shapes: readonly string[], grow: (follow: number[]) => THREE.BufferGeometry) => {
    const moves = shapes.map((name) => ({ uniform: { value: 0 }, name }));
    moving.push(...moves);
    const uniforms = { ...light, ...Object.fromEntries(moves.map((m, i) => [`uMove${i}`, m.uniform])) };
    const mesh = new THREE.Mesh(grow(shapes.map((s) => head.shapes.skin.indexOf(s))), hairMaterial(shapes.length, uniforms));
    mesh.frustumCulled = false;
    group.add(mesh);
  };
  hairs([], () => growHair(skin, compact ? 16_000 : 70_000));
  hairs(BROW_SHAPES, (follow) => growBrows(skin, [browL, browR], follow));
  hairs(LID_SHAPES, (follow) => growLashes(skin, lids, follow));

  return {
    group,
    eyes,
    light,
    glow,
    vertices: p.count,
    setShapes(weights: Record<string, number>): void {
      for (const { influence, names } of shaped) names.forEach((n, i) => (influence[i] = weights[n] ?? 0));
      for (const m of moving) m.uniform.value = weights[m.name] ?? 0;
    },
    dispose(): void {
      group.traverse((o) => {
        if (!(o instanceof THREE.Mesh)) return;
        o.geometry.dispose();
        (o.material as THREE.Material).dispose();
      });
    },
  };
}
