import type { CoreStatus } from "./state";

/** Where VOID Persona looks — never the mouse. Chat sits left of the 3D tile. */
export type LookFocus = "user" | "chat" | "aside" | "down";

const LOOK: Record<LookFocus, { x: number; y: number }> = {
  user: { x: 0, y: 0.02 },
  chat: { x: -0.34, y: 0.04 },
  aside: { x: 0.2, y: 0.08 },
  down: { x: 0.04, y: -0.14 },
};

/** Soft head/eye target for a living mesh that reads, explains, and faces the owner. */
export function attention(
  status: CoreStatus,
  t: number,
  mouthOpen: number,
): { x: number; y: number; focus: LookFocus } {
  const phase = Math.floor(t * 0.35);
  let focus: LookFocus;
  switch (status) {
    case "speaking": {
      // Mostly face the owner; glance at the chat while explaining, then return.
      const beat = (t * 0.22 + mouthOpen * 0.8) % 1;
      focus = beat > 0.72 && beat < 0.88 ? "chat" : beat > 0.92 ? "aside" : "user";
      break;
    }
    case "listening":
      // Hear from the conversation side, with small human checks back to the camera.
      focus = phase % 5 === 4 ? "user" : "chat";
      break;
    case "planning":
    case "executing":
      // Reading the stream / tools in chat.
      focus = phase % 7 === 0 ? "aside" : "chat";
      break;
    case "approval":
      focus = "user";
      break;
    case "error":
      focus = "down";
      break;
    case "stopped":
    case "disconnected":
      focus = "down";
      break;
    default: {
      // Idle life: drift between the owner and the chat.
      const idle = (t * 0.08) % 1;
      focus = idle < 0.45 ? "user" : idle < 0.75 ? "chat" : idle < 0.88 ? "aside" : "user";
      break;
    }
  }
  const base = LOOK[focus];
  // Micro-saccades so the gaze never freezes.
  const microX = 0.018 * Math.sin(t * 1.7 + phase) + 0.01 * Math.sin(t * 0.41);
  const microY = 0.012 * Math.sin(t * 1.3) + 0.008 * Math.cos(t * 0.67);
  return { x: base.x + microX, y: base.y + microY, focus };
}
