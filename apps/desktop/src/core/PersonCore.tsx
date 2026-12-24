import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { shapeWeights, type Mood } from "./expression";
import { gaze } from "./gaze";
import { MouthTrack, REST } from "./mouth";
import { CoreErrorBoundary, type CoreProps } from "./NeuralCore";
import { usePacedFrames } from "./pacing";
import { makePerson, type Person } from "./person";
import type { CoreStatus } from "./state";
import { summarizeFrames, visualTarget } from "./visual";

export const PERSON_VIEW = { yaw: 0, pitch: 0, zoom: 1 } as const;

const STATS_WINDOW_MS = 10_000;
const KEY = new THREE.Vector3(-1.5, 1.9, 3.2);
const RIM_A = new THREE.Vector3(2.3, 1.2, -3);
const RIM_B = new THREE.Vector3(-2.4, 0.9, -2.9);
const { clamp } = THREE.MathUtils;

/** V.O.I.D. as a person: a head from scanned human anatomy whose mouth follows the speech being played. */
export function PersonCore(props: CoreProps) {
  return (
    <CoreErrorBoundary>
      <Canvas
        className="core-canvas"
        frameloop="demand"
        shadows="percentage"
        dpr={props.compact ? [1, 1.5] : [1, 2]}
        camera={{ position: [0, 0.4, 6.1], fov: 23.5 }}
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
  /** How much it moves by itself. */
  alive: number;
  light: number;
}

function pose(status: CoreStatus): Pose {
  switch (status) {
    case "listening":
      return { lids: 0, brow: 0.45, smile: 0.12, squint: 0, alive: 1, light: 1 };
    case "speaking":
      return { lids: 0, brow: 0.12, smile: 0.1, squint: 0.05, alive: 1.2, light: 1 };
    case "planning":
    case "executing":
      return { lids: 0.05, brow: -0.35, smile: 0, squint: 0.2, alive: 0.8, light: 0.95 };
    case "approval":
      return { lids: 0, brow: 0.8, smile: 0.05, squint: 0, alive: 0.7, light: 1 };
    case "error":
      return { lids: 0.12, brow: -0.7, smile: 0, squint: 0.15, alive: 0.6, light: 0.8 };
    case "stopped":
    case "disconnected":
      return { lids: 1, brow: 0, smile: 0, squint: 0, alive: 0, light: 0.42 };
    default:
      return { lids: 0.02, brow: 0, smile: 0.12, squint: 0, alive: 1, light: 0.95 };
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

function Scene({ status, settings, subscribe, view, compact = false, onStats }: CoreProps) {
  const { invalidate, gl, scene } = useThree();
  const person = usePerson(compact);
  const lights = { key: useRef<THREE.DirectionalLight>(null), a: useRef<THREE.DirectionalLight>(null), b: useRef<THREE.DirectionalLight>(null) };
  const colors = useMemo(() => {
    const t = visualTarget(status, settings.palette, 1);
    return { cool: new THREE.Color(...t.hot), warm: new THREE.Color(...t.colorB) };
  }, [status, settings.palette]);
  const [mouth] = useState(() => new MouthTrack());
  const [now] = useState(() => ({
    mouth: { ...REST },
    mood: { brow: 0, smile: 0, squint: 0 },
    lids: 0,
    light: 0,
    eye: { x: 0, y: 0 },
    head: { x: 0, y: 0 },
    dart: { x: 0, y: 0, next: 0 },
    blinkAt: 2,
    beat: 0,
  }));
  const frames = useRef({ intervals: [] as number[], last: 0, lastStats: 0 });

  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const map = pmrem.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = map.texture;
    return () => {
      scene.environment = null;
      map.dispose();
      pmrem.dispose();
    };
  }, [gl, scene]);

  useEffect(() => {
    view.redraw = invalidate;
    return () => {
      view.redraw = () => undefined;
    };
  }, [view, invalidate]);

  useEffect(() => subscribe((e) => mouth.accept(e)), [subscribe, mouth]);
  useEffect(() => (compact ? undefined : gaze.follow(gl.domElement)), [gl, compact]);
  useEffect(() => invalidate(), [person, colors, settings.intensity, invalidate]);
  // Lips need every frame.
  usePacedFrames(status === "speaking" ? 60 : settings.fps, settings.reducedMotion, invalidate, () => {
    frames.current.last = 0;
  });

  useFrame(({ camera }, delta) => {
    if (!person) return;
    const dt = Math.min(delta, 0.1);
    const ms = performance.now();
    const t = ms / 1000;
    const still = settings.reducedMotion;
    const p = pose(status);
    const life = still ? 0 : p.alive;
    const ease = (rate: number) => (still ? 1 : 1 - Math.exp(-dt * rate));

    const shape = still ? REST : mouth.shapeAt(Date.now());
    for (const k of ["open", "wide", "closed", "teeth"] as const) now.mouth[k] += (shape[k] - now.mouth[k]) * ease(k === "closed" ? 45 : 28);
    // Brows and head stress what is being said.
    now.beat += (shape.open - now.beat) * ease(4);
    now.mood.brow += (p.brow + life * 0.35 * now.beat * Math.sin(t * 1.7) - now.mood.brow) * ease(5);
    now.mood.smile += (p.smile - now.mood.smile) * ease(3);
    now.mood.squint += (p.squint - now.mood.squint) * ease(5);
    now.lids += (p.lids - now.lids) * ease(5);
    now.light += (p.light * (0.55 + 0.45 * settings.intensity) - now.light) * ease(4);

    // Eyes go to the pointer first; the head follows part of the way.
    const [x, y] = life === 0 ? [0, 0] : gaze.angles();
    if (life > 0 && t > now.dart.next) {
      now.dart = { x: (Math.random() - 0.5) * 0.045, y: (Math.random() - 0.5) * 0.03, next: t + 0.5 + Math.random() * 2 };
    }
    const headX = x * 0.5 + life * (0.03 * Math.sin(t * 0.41) + 0.015 * Math.sin(t * 1.13));
    const headY = y * 0.42 + life * (0.018 * Math.sin(t * 0.53) - 0.05 * now.beat * Math.sin(t * 2.3));
    now.head.x += (headX - now.head.x) * ease(3.5);
    now.head.y += (headY - now.head.y) * ease(3.5);
    now.eye.x += (clamp(x - now.head.x - view.yaw + now.dart.x * life, -0.5, 0.5) - now.eye.x) * ease(22);
    now.eye.y += (clamp(y - now.head.y + view.pitch + now.dart.y * life, -0.36, 0.32) - now.eye.y) * ease(22);
    for (const eye of person.eyes) eye.rotation.set(-now.eye.y, now.eye.x, 0, "YXZ");

    if (life > 0 && t > now.blinkAt + 0.2) now.blinkAt = t + (Math.random() < 0.15 ? 0.12 : 1.8 + Math.random() * 3.6);
    const since = t - now.blinkAt;
    const blink = life === 0 || since < 0 ? 0 : since < 0.07 ? since / 0.07 : Math.max(0, 1 - (since - 0.07) / 0.13);
    person.setShapes(shapeWeights(now.mouth, now.mood, Math.max(now.lids, blink), now.eye.y, now.eye.x));

    if (!still && !view.held && ms > view.resumeAt) {
      view.yaw += (PERSON_VIEW.yaw - view.yaw) * dt;
      view.pitch += (PERSON_VIEW.pitch - view.pitch) * dt;
    }
    person.group.rotation.set(view.pitch - now.head.y, view.yaw + now.head.x, life * 0.02 * Math.sin(t * 0.37), "YXZ");
    person.group.scale.setScalar(view.zoom);
    person.group.position.y = 0.4 - 0.4 * view.zoom + life * 0.004 * Math.sin(t * 1.5);

    const l = person.light;
    for (const [u, from] of [[l.uKey, KEY], [l.uRimA, RIM_A], [l.uRimB, RIM_B]] as const) {
      u.value.copy(from).transformDirection(camera.matrixWorldInverse);
    }
    l.uRimAColor.value.lerp(colors.cool, ease(4));
    l.uRimBColor.value.lerp(colors.warm, ease(4));
    l.uLight.value = now.light;
    person.glow.value.copy(l.uRimAColor.value).multiplyScalar(0.1 * now.light);
    if (lights.key.current) lights.key.current.intensity = 3.1 * now.light;
    for (const [light, color, power] of [[lights.a.current, l.uRimAColor.value, 3.2], [lights.b.current, l.uRimBColor.value, 2.4]] as const) {
      light?.color.copy(color);
      if (light) light.intensity = power * now.light;
    }
    scene.environmentIntensity = 0.3 * now.light;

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
      <directionalLight
        ref={lights.key}
        position={KEY}
        color="#fff0e2"
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0006}
        shadow-normalBias={0.012}
        shadow-radius={5}
      >
        <orthographicCamera attach="shadow-camera" args={[-1.6, 1.6, 1.6, -1.6, 1, 7]} />
      </directionalLight>
      <directionalLight ref={lights.a} position={RIM_A} castShadow shadow-mapSize={[1024, 1024]} shadow-bias={-0.001} shadow-normalBias={0.02} shadow-radius={4}>
        <orthographicCamera attach="shadow-camera" args={[-1.6, 1.6, 1.6, -1.6, 1, 7]} />
      </directionalLight>
      <directionalLight ref={lights.b} position={RIM_B} castShadow shadow-mapSize={[1024, 1024]} shadow-bias={-0.001} shadow-normalBias={0.02} shadow-radius={4}>
        <orthographicCamera attach="shadow-camera" args={[-1.6, 1.6, 1.6, -1.6, 1, 7]} />
      </directionalLight>
      {person && <primitive object={person.group} dispose={null} />}
    </>
  );
}
