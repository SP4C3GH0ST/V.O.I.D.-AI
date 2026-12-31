import type { VoidBridge } from "../electron/bridge";

declare global {
  /** A background program, built from this file. */
  module "*?worker" {
    const made: new () => Worker;
    export default made;
  }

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
