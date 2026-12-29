import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { VoidEvent } from "@void/contracts";
import * as THREE from "three";
import { getBrain } from "./brain";
import { usePacedFrames } from "./pacing";
import { HUBS, hubIndex, ongoing, ROUTES, signalsFor, type HubId, type Signal } from "./routes";
import type { ActiveRun, CoreStatus } from "./state";
import { QualityGovernor, runSeed, satelliteColor, summarizeFrames, visualTarget, type FrameStats, type VisualTarget } from "./visual";

export interface CoreSettings {
  palette: import("../settings").Palette;
  intensity: number;
  fps: 30 | 60;
  reducedMotion: boolean;
  lowPower: boolean;
}

/** Where the owner has turned the brain. Shared with the tile, which handles mouse and keyboard. */
export interface BrainView {
  yaw: number;
  pitch: number;
  zoom: number;
  held: boolean;
  /** Automatic turning resumes after this time (performance.now). */
  resumeAt: number;
  redraw: () => void;
}

/** Large tile — closer, still the whole brain. */
export const HOME_VIEW = { yaw: -0.72, pitch: 0.14, zoom: 1.02 } as const;
/** Small tile — whole brain fits with a little margin. */
export const HOME_VIEW_FIT = { yaw: -0.35, pitch: 0.08, zoom: 0.76 } as const;

export function newBrainView(): BrainView {
  return { ...HOME_VIEW, held: false, resumeAt: 0, redraw: () => undefined };
}

export function frameAmount(fit?: boolean, frame?: number): number {
  if (typeof frame === "number" && Number.isFinite(frame)) return Math.min(1, Math.max(0, frame));
  return fit ? 1 : 0;
}

export function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function brainHome(t: number) {
  return {
    yaw: lerp(HOME_VIEW.yaw, HOME_VIEW_FIT.yaw, t),
    pitch: lerp(HOME_VIEW.pitch, HOME_VIEW_FIT.pitch, t),
    zoom: lerp(HOME_VIEW.zoom, HOME_VIEW_FIT.zoom, t),
  };
}

export interface CoreProps {
  status: CoreStatus;
  runs: readonly ActiveRun[];
  settings: CoreSettings;
  fixture: boolean;
  subscribe: (fn: (e: VoidEvent) => void) => () => void;
  view: BrainView;
  selected?: HubId | null;
  /** Region labels to keep over their region, by hub. */
  labels?: ReadonlyMap<HubId, HTMLElement>;
  /** Ambient orb: lighter geometry, transparent background. */
  compact?: boolean;
  /** Small / unmaximized window — pull camera back so the subject fits. */
  fit?: boolean;
  /** 0 = maximized close-up, 1 = small fitted tile. Values in between scale the framing. */
  frame?: number;
  onStats?: (stats: FrameStats) => void;
  onRenderer?: (gpu: string) => void;
}

const STATS_WINDOW_MS = 10_000;
const ADAPT_WINDOW_MS = 2_000;
const TRAVEL_S = 0.42;
const ONGOING_EVERY_S = 0.5;
/** A fast reply sends many updates a second; more pulses than this per route would only blur together. */
const MIN_GAP_S = 0.11;
const MAX_PULSES = 64;
const TRAIL = 7;

