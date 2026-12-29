import { useEffect, useState, type ReactNode } from "react";
import { motionReduced, usePrefersReducedMotion, type Appearance } from "../settings";
import type { VoidState } from "../useVoid";
import { recordFrames, setGpu } from "./frames";
import { HOME_VIEW_FIT, NeuralCore, newBrainView, type BrainView } from "./NeuralCore";
import { PERSON_VIEW, PERSON_VIEW_FIT, PersonCore } from "./PersonCore";
import type { HubId } from "./routes";
import { STATUS_LABEL } from "./state";

interface Props {
  state: VoidState;
  appearance: Appearance;
  compact?: boolean;
  /** Ambient orb: full VOID Persona animation (same as main window), not the low-detail compact brain. */
  orb?: boolean;
  /** Small / unmaximized window — wider FOV so the subject fits. */
  fit?: boolean;
  /** 0 = maximized close-up, 1 = small fitted tile. */
  frame?: number;
  view?: BrainView;
  selected?: HubId | null;
  labels?: ReadonlyMap<HubId, HTMLElement>;
  children?: ReactNode;
}

export function CoreStage({ state, appearance, compact, orb, fit, frame, view, selected, labels, children }: Props) {
  const [ownView] = useState(newBrainView);
  const systemReduced = usePrefersReducedMotion();
  const reduced = motionReduced(appearance, systemReduced);
  const core = state.core;
  // Orb follows Settings: Brain or Persona, same as the main window.
  const face = appearance.display === "face";
  const Display = face ? PersonCore : NeuralCore;
  const framed = Boolean(fit || (compact && !orb));

  // Ambient orb: lock framing to the chosen Brain or Persona view.
  useEffect(() => {
    if (!orb) return;
    Object.assign(ownView, face ? PERSON_VIEW : HOME_VIEW_FIT);
    ownView.resumeAt = 0;
    ownView.redraw();
  }, [orb, face, ownView]);

  // Compact brain tile (not orb) — snap to zoomed-out framing when Brain / Persona switches.
  useEffect(() => {
    if (!compact || orb) return;
    Object.assign(ownView, face ? PERSON_VIEW_FIT : HOME_VIEW_FIT);
    ownView.resumeAt = 0;
    ownView.redraw();
  }, [compact, orb, face, ownView]);

  return (
    <div
      className={`core-stage ${compact || orb ? "compact" : ""} ${framed ? "fit" : ""} ${orb ? "orb" : ""}`}
      data-status={core.status}
      data-motion={appearance.enable3d ? (reduced ? "reduced" : "full") : "off"}
      data-display={face ? "face" : appearance.display}
      data-testid="core-stage"
    >
      {appearance.enable3d || orb ? (
        <Display
          key={face ? "face" : "brain"}
          status={core.status}
          runs={core.runs}
          fixture={state.caps?.runtime_is_fixture ?? false}
          subscribe={state.subscribe}
          view={view ?? ownView}
          selected={selected}
          labels={labels}
          compact={false}
          fit={orb ? false : framed}
          frame={orb ? 0 : frame}
          settings={{
            palette: appearance.palette,
            intensity: appearance.intensity,
            fps: appearance.fps,
            reducedMotion: reduced,
            lowPower: appearance.lowPowerDuringRuns,
          }}
          onStats={(s) => recordFrames(orb || compact ? "orb" : "main", core.status, s)}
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
        {!compact && !fit && !orb && <span className="core-detail">{core.detail}</span>}
      </div>
    </div>
  );
}
