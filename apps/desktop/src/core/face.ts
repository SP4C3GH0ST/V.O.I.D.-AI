import * as THREE from "three";

const TOP = 1.12;
const CHIN = -0.98;
const BOTTOM = -1.65;

/** A soft bump centred on (cx, cy). */
function bump(x: number, y: number, cx: number, cy: number, sx: number, sy: number): number {
  return Math.exp(-(((x - cx) / sx) ** 2) - ((y - cy) / sy) ** 2);
}

function smooth(a: number, b: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

/** Half-width and front and back depth of the head at a height, from crown to neck. */
function outline(y: number): { width: number; front: number; back: number } {
  const crown = Math.sqrt(Math.max(0, 1 - Math.max(0, (y - 0.25) / (TOP - 0.25)) ** 2.3));
  const jaw = 1 - 0.2 * smooth(0.1, -0.5, y) - 0.27 * smooth(-0.42, CHIN, y);
  const neck = smooth(CHIN + 0.13, CHIN - 0.05, y);
  const mix = (a: number, b: number) => a + (b - a) * neck;
  return {
    width: mix(0.76 * crown * jaw, 0.36 + 0.25 * smooth(-1.3, BOTTOM, y)),
    front: mix(0.76 * crown * (1 - 0.07 * smooth(0, -0.9, y)), 0.2 + 0.1 * smooth(-1.3, BOTTOM, y)),
    back: mix(0.88 * crown * (1 - 0.3 * smooth(0, -0.8, y)), 0.46),
  };
}

/** How far the features stand out from the plain shape of the head, seen from the front. */
function relief(x: number, y: number): number {
  const side = Math.abs(x);
  const along = smooth(0.24, -0.16, y);
  const bridge = Math.exp(-((x / (0.05 + 0.035 * along)) ** 2)) * smooth(0.36, 0.16, y) * smooth(-0.27, -0.18, y);
  return (
    bridge * (0.05 + 0.15 * along) +
    0.05 * bump(side, y, 0.075, -0.19, 0.045, 0.045) +
    0.055 * bump(side, y, 0.25, 0.3, 0.22, 0.08) -
    0.12 * bump(side, y, 0.25, 0.13, 0.15, 0.1) +
    0.075 * bump(side, y, 0.285, 0.125, 0.105, 0.075) +
    0.05 * bump(side, y, 0.44, -0.08, 0.16, 0.13) -
    0.045 * bump(side, y, 0.42, -0.42, 0.13, 0.2) +
    0.05 * bump(x, y, 0, -0.43, 0.22, 0.12) +
    0.03 * bump(x, y, 0, -0.395, 0.15, 0.028) +
    0.035 * bump(x, y, 0, -0.475, 0.13, 0.035) -
    0.035 * bump(x, y, 0, -0.565, 0.17, 0.04) +
    0.07 * bump(x, y, 0, -0.76, 0.16, 0.12) -
    0.012 * bump(x, y, 0, -0.32, 0.018, 0.04)
  );
}

/** V.O.I.D.'s head, shaped by the formulas above. Denser at the front, where the features are. */
export function buildHead(compact: boolean): THREE.BufferGeometry {
  const rows = compact ? 130 : 230;
  const columns = compact ? 128 : 240;
  const position: number[] = [];
  const seed: number[] = [];
  const index: number[] = [];
  let random = 7;
  for (let r = 0; r <= rows; r++) {
    // Rows bunch together at the crown so that it stays round.
    const v = r / rows;
    const y = TOP - (TOP - BOTTOM) * (v < 0.1 ? (v * v) / 0.2 : v - 0.05) / 0.95;
    const o = outline(y);
    for (let c = 0; c <= columns; c++) {
      const s = (c / columns) * 2 - 1;
      const angle = Math.PI * (0.55 * s + 0.45 * s ** 3);
      const x = Math.sin(angle) * o.width;
      const cos = Math.cos(angle);
      // Slightly squared, so the face has a front plane.
      const z = cos > 0 ? cos ** 0.85 * o.front : cos * o.back;
      const ear = 0.07 * bump(z, y, -0.06, 0.02, 0.09, 0.2) * Math.sign(x) * smooth(0.5, 0.7, Math.abs(x));
      // The jaw line curves up from the chin towards the ears.
      const lift = 0.24 * Math.min(1, (x / 0.4) ** 2) * bump(0, y, 0, CHIN + 0.02, 1, 0.2) * smooth(-0.2, 0.3, cos);
      position.push(x + ear, y + lift, z + (cos > 0 ? relief(x, y) * smooth(0, 0.35, cos) : 0));
      random = (random * 16807) % 2147483647;
      seed.push(random / 2147483647);
    }
  }
  const across = columns + 1;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < columns; c++) {
      const a = r * across + c;
      index.push(a, a + across, a + 1, a + 1, a + across, a + across + 1);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  g.setAttribute("seed", new THREE.Float32BufferAttribute(seed, 1));
  g.setIndex(index);
  g.computeVertexNormals();
  return g;
}
