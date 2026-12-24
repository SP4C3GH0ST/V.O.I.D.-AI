import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { buildHead } from "./face";
import { MouthTrack, REST } from "./mouth";
import { CoreErrorBoundary, type CoreProps } from "./NeuralCore";
import { usePacedFrames } from "./pacing";
import type { CoreStatus } from "./state";
import { summarizeFrames, visualTarget, type VisualTarget } from "./visual";

export const FACE_VIEW = { yaw: 0, pitch: 0.02, zoom: 1 } as const;

const STATS_WINDOW_MS = 10_000;

/** V.O.I.D.'s face: an original sculpted head. The mouth follows the speech being played; the rest follows state. */
export function FaceCore(props: CoreProps) {
  return (
    <CoreErrorBoundary>
      <Canvas
        className="core-canvas"
        frameloop="demand"
        dpr={props.compact ? [1, 1.5] : [1, 2]}
        camera={{ position: [0, 0, 5.2], fov: 32 }}
        gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
        onCreated={({ gl }) => {
          gl.setClearColor(0x000000, 0);
          const ctx = gl.getContext();
          const dbg = ctx.getExtension("WEBGL_debug_renderer_info");
          props.onRenderer?.(dbg ? String(ctx.getParameter(dbg.UNMASKED_RENDERER_WEBGL)) : "unknown");
        }}
        aria-hidden
      >
        <Scene {...props} />
      </Canvas>
    </CoreErrorBoundary>
  );
}

/** How the face holds itself in each state: eyelids (1 open), brows (raised above 0), and where it looks. */
function pose(status: CoreStatus): { lids: number; brow: number; look: [number, number]; alive: number } {
  switch (status) {
    case "listening":
      return { lids: 1.08, brow: 0.6, look: [0, 0], alive: 1 };
    case "planning":
    case "executing":
      return { lids: 0.82, brow: -0.5, look: [0.35, 0.45], alive: 1 };
    case "approval":
      return { lids: 1.05, brow: 0.8, look: [0, 0], alive: 0.6 };
    case "error":
      return { lids: 0.7, brow: -0.8, look: [0, -0.2], alive: 0.5 };
    case "stopped":
    case "disconnected":
      return { lids: 0.12, brow: 0, look: [0, -0.3], alive: 0 };
    default:
      return { lids: 0.95, brow: 0, look: [0, 0], alive: 1 };
  }
}

