import * as THREE from "three";

/**
 * Readable VOID persona shell: you see a person first.
 * Mesh/colour defines lips, lids, sockets and plate edges — not a yellow wire cage.
 */
export function personaMaterial(): THREE.MeshPhysicalMaterial {
  const m = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(0x1a1c22),
    metalness: 0.35,
    roughness: 0.48,
    clearcoat: 0.25,
    clearcoatRoughness: 0.4,
    emissive: new THREE.Color(0x0a0904),
    emissiveIntensity: 0.15,
  });
  // Older three.js flags that its types no longer declare. Set exactly as before.
  Object.assign(m, { morphTargets: true, morphNormals: true });

  m.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace(
        "#include <common>",
        `#include <common>
        attribute float lips;
        varying vec3 vRest;
        varying float vLips;
        varying vec3 vNrm;`,
      )
      .replace(
        "#include <begin_vertex>",
        `#include <begin_vertex>
        vRest = position;
        vLips = lips;
        vNrm = normalize(normal);`,
      );

    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        varying vec3 vRest;
        varying float vLips;
        varying vec3 vNrm;
        float hash3(vec3 p) {
          p = fract(p * 0.3183099 + 0.1);
          p *= 17.0;
          return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
        }
        float noise3(vec3 x) {
          vec3 i = floor(x); vec3 f = fract(x); f = f * f * (3.0 - 2.0 * f);
          return mix(
            mix(mix(hash3(i), hash3(i + vec3(1,0,0)), f.x), mix(hash3(i + vec3(0,1,0)), hash3(i + vec3(1,1,0)), f.x), f.y),
            mix(mix(hash3(i + vec3(0,0,1)), hash3(i + vec3(1,0,1)), f.x), mix(hash3(i + vec3(0,1,1)), hash3(i + vec3(1,1,1)), f.x), f.y),
            f.z
          );
        }
        // Soft plate seams — definition without covering the face in wire.
        float seam(vec3 p) {
          float a = abs(sin(p.y * 14.0 + p.z * 2.2));
          float b = abs(sin(p.x * 16.0 + p.y * 3.0));
          return smoothstep(0.06, 0.0, min(a, b));
        }
        // Eye socket bowl (left/right).
        float socket(vec3 p) {
          vec3 a = vec3(abs(p.x), p.y, p.z);
          return exp(-dot((a - vec3(0.22, 0.18, 0.42)) / vec3(0.11, 0.08, 0.1), (a - vec3(0.22, 0.18, 0.42)) / vec3(0.11, 0.08, 0.1)));
        }
        // Upper lid crease.
        float lid(vec3 p) {
          vec3 a = vec3(abs(p.x), p.y, p.z);
          return exp(-dot((a - vec3(0.22, 0.26, 0.4)) / vec3(0.12, 0.035, 0.1), (a - vec3(0.22, 0.26, 0.4)) / vec3(0.12, 0.035, 0.1)));
        }`,
      )
      .replace(
        "#include <color_fragment>",
        `#include <color_fragment>
        {
          vec3 p = vRest;
          float n = noise3(p * 7.0) * 0.55 + noise3(p * 22.0) * 0.45;
          // Base = readable charcoal person, not neon lattice.
          vec3 tone = vec3(0.14, 0.15, 0.17) * (0.92 + 0.16 * n);
          float cuts = seam(p);
          tone = mix(tone, tone * 0.55, cuts * 0.7);
          // Amber energy only in the seams — defines form, doesn't paint the whole head yellow.
          tone += vec3(0.35, 0.28, 0.04) * cuts * 0.35;
          // Eye sockets: darker bowls so lids and gaze read clearly.
          float sock = socket(p);
          tone = mix(tone, vec3(0.04, 0.045, 0.055), sock * 0.85);
          // Lid fold: slightly warmer ridge above the socket.
          float lids = lid(p);
          tone = mix(tone, mix(tone, vec3(0.22, 0.18, 0.1), 0.55), lids * 0.9);
          // Lips: distinct plate colour from the lips attribute (morphs still move them).
          vec3 lipTone = vec3(0.28, 0.12, 0.1);
          vec3 lipEdge = vec3(0.55, 0.38, 0.08);
          vec3 lips = mix(lipTone, lipEdge, 0.35 + 0.4 * n);
          tone = mix(tone, lips, clamp(vLips, 0.0, 1.0) * 0.95);
          // Soft cheek / nose volume.
          float nose = exp(-dot((p - vec3(0.0, 0.05, 0.55)) / vec3(0.08, 0.12, 0.1), (p - vec3(0.0, 0.05, 0.55)) / vec3(0.08, 0.12, 0.1)));
          tone = mix(tone, tone * 1.12, nose * 0.25);
          diffuseColor.rgb = tone;
        }`,
      )
      .replace(
        "#include <roughnessmap_fragment>",
        `#include <roughnessmap_fragment>
        {
          float cuts = seam(vRest);
          float sock = socket(vRest);
          roughnessFactor = mix(0.42, 0.62, cuts);
          roughnessFactor = mix(roughnessFactor, 0.55, clamp(vLips, 0.0, 1.0));
          roughnessFactor = mix(roughnessFactor, 0.7, sock * 0.5);
        }`,
      )
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        {
          float cuts = seam(vRest);
          float lips = clamp(vLips, 0.0, 1.0);
          totalEmissiveRadiance += vec3(0.4, 0.3, 0.05) * cuts * 0.25;
          totalEmissiveRadiance += vec3(0.25, 0.12, 0.04) * lips * 0.12;
        }`,
      );
  };

  m.customProgramCacheKey = () => "void-persona-face-v2";
  return m;
}

export function personaCloth(): THREE.MeshPhysicalMaterial {
  return new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(0x0c0e12),
    metalness: 0.55,
    roughness: 0.55,
    emissive: new THREE.Color(0x08060a),
    emissiveIntensity: 0.08,
  });
}