export function NeuralCore(props: CoreProps) {
  const t = props.compact ? 1 : frameAmount(props.fit, props.frame);
  return (
    <CoreErrorBoundary>
      <Canvas
        className="core-canvas"
        frameloop="demand"
        dpr={[1, 2]}
        camera={{ position: [0, 0, lerp(4.72, 6.05, t)], fov: lerp(36, 46, t) }}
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

interface Pulse extends Signal {
  start: number;
  color: THREE.Color;
}

function Scene({ status, runs, settings, fixture, subscribe, view, selected, labels, compact = false, fit = false, frame, onStats }: CoreProps) {
  const { invalidate, camera } = useThree();
  const t = compact ? 1 : frameAmount(fit, frame);
  useEffect(() => {
    camera.position.set(0, 0, lerp(4.72, 6.05, t));
    if ("fov" in camera) {
      (camera as THREE.PerspectiveCamera).fov = lerp(36, 46, t);
      (camera as THREE.PerspectiveCamera).updateProjectionMatrix();
    }
    invalidate();
  }, [camera, t, invalidate]);
  const brain = getBrain(compact);
  const busy = status === "executing" || status === "planning";
  const fps = settings.lowPower && busy ? 30 : settings.fps;
  const maxQuality = settings.lowPower && busy ? 0.5 : 1;
  const target = useMemo(
    () => visualTarget(status, settings.palette, settings.intensity),
    [status, settings.palette, settings.intensity],
  );
  const curves = useMemo(buildCurves, []);
  const tracts = useMemo(() => buildTracts(curves), [curves]);
  const halo = useMemo(buildHalo, []);
  const sparks = useMemo(buildSparks, []);
  const lights = useMemo(buildLights, []);
  // The surface points are shared with other mounts, so each scene limits its own copy of the draw range.
  const points = useMemo(() => {
    const g = new THREE.BufferGeometry();
    for (const [name, attribute] of Object.entries(brain.points.attributes)) g.setAttribute(name, attribute);
    return g;
  }, [brain]);
  // Created once; targets are blended into these values every frame.
  const [uniforms] = useState(() => makeUniforms(target));
  // R3F compares `args` by reference and rebuilds the material when it changes, so these must be stable.
  const materials = useMemo(() => {
    const make = (vertexShader: string, fragmentShader: string) =>
      [{ uniforms, vertexShader, fragmentShader }] as [THREE.ShaderMaterialParameters];
    return {
      body: make(BODY_VS, BODY_FS),
      point: make(POINT_VS, POINT_FS),
      link: make(LINK_VS, LINK_FS),
      tract: make(TRACT_VS, TRACT_FS),
      halo: make(HALO_VS, HALO_FS),
      spark: make(SPARK_VS, SPARK_FS),
      light: make(LIGHT_VS, LIGHT_FS),
    };
  }, [uniforms]);
  const group = useRef<THREE.Group>(null);
  const governor = useRef(new QualityGovernor());
  const frames = useRef({ intervals: [] as number[], adapt: [] as number[], lastStats: 0, lastAdapt: 0, last: 0 });
  const clock = useRef({ now: 0, nextOngoing: 0 });
  const pulses = useRef<Pulse[]>([]);
  const lastOnRoute = useRef<number[]>(ROUTES.map(() => -1));

  // What stays lit without any animation: the parts the current runs are using.
  const steady = useMemo(() => {
    const hubs = HUBS.map(() => 0.12);
    const routes = ROUTES.map(() => 0);
    for (const s of runs.flatMap((r) => ongoing(r, fixture))) {
      routes[s.route] = 0.7;
      for (const id of ROUTES[s.route] ?? []) hubs[hubIndex(id)] = 0.6;
    }
    if (selected) hubs[hubIndex(selected)] = 1;
    return { hubs, routes };
  }, [runs, fixture, selected]);

  useEffect(() => {
    view.redraw = invalidate;
    return () => {
      view.redraw = () => undefined;
    };
  }, [view, invalidate]);

  const launch = useRef((signals: readonly Signal[]) => {
    for (const s of signals) {
      const start = clock.current.now + s.hop * TRAVEL_S;
      if (start - (lastOnRoute.current[s.route] ?? -1) < MIN_GAP_S || pulses.current.length >= MAX_PULSES) continue;
      lastOnRoute.current[s.route] = start;
      pulses.current.push({ ...s, start, color: new THREE.Color(s.runId ? satelliteColor(s.runId) : "#ffffff") });
    }
  });

  useEffect(() => {
    if (settings.reducedMotion) {
      pulses.current = [];
      return;
    }
    return subscribe((e) => {
      if (!document.hidden) launch.current(signalsFor(e, fixture));
    });
  }, [subscribe, fixture, settings.reducedMotion]);

  // Reduced motion: render only when the state changes, with the target applied instantly.
  useEffect(() => {
    if (!settings.reducedMotion) return;
    applyTarget(uniforms, target, 1);
    uniforms.uGlow.value = [...steady.hubs];
    uniforms.uRoute.value = [...steady.routes];
    invalidate();
  }, [settings.reducedMotion, target, steady, uniforms, invalidate]);

  usePacedFrames(fps, settings.reducedMotion, invalidate, () => {
    frames.current.last = 0;
  });

  useFrame(({ camera, size, gl }, delta) => {
    const dt = Math.min(delta, 0.1);
    const now = performance.now();
    uniforms.uPixel.value = gl.getPixelRatio() * Math.min(2, size.height / 380);
    if (!settings.reducedMotion) {
      applyTarget(uniforms, target, 1 - Math.exp(-dt * 3));
      uniforms.uTime.value += dt * uniforms.uTimeScale.value;
      clock.current.now += dt;
      if (!view.held && now > view.resumeAt) {
        const home = compact ? HOME_VIEW_FIT : brainHome(frameAmount(fit, frame));
        // Idle rotation around home — soft spring so the sway still reads.
        view.yaw += (home.yaw - view.yaw) * dt * (compact || t > 0.5 ? 0.28 : 0.35);
        view.yaw += dt * uniforms.uTimeScale.value * 0.14 * Math.cos(uniforms.uTime.value * 0.3);
        view.pitch += (home.pitch - view.pitch) * dt * 0.45;
        view.pitch += dt * 0.035 * Math.sin(uniforms.uTime.value * 0.23);
        if (view.zoom > home.zoom) view.zoom += (home.zoom - view.zoom) * dt * (compact || t > 0.5 ? 2.8 : 0.4);
        else if (!(compact || t > 0.5)) view.zoom += (home.zoom - view.zoom) * dt * 0.15;
      }
      if (clock.current.now > clock.current.nextOngoing) {
        clock.current.nextOngoing = clock.current.now + ONGOING_EVERY_S;
        for (const r of runs) launch.current(ongoing(r, fixture));
      }
      const fade = Math.exp(-dt * 3.2);
      uniforms.uGlow.value = uniforms.uGlow.value.map((g, i) => Math.max(steady.hubs[i] ?? 0, g * fade));
      uniforms.uRoute.value = uniforms.uRoute.value.map((g, i) => Math.max(steady.routes[i] ?? 0, g * fade));
      drawPulses(pulses, clock.current.now, curves, sparks, uniforms);
    } else if (sparks.drawRange.count !== 0) {
      sparks.setDrawRange(0, 0);
    }
    if (group.current) {
      group.current.rotation.set(view.pitch, view.yaw, 0, "XYZ");
      group.current.scale.setScalar(view.zoom);
      group.current.updateMatrixWorld();
      if (labels) placeLabels(labels, group.current, camera, size, selected ?? null, view.zoom);
    }

    const f = frames.current;
    if (f.last > 0 && !settings.reducedMotion) {
      const interval = now - f.last;
      f.intervals.push(interval);
      f.adapt.push(interval);
    }
    f.last = now;
    if (now - f.lastAdapt > ADAPT_WINDOW_MS && f.adapt.length > 5) {
      const avg = f.adapt.reduce((a, b) => a + b, 0) / f.adapt.length;
      points.setDrawRange(0, Math.floor(brain.pointCount * governor.current.update(avg, 1000 / fps, maxQuality, now)));
      f.adapt = [];
      f.lastAdapt = now;
    }
    if (now - f.lastStats > STATS_WINDOW_MS) {
      const stats = summarizeFrames(f.intervals, Math.floor(brain.pointCount * governor.current.quality), governor.current.quality);
      if (stats) onStats?.(stats);
      f.intervals = [];
      f.lastStats = now;
    }
  });

  const glow = { transparent: true, depthWrite: false, blending: THREE.AdditiveBlending } as const;
  return (
    <group ref={group}>
      {/* `dispose={null}`: the brain is cached and outlives this scene. */}
      <mesh geometry={brain.body} dispose={null} renderOrder={0}>
        <shaderMaterial args={materials.body} />
      </mesh>
      <points geometry={points} renderOrder={1}>
        <shaderMaterial args={materials.point} {...glow} />
      </points>
      <lineSegments geometry={brain.links} dispose={null} renderOrder={2}>
        <shaderMaterial args={materials.link} {...glow} />
      </lineSegments>
      {!compact && (
        <points geometry={halo} renderOrder={3}>
          <shaderMaterial args={materials.halo} {...glow} />
        </points>
      )}
      <mesh geometry={tracts} renderOrder={4}>
        <shaderMaterial args={materials.tract} {...glow} depthTest={false} />
      </mesh>
      <points geometry={lights} renderOrder={4}>
        <shaderMaterial args={materials.light} {...glow} depthTest={false} />
      </points>
      <points geometry={sparks} frustumCulled={false} renderOrder={5}>
        <shaderMaterial args={materials.spark} {...glow} depthTest={false} />
      </points>
      {runs.map((r) => (
        <Satellite key={r.id} run={r} uniforms={uniforms} />
      ))}
    </group>
  );
}

/** One orbiting light per active run, in the colour its row and its pulses use. */
function Satellite({ run, uniforms }: { run: ActiveRun; uniforms: Uniforms }) {
  const ref = useRef<THREE.Mesh>(null);
  const seed = runSeed(run.id);
  const color = useMemo(() => new THREE.Color(satelliteColor(run.id)), [run.id]);
  const tilt = (seed - 0.5) * 0.9;
  const active = run.status !== "queued";
  useFrame(() => {
    const a = uniforms.uTime.value * (0.5 + seed * 0.3) + seed * Math.PI * 2;
    ref.current?.position.set(Math.cos(a) * 1.15, Math.sin(a) * 1.2 * Math.sin(tilt), Math.sin(a) * 1.25 * Math.cos(tilt));
  });
  return (
    <mesh ref={ref}>
      <sphereGeometry args={[active ? 0.032 : 0.022, 16, 16]} />
      <meshBasicMaterial color={color} transparent opacity={active ? 1 : 0.5} />
    </mesh>
  );
}

type Uniforms = ReturnType<typeof makeUniforms>;

function makeUniforms(t: VisualTarget) {
  return {
    uTime: { value: 0 },
    uPixel: { value: 1 },
    uTimeScale: { value: t.timeScale },
    uEnergy: { value: t.energy },
    uConverge: { value: t.converge },
    uPulse: { value: t.pulse },
    uBrightness: { value: t.brightness },
    uColorA: { value: new THREE.Color(...t.colorA) },
    uColorB: { value: new THREE.Color(...t.colorB) },
    uHot: { value: new THREE.Color(...t.hot) },
    uHub: { value: HUBS.map((h) => new THREE.Vector3(...h.at)) },
    uGlow: { value: HUBS.map(() => 0.12) },
    uRoute: { value: ROUTES.map(() => 0) },
  };
}

const tmp = new THREE.Color();

function applyTarget(u: Uniforms, t: VisualTarget, k: number): void {
  u.uTimeScale.value += (t.timeScale - u.uTimeScale.value) * k;
  u.uEnergy.value += (t.energy - u.uEnergy.value) * k;
  u.uConverge.value += (t.converge - u.uConverge.value) * k;
  u.uPulse.value += (t.pulse - u.uPulse.value) * k;
  u.uBrightness.value += (t.brightness - u.uBrightness.value) * k;
  u.uColorA.value.lerp(tmp.setRGB(...t.colorA), k);
  u.uColorB.value.lerp(tmp.setRGB(...t.colorB), k);
  u.uHot.value.lerp(tmp.setRGB(...t.hot), k);
}

function buildCurves(): THREE.QuadraticBezierCurve3[] {
  return ROUTES.map(([from, to], i) => {
    const a = new THREE.Vector3(...(HUBS[hubIndex(from)]?.at ?? [0, 0, 0]));
    const b = new THREE.Vector3(...(HUBS[hubIndex(to)]?.at ?? [0, 0, 0]));
    const bow = new THREE.Vector3(i % 2 === 0 ? 0.3 : -0.3, 0.1, 0);
    return new THREE.QuadraticBezierCurve3(a, a.clone().add(b).multiplyScalar(0.5).add(bow), b);
  });
}

/** Each route is a small bundle of fibres, tagged with its route number. */
function buildTracts(curves: readonly THREE.QuadraticBezierCurve3[]): THREE.BufferGeometry {
  const position: number[] = [];
  const route: number[] = [];
  curves.forEach((c, r) => {
    for (let k = 0; k < 4; k++) {
      const a = (k / 4) * Math.PI * 2 + r;
      const mid = c.v1.clone().add(new THREE.Vector3(Math.cos(a), Math.sin(a), Math.sin(a * 2)).multiplyScalar(k === 0 ? 0 : 0.09));
      const tube = new THREE.TubeGeometry(new THREE.QuadraticBezierCurve3(c.v0, mid, c.v2), 28, k === 0 ? 0.007 : 0.003, 5).toNonIndexed();
      for (const v of tube.getAttribute("position").array) position.push(v);
      for (let i = 0; i < tube.getAttribute("position").count; i++) route.push(r);
      tube.dispose();
    }
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  g.setAttribute("route", new THREE.Float32BufferAttribute(route, 1));
  return g;
}

/** Two thin broken rings around the brain. */
function buildHalo(): THREE.BufferGeometry {
  const position: number[] = [];
  const seed: number[] = [];
  for (let ring = 0; ring < 2; ring++) {
    for (let i = 0; i < 900; i++) {
      const a = (i / 900) * Math.PI * 2;
      if (Math.sin(a * 3 + ring * 2) > 0.55) continue;
      const r = 1.26 + ring * 0.07;
      const v = new THREE.Vector3(Math.cos(a) * r, 0, Math.sin(a) * r).applyAxisAngle(new THREE.Vector3(0, 0, 1), ring === 0 ? 0.16 : -0.1);
      position.push(v.x, v.y, v.z);
      seed.push(i / 900);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  g.setAttribute("seed", new THREE.Float32BufferAttribute(seed, 1));
  return g;
}

/** A soft light at each region, as bright as its activity. */
function buildLights(): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(HUBS.flatMap((h) => [...h.at]), 3));
  g.setAttribute("hub", new THREE.Float32BufferAttribute(HUBS.map((_, i) => i), 1));
  return g;
}

/** Pulses with their trails. */
function buildSparks(): THREE.BufferGeometry {
  const n = MAX_PULSES * TRAIL;
  const g = new THREE.BufferGeometry();
  for (const [name, items] of [["position", 3], ["tint", 3], ["power", 1]] as const) {
    g.setAttribute(name, new THREE.BufferAttribute(new Float32Array(n * items), items).setUsage(THREE.DynamicDrawUsage));
  }
  g.setDrawRange(0, 0);
  return g;
}

const spot = new THREE.Vector3();

function drawPulses(
  pulses: { current: Pulse[] },
  now: number,
  curves: readonly THREE.QuadraticBezierCurve3[],
  sparks: THREE.BufferGeometry,
  u: Uniforms,
): void {
  const position = sparks.getAttribute("position");
  const tint = sparks.getAttribute("tint");
  const power = sparks.getAttribute("power");
  let n = 0;
  pulses.current = pulses.current.filter((p) => {
    const t = (now - p.start) / TRAVEL_S;
    if (t < 0) return true;
    const ends = ROUTES[p.route];
    const curve = curves[p.route];
    if (!ends || !curve) return false;
    if (t >= 1) {
      u.uGlow.value[hubIndex(p.reverse ? ends[0] : ends[1])] = 1;
      return false;
    }
    u.uRoute.value[p.route] = 1;
    for (let k = 0; k < TRAIL; k++) {
      const at = t - k * 0.035;
      if (at < 0) break;
      curve.getPoint(p.reverse ? 1 - at : at, spot);
      position.setXYZ(n, spot.x, spot.y, spot.z);
      tint.setXYZ(n, p.color.r, p.color.g, p.color.b);
      power.setX(n, 1 - k / TRAIL);
      n++;
    }
    return true;
  });
  sparks.setDrawRange(0, n);
  position.needsUpdate = tint.needsUpdate = power.needsUpdate = true;
}

/**
 * Pins each hub to its fixed 3D region (no collision nudging).
 * Zoom scales the marker: far out = gold dots only; zoomed in = tags expand.
 */
function placeLabels(
  labels: ReadonlyMap<HubId, HTMLElement>,
  group: THREE.Group,
  camera: THREE.Camera,
  size: { width: number; height: number },
  locked: HubId | null,
  zoom: number,
): void {
  const scale = Math.min(1.35, Math.max(0.4, zoom));
  // Stay as gold dots until zoomed in; selection expands the tag but never freezes screen position.
  const showTags = zoom >= 1.08 || locked !== null;
  for (const h of HUBS) {
    const el = labels.get(h.id);
    if (!el) continue;
    delete el.dataset.lockX;
    delete el.dataset.lockY;
    // Always reproject from the hub's 3D pin so dots ride with the rotating brain.
    spot.set(...h.at).applyMatrix4(group.matrixWorld).project(camera);
    if (spot.z > 1) {
      el.style.visibility = "hidden";
      continue;
    }
    el.style.visibility = "visible";
    const x = (spot.x * 0.5 + 0.5) * size.width;
    const y = (0.5 - spot.y * 0.5) * size.height;
    el.dataset.zoomed = showTags || locked === h.id ? "in" : "out";
    el.style.setProperty("--hub-scale", scale.toFixed(3));
    el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%) scale(var(--hub-scale))`;
  }
}

const N = HUBS.length;
const COMMON = /* glsl */ `
  uniform float uTime; uniform float uPixel; uniform float uEnergy; uniform float uConverge; uniform float uPulse; uniform float uBrightness;
  uniform vec3 uColorA; uniform vec3 uColorB; uniform vec3 uHot;
  uniform vec3 uHub[${N}]; uniform float uGlow[${N}]; uniform float uRoute[${ROUTES.length}];
  // Light reaching p from the regions in use.
  float lit(vec3 p) {
    float g = 0.0;
    for (int i = 0; i < ${N}; i++) { vec3 d = p - uHub[i]; g += uGlow[i] * exp(-dot(d, d) * 5.0); }
    return min(g, 1.4);
  }
`;

const BODY_VS = /* glsl */ `
  attribute float crease;
  varying float vCrease; varying vec3 vN; varying vec3 vP; varying vec3 vView;
  void main() {
    vCrease = crease; vP = position; vN = normalMatrix * normal;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vView = -mv.xyz;
    gl_Position = projectionMatrix * mv;
  }
`;

const BODY_FS = /* glsl */ `
  ${COMMON}
  varying float vCrease; varying vec3 vN; varying vec3 vP; varying vec3 vView;
  void main() {
    vec3 n = normalize(vN);
    float facing = abs(dot(n, normalize(vView)));
    float rim = pow(1.0 - facing, 2.4);
    float top = 1.0 - vCrease;
    float key = max(dot(n, normalize(vec3(-0.45, 0.75, 0.6))), 0.0);
    // Light runs along the walls of each fold; the tops stay dark and glassy.
    float wall = smoothstep(0.02, 0.3, vCrease) * (1.0 - smoothstep(0.45, 0.95, vCrease));
    vec3 col = uColorA * (0.02 + top * (0.03 + 0.1 * key));
    col += mix(uColorA, uColorB, 0.45) * wall * (0.24 + 0.4 * key + 0.35 * rim);
    col += uColorB * rim * (0.25 + 0.5 * top);
    col *= 0.88 + 0.12 * sin(uTime * 1.6);
    float g = lit(vP);
    float light = 0.1 + 0.18 * top + 0.75 * wall + 0.5 * rim;
    col = mix(col, uHot * light, clamp(g, 0.0, 0.9)) + uHot * g * light * 0.7;
    col *= 0.93 + 0.07 * sin(vP.y * 150.0 - uTime * 3.0);
    gl_FragColor = vec4(col * uBrightness, 1.0);
  }
`;

const POINT_VS = /* glsl */ `
  ${COMMON}
  attribute float seed; attribute float crease;
  varying float vA; varying vec3 vC;
  void main() {
    float g = lit(position);
    float twinkle = 0.5 + 0.5 * sin(uTime * (1.0 + seed * 2.0) + seed * 40.0);
    float wave = uPulse * smoothstep(0.86, 1.0, fract(length(position - uHub[3]) * 0.8 - uTime * 0.5));
    vA = (0.3 + 0.35 * crease) * (0.35 + 0.65 * twinkle) + g * 0.7 + wave * 0.5;
    vC = mix(mix(uColorA, uColorB, 0.35 + 0.65 * seed), uHot, clamp(g, 0.0, 0.85));
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_PointSize = (0.9 + 1.5 * seed * seed + g * 1.1) * uPixel * (4.1 / -mv.z);
    gl_Position = projectionMatrix * mv;
  }
`;

const POINT_FS = /* glsl */ `
  ${COMMON}
  varying float vA; varying vec3 vC;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    gl_FragColor = vec4(vC, smoothstep(0.5, 0.1, d) * vA * uBrightness);
  }
`;

const LINK_VS = /* glsl */ `
  ${COMMON}
  attribute float phase;
  varying float vA; varying float vG;
  void main() {
    vG = lit(position);
    float spark = smoothstep(0.88, 1.0, fract(phase - uTime * 0.35));
    vA = 0.15 + vG * (0.25 + 0.9 * spark);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const LINK_FS = /* glsl */ `
  ${COMMON}
  varying float vA; varying float vG;
  void main() { gl_FragColor = vec4(mix(uColorB, uHot, clamp(vG, 0.0, 1.0)), vA * uBrightness); }
`;

const TRACT_VS = /* glsl */ `
  ${COMMON}
  attribute float route;
  varying float vA;
  void main() {
    vA = 0.09 + 0.6 * uRoute[int(route + 0.5)];
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const TRACT_FS = /* glsl */ `
  ${COMMON}
  varying float vA;
  void main() { gl_FragColor = vec4(uHot, vA * uBrightness); }
`;

const HALO_VS = /* glsl */ `
  ${COMMON}
  attribute float seed;
  varying float vA;
  void main() {
    vA = 0.14 + 0.5 * smoothstep(0.9, 1.0, fract(seed - uTime * 0.06));
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_PointSize = 1.5 * uPixel * (4.1 / -mv.z);
    gl_Position = projectionMatrix * mv;
  }
`;

const HALO_FS = /* glsl */ `
  ${COMMON}
  varying float vA;
  void main() { gl_FragColor = vec4(uColorB, smoothstep(0.5, 0.1, length(gl_PointCoord - 0.5)) * vA * uBrightness); }
`;

const SPARK_VS = /* glsl */ `
  ${COMMON}
  attribute vec3 tint; attribute float power;
  varying vec3 vTint; varying float vPower;
  void main() {
    vTint = tint; vPower = power;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_PointSize = (5.0 + 17.0 * power * power) * uPixel * (4.1 / -mv.z);
    gl_Position = projectionMatrix * mv;
  }
`;

const LIGHT_VS = /* glsl */ `
  ${COMMON}
  attribute float hub;
  varying float vG;
  void main() {
    vG = uGlow[int(hub + 0.5)];
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_PointSize = (34.0 + 44.0 * vG) * uPixel * (4.1 / -mv.z);
    gl_Position = projectionMatrix * mv;
  }
`;

const LIGHT_FS = /* glsl */ `
  ${COMMON}
  varying float vG;
  void main() {
    float d = max(0.0, 1.0 - length(gl_PointCoord - 0.5) * 2.0);
    gl_FragColor = vec4(uHot, d * d * vG * 0.55 * uBrightness);
  }
`;

const SPARK_FS = /* glsl */ `
  varying vec3 vTint; varying float vPower;
  void main() {
    float d = length(gl_PointCoord - 0.5) * 2.0;
    float core = smoothstep(0.3, 0.0, d);
    float a = (pow(max(0.0, 1.0 - d), 2.0) * 0.6 + core) * vPower;
    gl_FragColor = vec4(mix(vTint, vec3(1.0), core * 0.8), a);
  }
`;

export class CoreErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) {
      return <div className="core-fallback">3D view unavailable: WebGL could not start. Status is shown as text.</div>;
    }
    return this.props.children;
  }
}