function Scene({ status, settings, subscribe, view, compact = false, onStats }: CoreProps) {
  const { invalidate } = useThree();
  const head = useMemo(() => buildHead(compact), [compact]);
  useEffect(() => () => head.dispose(), [head]);
  const busy = status === "executing" || status === "planning";
  const target = useMemo(
    () => visualTarget(status, settings.palette, settings.intensity),
    [status, settings.palette, settings.intensity],
  );
  const [uniforms] = useState(() => makeUniforms(target));
  const materials = useMemo(
    () => ({
      skin: [{ uniforms, vertexShader: SKIN_VS, fragmentShader: SKIN_FS }] as [THREE.ShaderMaterialParameters],
      dust: [{ uniforms, vertexShader: DUST_VS, fragmentShader: DUST_FS }] as [THREE.ShaderMaterialParameters],
    }),
    [uniforms],
  );
  const group = useRef<THREE.Group>(null);
  const [mouth] = useState(() => new MouthTrack());
  const eyes = useRef({ nextBlink: 2, blink: 1, nextGlance: 3, x: 0, y: 0 });
  const frames = useRef({ intervals: [] as number[], last: 0, lastStats: 0 });

  useEffect(() => {
    view.redraw = invalidate;
    return () => {
      view.redraw = () => undefined;
    };
  }, [view, invalidate]);

  useEffect(() => subscribe((e) => mouth.accept(e)), [subscribe, mouth]);

  // Reduced motion: one still frame per state.
  useEffect(() => {
    if (!settings.reducedMotion) return;
    applyTarget(uniforms, target, 1);
    const p = pose(status);
    uniforms.uLids.value = p.lids;
    uniforms.uBrow.value = p.brow;
    uniforms.uLook.value.set(...p.look);
    uniforms.uOpen.value = REST.open;
    uniforms.uWide.value = REST.wide;
    invalidate();
  }, [settings.reducedMotion, status, target, uniforms, invalidate]);

  // Lip movement needs the full rate, so only silent work is slowed down.
  usePacedFrames(settings.lowPower && busy ? 30 : settings.fps, settings.reducedMotion, invalidate, () => {
    frames.current.last = 0;
  });

  useFrame(({ gl, size }, delta) => {
    const dt = Math.min(delta, 0.1);
    const now = performance.now();
    uniforms.uPixel.value = gl.getPixelRatio() * Math.min(2, size.height / 380);
    let sway = 0;
    let nod = 0;
    if (!settings.reducedMotion) {
      const k = 1 - Math.exp(-dt * 4);
      const p = pose(status);
      applyTarget(uniforms, target, k);
      uniforms.uTime.value += dt * uniforms.uTimeScale.value;
      const t = now / 1000;
      const e = eyes.current;
      if (p.alive > 0 && t > e.nextBlink) {
        e.blink = 0;
        e.nextBlink = t + 2.2 + Math.random() * 3.5;
      }
      e.blink = Math.min(1, e.blink + dt * 6);
      if (t > e.nextGlance) {
        e.nextGlance = t + 0.8 + Math.random() * 2.4;
        e.x = (Math.random() - 0.5) * 0.35;
        e.y = (Math.random() - 0.5) * 0.2;
      }
      // A blink closes and reopens within the same sweep.
      const lid = p.lids * Math.abs(1 - 2 * Math.min(1, e.blink + 0.0001)) ** 0.7;
      uniforms.uLids.value += ((e.blink < 1 ? lid : p.lids) - uniforms.uLids.value) * Math.min(1, dt * 30);
      uniforms.uBrow.value += (p.brow - uniforms.uBrow.value) * k;
      uniforms.uLook.value.x += (p.look[0] + e.x * p.alive - uniforms.uLook.value.x) * Math.min(1, dt * 12);
      uniforms.uLook.value.y += (p.look[1] + e.y * p.alive - uniforms.uLook.value.y) * Math.min(1, dt * 12);
      const shape = mouth.shapeAt(Date.now());
      const fast = Math.min(1, dt * 38);
      uniforms.uOpen.value += (shape.open - uniforms.uOpen.value) * fast;
      uniforms.uWide.value += (shape.wide - uniforms.uWide.value) * fast;
      sway = (Math.sin(t * 0.43) * 0.06 + Math.sin(t * 0.91) * 0.025) * p.alive;
      nod = (Math.sin(t * 0.57) * 0.025 + uniforms.uOpen.value * 0.03) * p.alive;
      if (!view.held && now > view.resumeAt) {
        view.yaw += (FACE_VIEW.yaw - view.yaw) * dt;
        view.pitch += (FACE_VIEW.pitch - view.pitch) * dt;
      }
    }
    group.current?.rotation.set(view.pitch + nod, view.yaw + sway, 0, "XYZ");
    group.current?.scale.setScalar(view.zoom);

    const f = frames.current;
    if (f.last > 0 && !settings.reducedMotion) f.intervals.push(now - f.last);
    f.last = now;
    if (now - f.lastStats > STATS_WINDOW_MS) {
      const stats = summarizeFrames(f.intervals, head.getAttribute("position").count, 1);
      if (stats) onStats?.(stats);
      f.intervals = [];
      f.lastStats = now;
    }
  });

  return (
    <group ref={group} position={[0, 0.08, 0]}>
      <mesh geometry={head}>
        <shaderMaterial args={materials.skin} transparent />
      </mesh>
      <points geometry={head}>
        <shaderMaterial args={materials.dust} transparent depthWrite={false} blending={THREE.AdditiveBlending} />
      </points>
    </group>
  );
}

type Uniforms = ReturnType<typeof makeUniforms>;

function makeUniforms(t: VisualTarget) {
  return {
    uTime: { value: 0 },
    uPixel: { value: 1 },
    uTimeScale: { value: t.timeScale },
    uPulse: { value: t.pulse },
    uBrightness: { value: t.brightness },
    uColorA: { value: new THREE.Color(...t.colorA) },
    uColorB: { value: new THREE.Color(...t.colorB) },
    uHot: { value: new THREE.Color(...t.hot) },
    uOpen: { value: REST.open },
    uWide: { value: REST.wide },
    uLids: { value: 0.95 },
    uBrow: { value: 0 },
    uLook: { value: new THREE.Vector2() },
  };
}

const tmp = new THREE.Color();

function applyTarget(u: Uniforms, t: VisualTarget, k: number): void {
  u.uTimeScale.value += (t.timeScale - u.uTimeScale.value) * k;
  u.uPulse.value += (t.pulse - u.uPulse.value) * k;
  u.uBrightness.value += (t.brightness - u.uBrightness.value) * k;
  u.uColorA.value.lerp(tmp.setRGB(...t.colorA), k);
  u.uColorB.value.lerp(tmp.setRGB(...t.colorB), k);
  u.uHot.value.lerp(tmp.setRGB(...t.hot), k);
}

