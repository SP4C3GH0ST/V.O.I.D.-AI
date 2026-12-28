import * as THREE from "three";
import { readHead } from "./head";
import { meshCloth, meshEye, meshEyeCore, meshLid, meshOcclude, meshWire, type MeshLight } from "./mesh";

/** Oral cavity — never drawn. Lipsync + eyelids morph the wire lattice. */
const HIDDEN = new Set(["mouth", "gums", "teeth"] as const);

/** Close-fitting wire torso. */
function sew(skin: THREE.BufferGeometry): THREE.BufferGeometry {
  const from = skin.getAttribute("position");
  const out = skin.getAttribute("normal");
  const position = new Float32Array(from.count * 3);
  const below = new Float32Array(from.count);
  for (let v = 0; v < from.count; v++) {
    const [x, y, z] = [from.getX(v), from.getY(v), from.getZ(v)];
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
  const sparse: number[] = [];
  for (let i = 0; i < kept.length; i += 9) sparse.push(kept[i]!, kept[i + 1]!, kept[i + 2]!);
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(position, 3));
  g.setIndex(sparse.length >= 3 ? sparse : kept);
  g.computeVertexNormals();
  return g;
}

type EyeRig = {
  group: THREE.Group;
  upper: THREE.Object3D;
  lower: THREE.Object3D;
};

/**
 * Wire eyeball + golden pupil + solid black eyelids ON the eyeball
 * (not face-wire shading). Lids rotate shut for blink.
 */
function wireEye(source: THREE.BufferGeometry, eyeMat: THREE.MeshBasicMaterial, coreMat: THREE.MeshBasicMaterial): EyeRig {
  source.computeBoundingSphere();
  const sphere = source.boundingSphere ?? new THREE.Sphere(new THREE.Vector3(), 0.04);
  const centre = sphere.center.clone();
  const r = Math.max(0.03, sphere.radius * 0.95);
  source.dispose();

  const lidMat = meshLid();
  // Upper / lower hemisphere shells slightly outside the wire globe.
  const upperGeo = new THREE.SphereGeometry(r * 1.02, 20, 10, 0, Math.PI * 2, 0, Math.PI * 0.52);
  const lowerGeo = new THREE.SphereGeometry(r * 1.02, 20, 10, 0, Math.PI * 2, Math.PI * 0.48, Math.PI * 0.52);
  const upper = new THREE.Mesh(upperGeo, lidMat);
  const lower = new THREE.Mesh(lowerGeo, lidMat);
  // Rest open: black lids sit on the globe rim; blink rotates them shut over the pupil.
  upper.rotation.x = -0.7;
  lower.rotation.x = 0.55;

  const ball = new THREE.Mesh(new THREE.IcosahedronGeometry(r, 1), eyeMat);
  // Solid black pupil disc — the “eye dot”, never gold.
  const pupil = new THREE.Mesh(new THREE.CircleGeometry(r * 0.38, 16), coreMat);
  pupil.position.z = r * 0.52;

  const group = new THREE.Group();
  group.position.copy(centre);
  group.add(ball, pupil, upper, lower);
  return { group, upper, lower };
}

/** Ensure lips attribute exists so the wire shader can paint the mouth. */
function ensureLips(skin: THREE.BufferGeometry): void {
  if (skin.getAttribute("lips")) return;
  const n = skin.getAttribute("position").count;
  skin.setAttribute("lips", new THREE.BufferAttribute(new Float32Array(n), 1));
}

export type Person = ReturnType<typeof makePerson>;

/**
 * Pure mesh persona:
 * invisible depth occluder + gold wire; black eyelids sit on the eyeballs.
 */
export function makePerson(file: ArrayBuffer, _compact: boolean) {
  const head = readHead(file);
  const { skin, eyeL, eyeR } = head.parts;
  const p = skin.getAttribute("position");

  const light: MeshLight = {
    uKey: { value: new THREE.Vector3() },
    uRimA: { value: new THREE.Vector3() },
    uRimB: { value: new THREE.Vector3() },
    uRimAColor: { value: new THREE.Color() },
    uRimBColor: { value: new THREE.Color() },
    uLight: { value: 1 },
  };
  const glow = { value: new THREE.Color(0xffe014) };
  const eyeMat = meshEye();
  const coreMat = meshEyeCore();
  const eyeRigs = [eyeL, eyeR].map((g) => wireEye(g, eyeMat, coreMat));

  const group = new THREE.Group();
  group.add(...eyeRigs.map((e) => e.group));

  ensureLips(skin);
  const wireMat = meshWire(light);
  const clothMat = meshCloth(light);

  const occlude = new THREE.Mesh(skin, meshOcclude());
  const wire = new THREE.Mesh(skin, wireMat);
  wire.scale.setScalar(1.001);
  group.add(occlude, wire);

  const shaped: { influence: number[]; names: string[] }[] = [
    { influence: occlude.morphTargetInfluences ?? [], names: head.shapes.skin },
    { influence: wire.morphTargetInfluences ?? [], names: head.shapes.skin },
  ];

  for (const name of HIDDEN) {
    head.parts[name].dispose();
  }

  const torsoGeo = sew(skin);
  ensureLips(torsoGeo);
  const torsoOcc = new THREE.Mesh(torsoGeo, meshOcclude());
  const torsoWire = new THREE.Mesh(torsoGeo, clothMat);
  torsoWire.scale.setScalar(1.001);
  group.add(torsoOcc, torsoWire);

  return {
    group,
    eyes: eyeRigs.map((e) => e.group),
    light,
    glow,
    eyeMat,
    wireMat,
    clothMat,
    vertices: p.count,
    setShapes(weights: Record<string, number>): void {
      for (const { influence, names } of shaped) names.forEach((n, i) => (influence[i] = weights[n] ?? 0));
    },
    /** 0 open → 1 fully closed. Black lids on the eyeballs only. */
    setLids(closed: number): void {
      const c = THREE.MathUtils.clamp(closed, 0, 1);
      for (const eye of eyeRigs) {
        eye.upper.rotation.x = -0.7 + c * 1.15;
        eye.lower.rotation.x = 0.55 - c * 0.95;
      }
    },
    dispose(): void {
      const geos = new Set<THREE.BufferGeometry>();
      const mats = new Set<THREE.Material>();
      group.traverse((o) => {
        if (!(o instanceof THREE.Mesh)) return;
        if (!geos.has(o.geometry)) {
          geos.add(o.geometry);
          o.geometry.dispose();
        }
        for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
          if (mats.has(m)) continue;
          mats.add(m);
          m.dispose();
        }
      });
    },
  };
}
