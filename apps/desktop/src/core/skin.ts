import * as THREE from "three";

const NOISE = /* glsl */ `
  float hash3(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
  float noise3(vec3 x) {
    vec3 i = floor(x); vec3 f = fract(x); f = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(hash3(i), hash3(i + vec3(1, 0, 0)), f.x), mix(hash3(i + vec3(0, 1, 0)), hash3(i + vec3(1, 1, 0)), f.x), f.y),
      mix(mix(hash3(i + vec3(0, 0, 1)), hash3(i + vec3(1, 0, 1)), f.x), mix(hash3(i + vec3(0, 1, 1)), hash3(i + vec3(1, 1, 1)), f.x), f.y), f.z);
  }
  // How far a point is below the neckline of the top, which is lower at the throat than at the nape.
  float below(vec3 p) { return -0.5 - 0.1 * smoothstep(-0.6, 0.1, p.z) - p.y; }
  float spot(vec3 p, vec3 c, vec3 r) { vec3 d = (p - c) / r; return exp(-dot(d, d)); }
`;

type Shader = Parameters<THREE.Material["onBeforeCompile"]>[0];

function inject(shader: Shader, vertexHead: string, vertexBody: string, head: string, edits: Record<string, string>): void {
  shader.vertexShader = shader.vertexShader
    .replace("#include <common>", `#include <common>\n${vertexHead}`)
    .replace("#include <begin_vertex>", `#include <begin_vertex>\n${vertexBody}`);
  shader.fragmentShader = shader.fragmentShader.replace("#include <common>", `#include <common>\n${NOISE}\n${head}`);
  for (const [chunk, code] of Object.entries(edits)) {
    shader.fragmentShader = shader.fragmentShader.replace(`#include <${chunk}>`, `#include <${chunk}>\n${code}`);
  }
}

/** Skin with colour, pores, oil and the red glow light gets inside it. Everything is painted from position. */
export function skinMaterial(): THREE.MeshPhysicalMaterial {
  const m = new THREE.MeshPhysicalMaterial({
    roughness: 0.5,
    sheen: 0.35,
    sheenRoughness: 0.45,
    sheenColor: new THREE.Color(0.55, 0.3, 0.22),
    specularIntensity: 0.75,
  });
  m.onBeforeCompile = (shader) =>
    inject(
      shader,
      "attribute float lips; attribute float hair; varying vec3 vRest; varying float vLips; varying float vHair;",
      "vRest = position; vLips = lips; vHair = hair;",
      `
      varying vec3 vRest; varying float vLips; varying float vHair;
      float pores(vec3 p) {
        return noise3(p * 95.0) * 0.6 + noise3(p * 210.0) * 0.4 + vLips * 1.6 * noise3(vec3(p.x * 85.0, p.y * 9.0, 3.0));
      }`,
      {
        color_fragment: `
        if (below(vRest) > 0.03) discard;
        vec3 r = vRest; vec3 a = vec3(abs(r.x), r.yz);
        float mottle = noise3(r * 9.0) * 0.6 + noise3(r * 27.0) * 0.4;
        vec3 tone = vec3(0.47, 0.262, 0.178) * (0.86 + 0.28 * mottle);
        float red = 0.75 * spot(a, vec3(0.26, 0.14, 0.27), vec3(0.15, 0.12, 0.25)) + 0.7 * spot(r, vec3(0.0, 0.16, 0.55), vec3(0.09, 0.08, 0.14))
          + 0.8 * smoothstep(0.53, 0.6, a.x) * step(-0.1, r.y) + 0.35 * spot(r, vec3(0.0, -0.25, 0.42), vec3(0.12, 0.08, 0.2));
        tone = mix(tone, vec3(0.45, 0.175, 0.125), clamp(red, 0.0, 1.0) * (0.35 + 0.3 * mottle));
        tone *= 1.0 - 0.28 * spot(a, vec3(0.2, 0.32, 0.27), vec3(0.1, 0.035, 0.12));
        tone *= mix(vec3(1.0), vec3(0.93, 0.85, 0.82), spot(a, vec3(0.2, 0.44, 0.28), vec3(0.13, 0.035, 0.14)));
        // Close-shaven beard.
        float beard = smoothstep(0.075, 0.02, r.y + 0.55 * max(0.0, 0.2 - a.x) * step(a.x, 0.2) - 0.02 - 0.55 * smoothstep(0.24, 0.52, a.x))
          * smoothstep(-0.52, -0.36, r.y) * smoothstep(-0.32, -0.12, r.z);
        beard *= 1.0 - vLips;
        tone = mix(tone, tone * vec3(0.66, 0.7, 0.76), beard * (0.6 + 0.4 * smoothstep(0.35, 0.75, noise3(r * 170.0))) * 0.42);
        vec3 lip = vec3(0.33, 0.13, 0.108) * (0.85 + 0.3 * mottle);
        tone = mix(tone, lip, vLips * 0.8);
        tone = mix(tone, vec3(0.022, 0.014, 0.01), vHair * 0.92);
        diffuseColor.rgb = tone;`,
        roughnessmap_fragment: `
        float oil = spot(vRest, vec3(0.0, 0.28, 0.5), vec3(0.09, 0.2, 0.2)) + 0.8 * spot(vRest, vec3(0.0, 0.7, 0.42), vec3(0.25, 0.12, 0.2));
        roughnessFactor = mix(0.56 - 0.13 * oil + 0.1 * noise3(vRest * 60.0), 0.36, vLips * 0.8);
        roughnessFactor = mix(roughnessFactor, 0.85, vHair);`,
        normal_fragment_maps: `
        {
          float h = pores(vRest);
          vec3 px = dFdx(vViewPosition); vec3 py = dFdy(vViewPosition);
          float sharp = 1.0 - smoothstep(0.004, 0.02, length(fwidth(vRest)));
          vec3 r1 = cross(py, normal); vec3 r2 = cross(normal, px);
          float det = dot(px, r1);
          vec3 grad = sign(det) * (dFdx(h) * r1 + dFdy(h) * r2);
          normal = normalize(abs(det) * normal - grad * 0.0011 * sharp);
        }`,
        lights_fragment_end: `
        #if NUM_DIR_LIGHTS > 0
        {
          float nl = dot(normal, directionalLights[0].direction);
          float bleed = max(0.0, smoothstep(-0.45, 0.4, nl) * 0.5 - max(nl, 0.0));
          reflectedLight.directDiffuse += diffuseColor.rgb * vec3(0.95, 0.24, 0.1) * bleed * directionalLights[0].color * 0.3;
        }
        #endif`,
      },
    );
  return m;
}