const COMMON = /* glsl */ `
  uniform float uTime; uniform float uPixel; uniform float uPulse; uniform float uBrightness;
  uniform float uOpen; uniform float uWide; uniform float uLids; uniform float uBrow; uniform vec2 uLook;
  uniform vec3 uColorA; uniform vec3 uColorB; uniform vec3 uHot;
  const float MOUTH_Y = -0.43;
  const vec2 EYE = vec2(0.285, 0.13);
  float mouthWidth() { return mix(0.135, 0.235, uWide) - 0.02 * uOpen; }
  // Jaw, lips and brows, in the head's own space.
  vec3 deform(vec3 p) {
    float front = smoothstep(0.1, 0.5, p.z);
    float jaw = smoothstep(MOUTH_Y + 0.02, MOUTH_Y - 0.12, p.y) * smoothstep(-1.5, -1.0, p.y) * smoothstep(-0.2, 0.5, p.z);
    p.y -= jaw * uOpen * 0.13;
    p.z -= jaw * uOpen * 0.03;
    float lips = exp(-pow((p.y - MOUTH_Y) / 0.13, 2.0)) * exp(-pow(p.x / 0.26, 2.0)) * front;
    p.z += lips * (0.5 - uWide) * 0.09;
    float brow = exp(-pow((p.y - 0.31) / 0.09, 2.0)) * exp(-pow((abs(p.x) - 0.27) / 0.2, 2.0)) * front;
    p.y += brow * uBrow * 0.035;
    return p;
  }
`;

const SKIN_VS = /* glsl */ `
  ${COMMON}
  varying vec3 vP; varying vec3 vN; varying vec3 vView;
  void main() {
    vP = deform(position);
    vN = normalMatrix * normal;
    vec4 mv = modelViewMatrix * vec4(vP, 1.0);
    vView = -mv.xyz;
    gl_Position = projectionMatrix * mv;
  }
`;

const SKIN_FS = /* glsl */ `
  ${COMMON}
  varying vec3 vP; varying vec3 vN; varying vec3 vView;
  void main() {
    vec3 n = normalize(vN);
    float facing = max(dot(n, normalize(vView)), 0.0);
    float rim = pow(1.0 - facing, 2.2);
    float key = max(dot(n, normalize(vec3(-0.5, 0.65, 0.6))), 0.0);
    float fill = max(dot(n, normalize(vec3(0.8, -0.1, 0.35))), 0.0);
    vec3 col = uColorA * (0.05 + 0.42 * pow(key, 1.5) + 0.13 * fill);
    col += uColorB * (0.55 * pow(key, 7.0) + 0.6 * rim);
    // Contour lines, like a scan of a sculpture.
    float line = abs(fract(vP.y * 26.0) - 0.5);
    col += mix(uColorA, uColorB, 0.5) * smoothstep(0.08, 0.0, line) * (0.06 + 0.2 * key + 0.15 * rim);
    float sweep = smoothstep(0.93, 1.0, fract(vP.y * 0.4 - uTime * 0.16));
    col += uHot * sweep * 0.13 * (0.4 + uPulse);

    float front = smoothstep(0.2, 0.45, vP.z);

    // Eyes: an almond that the lids close, with a lit iris that looks around.
    vec2 e = vec2(abs(vP.x) - EYE.x, vP.y - EYE.y);
    e.y -= e.x * 0.12;
    float reach = clamp(1.0 - pow(e.x / 0.135, 2.0), 0.0, 1.0);
    float upper = 0.066 * uLids * pow(reach, 0.75);
    float lower = -0.04 * min(uLids, 1.0) * reach;
    float inside = smoothstep(0.0, 0.007, upper - e.y) * smoothstep(0.0, 0.007, e.y - lower) * step(0.001, reach) * front;
    vec2 g = vec2(vP.x - sign(vP.x) * EYE.x, vP.y - EYE.y) - uLook * vec2(0.05, 0.03);
    float r = length(g);
    vec3 eye = uColorA * 0.05 + uColorB * 0.1 * reach;
    float iris = smoothstep(0.05, 0.044, r);
    eye += uHot * iris * (0.35 + 0.65 * smoothstep(0.016, 0.046, r) + 0.15 * sin(atan(g.y, g.x) * 22.0));
    eye *= 1.0 - 0.92 * smoothstep(0.02, 0.016, r);
    eye += vec3(1.0) * smoothstep(0.011, 0.006, length(g - vec2(-0.016, 0.018))) * 0.9;
    eye += uHot * exp(-r * r * 260.0) * 0.18;
    col = mix(col, eye, inside);
    float lidLine = smoothstep(0.011, 0.0, abs(e.y - upper)) * smoothstep(0.0, 0.12, reach) * front;
    col += uColorB * lidLine * 0.6;
    float crease = smoothstep(0.008, 0.0, abs(e.y - 0.09 - 0.012 * reach)) * smoothstep(0.1, 0.6, reach) * front;
    col *= 1.0 - 0.45 * crease;

    // Brows.
    float bx = (abs(vP.x) - 0.28) / 0.18;
    float arc = 0.295 + uBrow * 0.03 - 0.035 * bx * bx - 0.018 * uBrow * bx * step(uBrow, 0.0);
    float browMark = smoothstep(0.02 * (1.1 - 0.5 * bx), 0.0, abs(vP.y - arc)) * smoothstep(1.0, 0.75, abs(bx)) * front;
    col = mix(col, uColorB * 0.75, browMark * 0.6);

    // Mouth: lips around an opening that is dark inside, with a hint of teeth.
    float w = mouthWidth();
    float mx = vP.x / w;
    float across = clamp(1.0 - mx * mx, 0.0, 1.0);
    float my = vP.y - MOUTH_Y - 0.016 * mx * mx * (uWide - 0.3);
    float top = 0.022 * uOpen * pow(across, 0.6);
    float bottom = -0.13 * uOpen * pow(across, 0.55);
    float gap = smoothstep(0.0, 0.006, top - my) * smoothstep(0.0, 0.006, my - bottom) * step(0.001, across) * front;
    float bow = 0.012 * exp(-pow(vP.x / 0.028, 2.0));
    float upLip = smoothstep(top - 0.004, top + 0.002, my) * smoothstep(top + 0.05 * pow(across, 0.7) - bow, top + 0.036 * pow(across, 0.7) - bow, my);
    float lowLip = smoothstep(bottom + 0.004, bottom - 0.002, my) * smoothstep(bottom - 0.066 * pow(across, 0.6), bottom - 0.046 * pow(across, 0.6), my);
    float lips = max(upLip, lowLip) * step(0.001, across) * front;
    float sheen = smoothstep(0.022, 0.0, abs(my - bottom + 0.026)) * across;
    col = mix(col, uColorA * (0.2 + 0.3 * key) + uColorB * (0.1 + 0.32 * sheen), lips * 0.85);
    float seam = smoothstep(0.007, 0.0, abs(my - top)) * step(0.001, across) * (1.0 - smoothstep(0.0, 0.12, uOpen)) * front;
    col *= 1.0 - 0.8 * seam;
    float teeth = smoothstep(top - 0.032, top - 0.024, my) * smoothstep(0.95, 0.6, abs(mx)) * smoothstep(0.15, 0.4, uOpen);
    vec3 inner = uColorA * 0.02 + uHot * 0.05 * uOpen + uColorB * 0.3 * teeth;
    col = mix(col, inner, gap);

    // The neck dissolves into light.
    float a = smoothstep(-1.62, -1.12, vP.y);
    gl_FragColor = vec4(col * uBrightness * 1.25, a);
  }
`;

