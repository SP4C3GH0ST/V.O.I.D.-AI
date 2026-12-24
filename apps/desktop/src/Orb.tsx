import { useEffect } from "react";
import { CoreStage } from "./core/CoreStage";
import { useAppearance } from "./settings";
import { useVoid } from "./useVoid";

/** The ambient orb window: the core and its state only. Drag anywhere to move it. */
export function Orb() {
  const state = useVoid();
  const [appearance] = useAppearance();
  useEffect(() => {
    document.documentElement.dataset.palette = appearance.palette;
  }, [appearance.palette]);
  return (
    <div className="orb-shell" data-status={state.core.status}>
      <CoreStage state={state} appearance={appearance} compact />
      <div className="orb-controls">
        <button className="orb-btn" onClick={() => void window.void.showMain()} title="Open V.O.I.D.">
          Open
        </button>
        <button className="orb-btn" onClick={() => void window.void.setOrb(false)} title="Hide the ambient orb">
          Hide
        </button>
      </div>
    </div>
  );
}