/** An eyeball, centred on its own origin, with a blue iris. */
export function eyeMaterial(glow: { value: THREE.Color }): THREE.MeshPhysicalMaterial {
  const m = new THREE.MeshPhysicalMaterial({ roughness: 0.12, clearcoat: 1, clearcoatRoughness: 0.02, specularIntensity: 0.6 });
  m.onBeforeCompile = (shader) => {
    shader.uniforms.uGlow = glow;
    inject(
      shader,
      "varying vec3 vRest; varying vec3 vHead;",
      // The mesh turns about its own centre, so its matrix gives the place in the socket.
      "vRest = position; vHead = mat3(modelMatrix) * position;",
      "varying vec3 vRest; varying vec3 vHead; uniform vec3 uGlow; float irisAmount;",
      {
        color_fragment: `
        vec3 d = normalize(vRest);
        float a = acos(clamp(d.z, -1.0, 1.0));
        float turn = atan(d.y, d.x);
        irisAmount = smoothstep(0.475, 0.44, a);
        float pupil = smoothstep(0.165, 0.185, a);
        float fibre = noise3(vec3(cos(turn) * 14.0, sin(turn) * 14.0, a * 5.0)) * 0.6 + noise3(vec3(cos(turn) * 34.0, sin(turn) * 34.0, a * 9.0)) * 0.4;
        vec3 iris = mix(vec3(0.016, 0.06, 0.105), vec3(0.11, 0.25, 0.33), smoothstep(0.25, 0.8, fibre));
        iris = mix(iris, vec3(0.2, 0.14, 0.07), smoothstep(0.29, 0.19, a) * 0.55 * fibre);
        iris *= mix(1.0, 0.14, smoothstep(0.37, 0.465, a));
        float vein = smoothstep(0.62, 0.8, noise3(d * vec3(16.0, 38.0, 16.0))) * smoothstep(0.6, 1.1, a);
        vec3 white = mix(vec3(0.66, 0.63, 0.6), vec3(0.6, 0.3, 0.26), 0.25 * smoothstep(0.6, 1.2, a) + 0.25 * vein);
        diffuseColor.rgb = mix(white, iris * pupil, irisAmount);
        // The lids keep light off the top of the eye.
        float under = smoothstep(0.022, -0.03, vHead.y - 0.012) * smoothstep(0.1, 0.055, abs(vHead.x));
        diffuseColor.rgb *= mix(0.22, 1.0, under);`,
        emissivemap_fragment: "totalEmissiveRadiance += uGlow * irisAmount * pupil * (0.3 + fibre) * smoothstep(0.52, 0.3, a);",
      },
    );
  };
  return m;
}