const DUST_VS = /* glsl */ `
  ${COMMON}
  attribute float seed;
  varying float vA; varying vec3 vC;
  void main() {
    vec3 p = deform(position);
    float low = smoothstep(-0.9, -1.6, p.y);
    float back = smoothstep(0.45, 0.05, p.z);
    float keep = step(0.965 - low * 0.35 - back * 0.08, seed);
    float drift = fract(seed * 17.0 + uTime * 0.12);
    p += normal * (0.008 + low * drift * 0.35);
    p.y -= low * drift * 0.2;
    vec3 n = normalize(normalMatrix * normal);
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    float rim = 1.0 - abs(dot(n, normalize(-mv.xyz)));
    float twinkle = 0.5 + 0.5 * sin(uTime * (1.0 + seed * 3.0) + seed * 60.0);
    // The features stay clean: no dust over the eyes or the mouth.
    float clear = smoothstep(0.1, 0.2, length(vec2(abs(p.x) - EYE.x, p.y - EYE.y)))
      * smoothstep(0.16, 0.3, length(vec2(p.x * 0.8, p.y - MOUTH_Y)));
    vA = keep * mix(1.0, clear, step(0.3, p.z)) * (0.1 + 0.4 * rim * rim + 0.4 * low * (1.0 - drift)) * (0.3 + 0.7 * twinkle);
    vC = mix(uColorB, uHot, step(0.992, seed));
    gl_PointSize = keep * (0.9 + 0.8 * seed) * uPixel * (5.2 / -mv.z);
    gl_Position = projectionMatrix * mv;
  }
`;

const DUST_FS = /* glsl */ `
  ${COMMON}
  varying float vA; varying vec3 vC;
  void main() {
    gl_FragColor = vec4(vC, smoothstep(0.5, 0.1, length(gl_PointCoord - 0.5)) * vA * uBrightness);
  }
`;
