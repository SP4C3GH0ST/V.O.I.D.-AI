import type { VoidBridge } from "../electron/bridge";

declare global {
  /** A file as a base64 data: URI. */
  module "*.bin?inline" {
    const uri: string;
    export default uri;
  }

  interface Window {
    void: VoidBridge;
  }
}

export {};
