import * as THREE from "three";

/**
 * Invisible depth shell — blocks back-faces of the wire so the head reads solid
 * without any filled / organic skin (Three.js EdgesGeometry / wireface pattern).
 */
export function meshOcclude(): THREE.MeshBasicMaterial {
  return new THREE.MeshBasicMaterial({
    colorWrite: false,
    depthWrite: true,
    side: THREE.FrontSide,
  });
}

/** Shared lighting uniforms — wire line shades follow key + rim to sculpt features. */
export type MeshLight = {
  uKey: { value: THREE.Vector3 };
  uRimA: { value: THREE.Vector3 };
  uRimB: { value: THREE.Vector3 };
  uRimAColor: { value: THREE.Color };
  uRimBColor: { value: THREE.Color };
  uLight: { value: number };
};

const WIRE_VERT = /* glsl */ `
#include <common>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
attribute float lips;
varying vec3 vN;
varying vec3 vV;
varying vec3 vRest;
varying float vLips;
void main() {
  vRest = position;
  vLips = lips;
  #include <beginnormal_vertex>
  #include <morphnormal_vertex>
  #include <skinbase_vertex>
  #include <skinnormal_vertex>
  #include <defaultnormal_vertex>
  #include <begin_vertex>
  #include <morphtarget_vertex>
  #include <skinning_vertex>
  #include <project_vertex>
  vN = normalize(normalMatrix * objectNormal);
  vV = normalize(-mvPosition.xyz);
}
`;

const WIRE_FRAG = /* glsl */ `
uniform vec3 uKey;
uniform vec3 uRimA;
uniform vec3 uRimB;
uniform vec3 uRimAColor;
uniform vec3 uRimBColor;
uniform float uLight;
uniform vec3 uAccent;
uniform vec3 uDeep;
uniform vec3 uBright;
uniform vec3 uLip;
uniform float uOpacity;
varying vec3 vN;
varying vec3 vV;
varying vec3 vRest;
varying float vLips;

float spot(vec3 p, vec3 c, vec3 r) {
  vec3 d = (p - c) / r;
  return exp(-dot(d, d));
}

void main() {
  vec3 n = normalize(vN);
  vec3 view = normalize(vV);
  vec3 key = normalize(uKey);
  float ndl = max(0.0, dot(n, key));
  float rim = pow(1.0 - max(0.0, dot(n, view)), 2.4);
  float fillA = max(0.0, dot(n, normalize(uRimA)));
  float fillB = max(0.0, dot(n, normalize(uRimB)));

  // Soft sculpt only — eyelids live on the eyeballs, not as face-wire black paint.
  vec3 a = vec3(abs(vRest.x), vRest.yz);
  float brow = spot(a, vec3(0.14, 0.42, 0.3), vec3(0.16, 0.05, 0.12));
  float cheek = spot(a, vec3(0.26, 0.14, 0.3), vec3(0.14, 0.12, 0.18));
  float ear = spot(a, vec3(0.62, 0.02, -0.05), vec3(0.1, 0.14, 0.12));
  float jaw = smoothstep(0.05, -0.35, vRest.y) * smoothstep(0.55, 0.2, a.x);
  float lipMask = clamp(vLips, 0.0, 1.0);

  float shade = 0.28 + 0.55 * ndl + 0.18 * fillA + 0.12 * fillB;
  shade += 0.32 * cheek + 0.24 * brow + 0.28 * ear;
  shade -= 0.14 * jaw;
  shade += 0.4 * rim;
  shade = clamp(shade, 0.12, 1.3);

  vec3 col = mix(uDeep, uAccent, clamp(shade, 0.0, 1.0));
  col = mix(col, uBright, clamp(rim * 0.5 + cheek * 0.18 + brow * 0.12 + ear * 0.18, 0.0, 0.8));
  col += uRimAColor * fillA * 0.08 + uRimBColor * fillB * 0.1;

  vec3 lipCol = mix(uLip, uBright * 0.55, 0.25 + 0.35 * rim);
  col = mix(col, lipCol, lipMask * 0.9);

  col *= max(0.35, uLight);
  float alpha = uOpacity * (0.55 + 0.45 * clamp(shade, 0.0, 1.0));
  gl_FragColor = vec4(col, alpha);
}
`;

/** Gold wire lattice — line colour shifts shade to sculpt head features. */
export function meshWire(light: MeshLight, accent = 0xffe014): THREE.ShaderMaterial {
  const m = new THREE.ShaderMaterial({
    uniforms: {
      uKey: light.uKey,
      uRimA: light.uRimA,
      uRimB: light.uRimB,
      uRimAColor: light.uRimAColor,
      uRimBColor: light.uRimBColor,
      uLight: light.uLight,
      uAccent: { value: new THREE.Color(accent) },
      uDeep: { value: new THREE.Color(0x2a2208) },
      uBright: { value: new THREE.Color(0xfff28a) },
      uLip: { value: new THREE.Color(0x6a2818) },
      uOpacity: { value: 0.92 },
    },
    vertexShader: WIRE_VERT,
    fragmentShader: WIRE_FRAG,
    wireframe: true,
    transparent: true,
    depthWrite: false,
  });
  Object.assign(m, { morphTargets: true, morphNormals: true });
  return m;
}

/** Softer torso lattice — same shade language, lower opacity. */
export function meshCloth(light: MeshLight, color = 0xa89014): THREE.ShaderMaterial {
  const m = meshWire(light, color);
  (m.uniforms.uOpacity as THREE.IUniform<number>).value = 0.42;
  (m.uniforms.uDeep as THREE.IUniform<THREE.Color>).value = new THREE.Color(0x1a1606);
  return m;
}

/** Wire eyeball lattice. */
export function meshEye(accent = 0xb89818): THREE.MeshBasicMaterial {
  return new THREE.MeshBasicMaterial({
    color: accent,
    wireframe: true,
    transparent: true,
    opacity: 0.9,
    depthWrite: false,
  });
}

/** Solid black eyelid sitting on the eyeball. */
export function meshLid(): THREE.MeshBasicMaterial {
  return new THREE.MeshBasicMaterial({
    color: 0x000000,
    side: THREE.DoubleSide,
    depthWrite: true,
  });
}

/** Black pupil / iris dot inside the eyeball. */
export function meshEyeCore(color = 0x000000): THREE.MeshBasicMaterial {
  return new THREE.MeshBasicMaterial({
    color,
    transparent: false,
    opacity: 1,
    depthWrite: true,
  });
}
