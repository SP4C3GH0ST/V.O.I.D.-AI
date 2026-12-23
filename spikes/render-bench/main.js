// Phase 0 render benchmark: an original procedural particle core, measured frame time.
// window.voidBench.start(label, seconds) records frame intervals; results land in window.voidBench.results.
import * as THREE from "three";

const params = new URLSearchParams(location.search);
const PARTICLES = Number(params.get("particles") ?? 60000);
const FPS_CAP = Number(params.get("fps") ?? 0);

const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(55, innerWidth / innerHeight, 0.1, 100);
camera.position.set(0, 0, 6);

const positions = new Float32Array(PARTICLES * 3);
const seeds = new Float32Array(PARTICLES);
for (let i = 0; i < PARTICLES; i++) {
  const r = 1.2 + Math.pow(Math.random(), 2.5) * 1.6;
  const theta = Math.random() * Math.PI * 2;
  const phi = Math.acos(2 * Math.random() - 1);
  positions.set([r * Math.sin(phi) * Math.cos(theta), r * Math.sin(phi) * Math.sin(theta), r * Math.cos(phi)], i * 3);
  seeds[i] = Math.random();
}
const geometry = new THREE.BufferGeometry();
geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
geometry.setAttribute("seed", new THREE.BufferAttribute(seeds, 1));

const material = new THREE.ShaderMaterial({
  transparent: true,
  depthWrite: false,
  blending: THREE.AdditiveBlending,
  uniforms: { uTime: { value: 0 }, uPulse: { value: 0.5 } },
  vertexShader: /* glsl */ `
    uniform float uTime; uniform float uPulse; attribute float seed; varying float vGlow;
    void main() {
      vec3 p = position;
      float wave = sin(uTime * 1.3 + seed * 6.2831 + length(p) * 3.0);
      p *= 1.0 + 0.04 * wave * uPulse;
      float a = uTime * (0.08 + seed * 0.05);
      p.xz = mat2(cos(a), -sin(a), sin(a), cos(a)) * p.xz;
      vGlow = 0.5 + 0.5 * wave;
      vec4 mv = modelViewMatrix * vec4(p, 1.0);
      gl_PointSize = (1.5 + 2.5 * seed) * (6.0 / -mv.z);
      gl_Position = projectionMatrix * mv;
    }`,
  fragmentShader: /* glsl */ `
    varying float vGlow;
    void main() {
      float d = length(gl_PointCoord - 0.5);
      float alpha = smoothstep(0.5, 0.0, d) * (0.25 + 0.75 * vGlow);
      gl_FragColor = vec4(mix(vec3(0.05, 0.55, 0.8), vec3(0.5, 0.95, 1.0), vGlow), alpha);
    }`,
});
scene.add(new THREE.Points(geometry, material));

const core = new THREE.Mesh(
  new THREE.IcosahedronGeometry(0.9, 5),
  new THREE.MeshBasicMaterial({ color: 0x0b6f8f, wireframe: true, transparent: true, opacity: 0.35 }),
);
scene.add(core);

addEventListener("resize", () => {
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
});

const hud = document.getElementById("hud");
const bench = { results: {}, active: null };
window.voidBench = bench;
bench.start = (label, seconds = 20) => {
  bench.active = { label, seconds, until: performance.now() + seconds * 1000, frames: [] };
  return `recording ${label} for ${seconds}s`;
};

function summarize(frames, seconds) {
  const s = [...frames].sort((a, b) => a - b);
  const q = (p) => s[Math.min(s.length - 1, Math.floor(p * s.length))];
  const mean = s.reduce((a, b) => a + b, 0) / s.length;
  return {
    frames: s.length, mean_ms: +mean.toFixed(2), p50_ms: +q(0.5).toFixed(2), p95_ms: +q(0.95).toFixed(2),
    p99_ms: +q(0.99).toFixed(2), max_ms: +s[s.length - 1].toFixed(2), avg_fps: +(1000 / mean).toFixed(1),
    over_33ms: s.filter((f) => f > 33.4).length,
    frames_per_wall_second: +(s.length / seconds).toFixed(1),
  };
}

let last = performance.now();
let lastRender = 0;
renderer.setAnimationLoop((now) => {
  if (FPS_CAP && now - lastRender < 1000 / FPS_CAP - 1) return;
  lastRender = now;
  const dt = now - last;
  last = now;
  material.uniforms.uTime.value = now / 1000;
  core.rotation.y += 0.002;
  renderer.render(scene, camera);
  const b = bench.active;
  if (b) {
    b.frames.push(dt);
    if (now >= b.until) {
      bench.results[b.label] = summarize(b.frames.slice(5), b.seconds);
      bench.active = null;
    }
  }
  hud.textContent = `particles ${PARTICLES} | ${dt.toFixed(1)} ms | ${bench.active ? "recording " + bench.active.label : "idle"}`;
});

const gl = renderer.getContext();
const dbg = gl.getExtension("WEBGL_debug_renderer_info");
bench.gpu = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : "unknown";