export function hairMaterial(moves: number, uniforms: Record<string, THREE.IUniform>): THREE.ShaderMaterial {
  const names = Array.from({ length: moves }, (_, i) => i);
  return new THREE.ShaderMaterial({
    side: THREE.DoubleSide,
    uniforms,
    vertexShader: /* glsl */ `
      attribute vec3 along; attribute vec4 strand;
      ${names.map((i) => `attribute vec3 move${i}; uniform float uMove${i};`).join("\n")}
      varying vec3 vT; varying vec3 vN; varying vec3 vV; varying vec2 vS;
      void main() {
        vec3 p = position ${names.map((i) => `+ move${i} * uMove${i}`).join(" ")};
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        vT = normalize(normalMatrix * along); vN = normalize(normalMatrix * normal); vV = normalize(-mv.xyz);
        vec3 side = normalize(cross(vT, vV));
        mv.xyz += side * strand.x * strand.z * (1.0 - 0.8 * strand.y * strand.y);
        vS = strand.yw;
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uKey; uniform vec3 uRimA; uniform vec3 uRimB; uniform vec3 uRimAColor; uniform vec3 uRimBColor; uniform float uLight;
      varying vec3 vT; varying vec3 vN; varying vec3 vV; varying vec2 vS;
      float shine(vec3 l, float shift, float power) {
        float th = dot(normalize(vT + vN * shift), normalize(l + vV));
        return pow(sqrt(max(0.0, 1.0 - th * th)), power);
      }
      void main() {
        vec3 color = mix(vec3(0.014, 0.009, 0.006), vec3(0.042, 0.026, 0.016), vS.y);
        float lit = max(0.0, dot(vN, uKey) * 0.75 + 0.25);
        float deep = mix(0.3, 1.0, smoothstep(0.0, 0.5, vS.x));
        vec3 c = color * (0.35 + 2.1 * lit) * deep;
        float jitter = (vS.y - 0.5) * 0.22;
        c += (vec3(0.075, 0.066, 0.06) * shine(uKey, -0.12 + jitter, 90.0) + color * 2.4 * shine(uKey, 0.14 + jitter, 26.0)) * lit * deep;
        c += uRimAColor * (0.25 * shine(uRimA, jitter, 24.0) + 0.05) * max(0.0, dot(vN, uRimA)) * deep;
        c += uRimBColor * (0.25 * shine(uRimB, jitter, 24.0) + 0.05) * max(0.0, dot(vN, uRimB)) * deep;
        gl_FragColor = vec4(c * uLight, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
}

/** Teeth, gums and tongue: wet, and darker the deeper they sit. */
export function mouthMaterial(color: number, roughness: number): THREE.MeshPhysicalMaterial {
  const m = new THREE.MeshPhysicalMaterial({ color, roughness });
  m.onBeforeCompile = (shader) =>
    inject(shader, "varying vec3 vRest;", "vRest = position;", "varying vec3 vRest;", {
      lights_fragment_end: `
      float lit = 0.02 + 0.75 * smoothstep(0.2, 0.44, vRest.z - 0.5 * abs(vRest.x) * abs(vRest.x) * 4.0);
      reflectedLight.directDiffuse *= lit; reflectedLight.directSpecular *= lit * 0.6;
      reflectedLight.indirectDiffuse *= lit; reflectedLight.indirectSpecular *= lit * 0.5;`,
    });
  return m;
}

/** A fine dark knit. */
export function clothMaterial(): THREE.MeshPhysicalMaterial {
  const m = new THREE.MeshPhysicalMaterial({ color: 0x0c0e12, roughness: 0.82, sheen: 0.5, sheenRoughness: 0.5, sheenColor: new THREE.Color(0.1, 0.12, 0.16) });
  m.onBeforeCompile = (shader) =>
    inject(shader, "varying vec3 vRest;", "vRest = position;", "varying vec3 vRest;", {
      color_fragment: `
      if (below(vRest) < 0.0) discard;
      float angle = atan(vRest.x, vRest.z + 0.35);
      float rib = 0.5 + 0.5 * sin(angle * 190.0);
      float row = 0.5 + 0.5 * sin(vRest.y * 260.0 + sin(angle * 190.0) * 1.2);
      diffuseColor.rgb *= 0.6 + 0.55 * rib * (0.6 + 0.4 * row);`,
    });
  return m;
}
