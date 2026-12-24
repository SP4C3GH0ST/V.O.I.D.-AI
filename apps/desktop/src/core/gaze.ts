/** How far away the face pretends to be from the screen, in CSS pixels. */
const DEPTH_PX = 900;
/** Eyes are level with this point of the tile, as a share of its height from the top. */
export const EYE_HEIGHT = 0.5;

/** Direction from the face to a point on the desktop, in radians to the right and up. */
export function anglesTo(point: { x: number; y: number }, face: { x: number; y: number }): readonly [number, number] {
  return [Math.atan2(point.x - face.x, DEPTH_PX), Math.atan2(face.y - point.y, DEPTH_PX)];
}

/**
 * Where the owner's pointer is, on any monitor. The main process reports only its position relative to this
 * window, and only while the face is showing.
 */
class Gaze {
  private point: { x: number; y: number } | null = null;
  private face: HTMLElement | null = null;

  /** Start following for the face drawn in `element`. Returns the function that stops. */
  follow(element: HTMLElement): () => void {
    this.face = element;
    const off = window.void.onPointer((p) => {
      this.point = p;
    });
    void window.void.watchPointer(true);
    return () => {
      off();
      if (this.face !== element) return;
      this.face = this.point = null;
      void window.void.watchPointer(false);
    };
  }

  angles(): readonly [number, number] {
    if (!this.point || !this.face) return [0, 0];
    const r = this.face.getBoundingClientRect();
    return anglesTo(this.point, { x: r.left + r.width / 2, y: r.top + r.height * EYE_HEIGHT });
  }
}

export const gaze = new Gaze();
