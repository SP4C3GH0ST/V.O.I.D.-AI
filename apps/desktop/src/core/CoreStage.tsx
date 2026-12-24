import { useState, type ReactNode } from "react";
import { motionReduced, usePrefersReducedMotion, type Appearance } from "../settings";
import type { VoidState } from "../useVoid";
import { recordFrames, setGpu } from "./frames";
import { NeuralCore, newBrainView, type BrainView } from "./NeuralCore";
import { PersonCore } from "./PersonCore";
import type { HubId } from "./routes";
import { STATUS_LABEL } from "./state";

interface Props {
  state: VoidState;
  appearance: Appearance;
  compact?: boolean;
  view?: BrainView;
  selected?: HubId | null;
  labels?: ReadonlyMap<HubId, HTMLElement>;
  children?: ReactNode;
}

export function CoreStage({ state, appearance, compact, view, selected, labels, children }: Props) {
  const [ownView] = useState(newBrainView);
  const systemReduced = usePrefersReducedMotion();
  const reduced = motionReduced(appearance, systemReduced);
  const core = state.core;
  const Display = appearance.display === "face" ? PersonCore : NeuralCore;
  return (
    <div
      className={`core-stage ${compact ? "compact" : ""}`}
      data-status={core.status}
      data-motion={appearance.enable3d ? (reduced ? "reduced" : "full") : "off"}
      data-display={appearance.display}
      data-testid="core-stage"
    >
      {appearance.enable3d ? (
        <Display
          status={core.status}
          runs={core.runs}
          fixture={state.caps?.runtime_is_fixture ?? false}
          subscribe={state.subscribe}
          view={view ?? ownView}
          selected={selected}
          labels={labels}
          compact={compact}
          settings={{
            palette: appearance.palette,
            intensity: appearance.intensity,
            fps: appearance.fps,
            reducedMotion: reduced,
            lowPower: appearance.lowPowerDuringRuns,
          }}
          onStats={(s) => recordFrames(compact ? "orb" : "main", core.status, s)}
          onRenderer={setGpu}
        />
      ) : (
        <div className="core-text" aria-hidden>
          <span className="core-text-dot" />
        </div>
      )}
      {children}
      <div className="core-caption" role="status" aria-live="polite">
        <span className="core-state">{STATUS_LABEL[core.status]}</span>
        {!compact && <span className="core-detail">{core.detail}</span>}
      </div>
    </div>
  );
}
