import type { VoidBridge } from "../electron/bridge";

declare global {
  interface Window {
    void: VoidBridge;
  }
}

export {};
