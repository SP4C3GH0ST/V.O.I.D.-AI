import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { attention } from "./attention";
import { shapeWeights, type Mood } from "./expression";
import { MouthTrack, REST } from "./mouth";
import { CoreErrorBoundary, frameAmount, lerp, type CoreProps } from "./NeuralCore";
import { usePacedFrames } from "./pacing";
import { makePerson, type Person } from "./person";
import type { CoreStatus } from "./state";
import { PALETTE_HEX, summarizeFrames, visualTarget } from "./visual";

/** Large tile — closer, still the whole head and shoulders. */
export const PERSON_VIEW = { yaw: 0, pitch: 0, zoom: 1.02 } as const;
/** Small tile — whole persona fits with a little margin. */
export const PERSON_VIEW_FIT = { yaw: 0, pitch: 0.02, zoom: 0.74 } as const;

const STATS_WINDOW_MS = 10_000;
const KEY = new THREE.Vector3(-1.2, 1.6, 3.4);
const RIM_A = new THREE.Vector3(2.4, 1.0, -2.6);
const RIM_B = new THREE.Vector3(-2.2, 0.6, -2.8);
const { clamp } = THREE.MathUtils;

/** VOID Persona: pure gold wire mesh (no shaded skin), lipsync + lids + gaze. */
export function PersonCore(props: CoreProps) {
  const t = props.compact ? 1 : frameAmount(props.fit, props.frame);
  return (
    <CoreErrorBoundary>
      <Canvas
        className="core-canvas"
        frameloop="demand"
        dpr={[1, 2]}
        camera={{ position: [0, 0.32, lerp(6.15, 7.15, t)], fov: lerp(25, 34, t) }}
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

interface Pose extends Mood {
  lids: number;
  alive: number;
  light: number;
  lean: number;
}

function pose(status: CoreStatus): Pose {
  switch (status) {
    case "listening":
      return { lids: 0, brow: 0.5, smile: 0.1, squint: 0.04, alive: 1.15, light: 1, lean: -0.04 };
    case "speaking":
      return { lids: 0, brow: 0.18, smile: 0.16, squint: 0.05, alive: 1.3, light: 1.08, lean: 0 };
    case "planning":
    case "executing":
      return { lids: 0.04, brow: -0.3, smile: 0.02, squint: 0.2, alive: 0.9, light: 1, lean: -0.05 };
    case "approval":
      return { lids: 0, brow: 0.72, smile: 0.14, squint: 0, alive: 0.85, light: 1.05, lean: 0.02 };
    case "error":
      return { lids: 0.1, brow: -0.72, smile: 0, squint: 0.18, alive: 0.55, light: 0.75, lean: 0.02 };
    case "stopped":
    case "disconnected":
      return { lids: 0.9, brow: -0.12, smile: 0, squint: 0, alive: 0.12, light: 0.4, lean: 0 };
    default:
      return { lids: 0.02, brow: 0.08, smile: 0.14, squint: 0.02, alive: 1, light: 0.95, lean: 0 };
  }
}

function usePerson(compact: boolean): Person | null {
  const [person, setPerson] = useState<Person | null>(null);
  useEffect(() => {
    let made: Person | null = null;
    let gone = false;
    void import("./head.bin?inline").then(({ default: uri }) => {
      if (gone) return;
      const bytes = Uint8Array.from(atob(uri.slice(uri.indexOf(",") + 1)), (c) => c.charCodeAt(0));
      made = makePerson(bytes.buffer, compact);
      setPerson(made);
    });
    return () => {
      gone = true;
      made?.dispose();
    };
  }, [compact]);
  return person;
}

function Scene({ status, settings, subscribe, view, compact = false, fit = false, frame, onStats }: CoreProps) {
  const { invalidate, scene, camera } = useThree();
  const frameT = compact ? 1 : frameAmount(fit, frame);
  useEffect(() => {
    camera.position.set(0, 0.32, lerp(6.15, 7.15, frameT));
    if ("fov" in camera) {
      (camera as THREE.PerspectiveCamera).fov = lerp(25, 34, frameT);
      (camera as THREE.PerspectiveCamera).updateProjectionMatrix();
    }
    invalidate();
  }, [camera, frameT, invalidate]);
  const person = usePerson(compact);
  const lightDir = useMemo(() => new THREE.Vector3(), []);
  const lights = {
    key: useRef<THREE.DirectionalLight>(null),
    a: useRef<THREE.DirectionalLight>(null),
    b: useRef<THREE.DirectionalLight>(null),
  };
  const colors = useMemo(() => {
    const t = visualTarget(status, settings.palette, 1);
    const hex = PALETTE_HEX[settings.palette];
    return {
      cool: new THREE.Color(...t.hot),
      warm: new THREE.Color(hex.accent),
      accent: hex.accent,
      deep: hex.deep,
      bright: hex.bright,
    };
  }, [status, settings.palette]);
  const [mouth] = useState(() => new MouthTrack());
  const [now] = useState(() => ({
    mouth: { ...REST },
    mood: { brow: 0, smile: 0, squint: 0 },
    lids: 0,
    light: 0,
    eye: { x: 0, y: 0 },
    head: { x: 0, y: 0, z: 0 },
    dart: { x: 0, y: 0, next: 0 },
    blinkAt: 2,
    beat: 0,
    lean: 0,
  }));
  const frames = useRef({ intervals: [] as number[], last: 0, lastStats: 0 });

  useEffect(() => {
    view.redraw = invalidate;
    return () => {
      view.redraw = () => undefined;
    };
  }, [view, invalidate]);

  useEffect(() => subscribe((e) => mouth.accept(e)), [subscribe, mouth]);
  useEffect(() => {
    if (!person) return;
    person.wireMat.uniforms.uAccent?.value.set(colors.accent);
    person.wireMat.uniforms.uDeep?.value.set(colors.deep);
    person.wireMat.uniforms.uBright?.value.set(colors.bright);
    person.clothMat.uniforms.uAccent?.value.set(colors.accent);
    person.clothMat.uniforms.uDeep?.value.set(colors.deep);
    person.clothMat.uniforms.uBright?.value.set(colors.bright);
    person.glow.value.set(colors.accent);
    person.eyeMat.color.set(colors.accent);
    invalidate();
  }, [person, colors, settings.intensity, invalidate]);
  usePacedFrames(status === "speaking" ? 60 : settings.fps, settings.reducedMotion, invalidate, () => {
    frames.current.last = 0;
  });

  useFrame((_state, delta) => {
    if (!person) return;
    const dt = Math.min(delta, 0.1);
    const ms = performance.now();
    const t = ms / 1000;
    const still = settings.reducedMotion;
    const p = pose(status);
    const life = still ? 0 : p.alive;
    const ease = (rate: number) => (still ? 1 : 1 - Math.exp(-dt * rate));

    const shape = still ? REST : mouth.shapeAt(Date.now());
    for (const k of ["open", "wide", "closed", "teeth"] as const) {
      now.mouth[k] += (shape[k] - now.mouth[k]) * ease(k === "closed" ? 45 : 28);
    }
    now.beat += (shape.open - now.beat) * ease(5);
    const talkLift = life * (0.25 + 0.55 * now.beat);
    now.mood.brow += (p.brow + talkLift * 0.4 * Math.sin(t * 2.1) - now.mood.brow) * ease(5);
    now.mood.smile += (p.smile + life * 0.08 * now.beat - now.mood.smile) * ease(3.2);
    now.mood.squint += (p.squint + (status === "speaking" ? 0.05 * now.beat : 0) - now.mood.squint) * ease(5);
    now.lids += (p.lids - now.lids) * ease(5);
    now.light += (p.light * (0.55 + 0.45 * settings.intensity) - now.light) * ease(4);
    now.lean += (p.lean - now.lean) * ease(2.2);

    const look = life === 0 ? { x: 0, y: -0.08, focus: "down" as const } : attention(status, t, now.mouth.open);
    if (life > 0 && t > now.dart.next) {
      now.dart = {
        x: (Math.random() - 0.5) * 0.04,
        y: (Math.random() - 0.5) * 0.028,
        next: t + 0.6 + Math.random() * 2.4,
      };
    }
    const breath = life * (0.012 * Math.sin(t * 0.9) + 0.006 * Math.sin(t * 1.7));
    const nod = status === "speaking" ? life * 0.03 * now.beat * Math.sin(t * 2.6) : life * 0.01 * Math.sin(t * 0.55);
    const headX = look.x * 0.72 + life * 0.02 * Math.sin(t * 0.37) + now.lean;
    const headY = look.y * 0.65 + breath + nod;
    now.head.x += (headX - now.head.x) * ease(2.8);
    now.head.y += (headY - now.head.y) * ease(2.8);
    now.head.z += (life * 0.015 * Math.sin(t * 0.29) - now.head.z) * ease(2);
    now.eye.x += (clamp(look.x - now.head.x * 0.55 + now.dart.x * life, -0.48, 0.48) - now.eye.x) * ease(14);
    now.eye.y += (clamp(look.y - now.head.y * 0.5 + now.dart.y * life, -0.34, 0.3) - now.eye.y) * ease(14);
    for (const eye of person.eyes) eye.rotation.set(-now.eye.y, now.eye.x, 0, "YXZ");

    if (life > 0 && t > now.blinkAt + 0.2) {
      const faster = status === "speaking" || status === "listening";
      now.blinkAt = t + (Math.random() < 0.12 ? 0.14 : faster ? 1.4 + Math.random() * 2.8 : 2.2 + Math.random() * 4);
    }
    const since = t - now.blinkAt;
    const blink = life === 0 || since < 0 ? 0 : since < 0.07 ? since / 0.07 : Math.max(0, 1 - (since - 0.07) / 0.13);
    const lidClosed = Math.max(now.lids, blink);
    person.setShapes(shapeWeights(now.mouth, now.mood, lidClosed, now.eye.y, now.eye.x));
    person.setLids(lidClosed);

    const settle = compact || frameT > 0.5 ? 4.2 : 2.4;
    const home = compact
      ? PERSON_VIEW_FIT
      : {
          yaw: lerp(PERSON_VIEW.yaw, PERSON_VIEW_FIT.yaw, frameT),
          pitch: lerp(PERSON_VIEW.pitch, PERSON_VIEW_FIT.pitch, frameT),
          zoom: lerp(PERSON_VIEW.zoom, PERSON_VIEW_FIT.zoom, frameT),
        };
    if (!still && !view.held && ms > view.resumeAt) {
      const k = 1 - Math.exp(-dt * settle);
      view.yaw += (home.yaw - view.yaw) * k;
      view.pitch += (home.pitch - view.pitch) * k;
      if (view.zoom > home.zoom) view.zoom += (home.zoom - view.zoom) * k;
      else if (!compact && frameT < 0.5) view.zoom += (home.zoom - view.zoom) * k * 0.35;
    }
    person.group.rotation.set(view.pitch - now.head.y, view.yaw + now.head.x, now.head.z, "YXZ");
    person.group.scale.setScalar(view.zoom);
    person.group.position.y = 0.4 - 0.4 * view.zoom + life * 0.004 * Math.sin(t * 1.5);

    const l = person.light;
    // View-space light dirs (match normalMatrix) so shade sculpts features as the head turns.
    const toView = (from: THREE.Vector3, into: THREE.Vector3) => {
      lightDir.copy(from).normalize().transformDirection(camera.matrixWorldInverse);
      into.copy(lightDir);
    };
    toView(KEY, l.uKey.value);
    toView(RIM_A, l.uRimA.value);
    toView(RIM_B, l.uRimB.value);
    l.uRimAColor.value.lerp(colors.cool, ease(4));
    l.uRimBColor.value.lerp(colors.warm, ease(4));
    l.uLight.value = now.light;
    person.glow.value.set(colors.accent);
    person.eyeMat.color.set(colors.accent);
    person.eyeMat.opacity = 0.85 + 0.1 * now.light;
    if (lights.key.current) lights.key.current.intensity = 0.35 * now.light;
    for (const [light, color, power] of [
      [lights.a.current, l.uRimAColor.value, 0.22],
      [lights.b.current, l.uRimBColor.value, 0.28],
    ] as const) {
      light?.color.copy(color);
      if (light) light.intensity = power * now.light;
    }
    scene.environmentIntensity = 0;

    const f = frames.current;
    if (f.last > 0 && !still) f.intervals.push(ms - f.last);
    f.last = ms;
    if (ms - f.lastStats > STATS_WINDOW_MS) {
      const stats = summarizeFrames(f.intervals, person.vertices, 1);
      if (stats) onStats?.(stats);
      f.intervals = [];
      f.lastStats = ms;
    }
  });

  return (
    <>
      <ambientLight intensity={0.28} color="#12141a" />
      <directionalLight ref={lights.key} position={KEY} color="#f0ebe0" />
      <directionalLight ref={lights.a} position={RIM_A} color="#6a8098" />
      <directionalLight ref={lights.b} position={RIM_B} color={colors.accent} />
      {person && <primitive object={person.group} dispose={null} />}
    </>
  );
}
