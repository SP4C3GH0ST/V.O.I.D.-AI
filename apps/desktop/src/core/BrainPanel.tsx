import { BrainCircuit, RotateCcw, Square, UserRound, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import type { Appearance } from "../settings";
import type { VoidState } from "../useVoid";
import { CoreStage } from "./CoreStage";
import { HOME_VIEW, HOME_VIEW_FIT, lerp, newBrainView } from "./NeuralCore";
import { PERSON_VIEW, PERSON_VIEW_FIT } from "./PersonCore";
import { elapsed, HUBS, hubStates, type HubId } from "./routes";
import { satelliteColor } from "./visual";

const RATE_WINDOW_MS = 2000;
const RESUME_AFTER_MS = 6000;

interface Props {
  state: VoidState;
  appearance: Appearance;
  setAppearance: (patch: Partial<Appearance>) => void;
  titleFor: (conversationId: string | null) => string;
  onOpen: (conversationId: string) => void;
  onStop: (runId: string) => void;
  /** The voice conversation, shown over the picture. */
  children: ReactNode;
}

/** Frame the whole brain or persona from the tile size. 1 = small fitted tile, lower = closer but still fully visible. */
function useFrameFit(tile: HTMLElement | null): { fit: boolean; frame: number } {
  const [side, setSide] = useState(() => Math.min(window.innerWidth * 0.36, window.innerHeight * 0.62));
  const [fit, setFit] = useState(true);
  useEffect(() => {
    const measure = () => {
      if (tile) setSide(Math.min(tile.clientWidth, tile.clientHeight));
      else setSide(Math.min(window.innerWidth * 0.36, window.innerHeight * 0.62));
    };
    measure();
    const ro = tile ? new ResizeObserver(measure) : null;
    if (tile && ro) ro.observe(tile);
    window.addEventListener("resize", measure);
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [tile]);
  // Small tile stays fully fitted. Larger tiles move closer in step with size, still fully visible.
  const frame = Math.min(1, Math.max(0.08, (760 - side) / 500));
  // Hysteresis: the fit class changes tile padding, so a single threshold would flicker at one size.
  useEffect(() => {
    setFit((was) => (was ? side < 540 : side < 480));
  }, [side]);
  return { fit, frame };
}

/** The right half: the brain or the person, the voice conversation, and what is running. */
export function BrainPanel({ state, appearance, setAppearance, titleFor, onOpen, onStop, children }: Props) {
  const face = appearance.display === "face";
  const [tileEl, setTileEl] = useState<HTMLDivElement | null>(null);
  const { fit, frame } = useFrameFit(tileEl);
  const home = useMemo(() => {
    const from = face ? PERSON_VIEW : HOME_VIEW;
    const to = face ? PERSON_VIEW_FIT : HOME_VIEW_FIT;
    return {
      yaw: lerp(from.yaw, to.yaw, frame),
      pitch: lerp(from.pitch, to.pitch, frame),
      zoom: lerp(from.zoom, to.zoom, frame),
    };
  }, [face, frame]);
  const [view] = useState(newBrainView);
  const [labels] = useState(() => new Map<HubId, HTMLElement>());
  const [hovered, setHovered] = useState<HubId | null>(null);
  const [tip, setTip] = useState<HubId | null>(null);
  const [picked, setPicked] = useState<HubId | null>(null);
  const [rate, setRate] = useState(0);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const tipTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const runs = state.core.runs;
  const shown = hovered ?? picked;
  const detailRef = useRef<HTMLElement | null>(null);

  const flashTip = (id: HubId) => {
    if (tipTimer.current) clearTimeout(tipTimer.current);
    setTip(id);
    tipTimer.current = setTimeout(() => {
      setTip((cur) => (cur === id ? null : cur));
      tipTimer.current = null;
    }, 2800);
  };
  useEffect(
    () => () => {
      if (tipTimer.current) clearTimeout(tipTimer.current);
    },
    [],
  );

  // Reply updates per second, counted from events that actually arrived.
  useEffect(() => {
    let times: number[] = [];
    const off = state.subscribe((e) => {
      if (e.type === "model.stream.delta") times.push(performance.now());
    });
    const timer = setInterval(() => {
      const from = performance.now() - RATE_WINDOW_MS;
      times = times.filter((t) => t > from);
      setRate(times.length / (RATE_WINDOW_MS / 1000));
    }, 500);
    return () => {
      off();
      clearInterval(timer);
    };
  }, [state.subscribe]);

  const hubs = useMemo(
    () =>
      hubStates({
        connection: state.connection,
        apiError: state.apiError,
        health: state.health,
        runs,
        fixture: state.caps?.runtime_is_fixture ?? false,
        rate,
      }),
    [state.connection, state.apiError, state.health, state.caps, runs, rate],
  );

  const touch = () => {
    view.resumeAt = performance.now() + RESUME_AFTER_MS;
    view.redraw();
  };
  const turn = (dx: number, dy: number) => {
    view.yaw += dx;
    view.pitch = Math.min(1.3, Math.max(-1.3, view.pitch + dy));
    touch();
  };
  const zoom = (factor: number) => {
    view.zoom = Math.min(2.4, Math.max(0.26, view.zoom * factor));
    touch();
  };
  const reset = () => {
    Object.assign(view, home);
    touch();
  };
  useLayoutEffect(() => {
    Object.assign(view, home);
    view.redraw();
  }, [view, home]);
  useEffect(() => {
    if (picked) detailRef.current?.scrollIntoView({ block: "nearest" });
  }, [picked]);

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 || (e.target as Element).closest("button")) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, y: e.clientY };
    view.held = true;
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    turn((e.clientX - drag.current.x) * 0.009, (e.clientY - drag.current.y) * 0.009);
    drag.current = { x: e.clientX, y: e.clientY };
  };
  const release = () => {
    drag.current = null;
    view.held = false;
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const moves: Record<string, () => void> = {
      ArrowLeft: () => turn(-0.15, 0),
      ArrowRight: () => turn(0.15, 0),
      ArrowUp: () => turn(0, -0.15),
      ArrowDown: () => turn(0, 0.15),
      "+": () => zoom(1.15),
      "=": () => zoom(1.15),
      "-": () => zoom(1 / 1.15),
    };
    const move = moves[e.key];
    if (!move || e.ctrlKey) return;
    e.preventDefault();
    move();
  };

  const detailHub = HUBS.find((h) => h.id === picked);
  const infoHub = detailHub;
  return (
    <aside className={`brain-panel${fit ? " fit" : ""}`} aria-label="System activity">
      <div
        ref={setTileEl}
        className="brain-tile"
        role="group"
        aria-label={`3D ${face ? "VOID Persona" : "brain"}. Arrow keys turn it, plus and minus zoom.`}
        tabIndex={appearance.enable3d ? 0 : -1}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={release}
        onPointerCancel={release}
        onDoubleClick={(e) => !(e.target as Element).closest("button") && reset()}
        onWheel={(e) => zoom(Math.exp(-e.deltaY * 0.001))}
        onKeyDown={onKeyDown}
      >
        <CoreStage state={state} appearance={appearance} view={view} selected={shown} labels={labels} fit={fit} frame={frame}>
          {appearance.enable3d && (
            <>
              {!face &&
                HUBS.map((h) => (
                  <button
                    key={h.id}
                    type="button"
                    ref={(el) => {
                      if (el) labels.set(h.id, el);
                      else labels.delete(h.id);
                    }}
                    className={`hub ${hubs[h.id].level} ${shown === h.id ? "shown" : ""}`}
                    aria-label={`${h.label}: ${hubs[h.id].detail}`}
                    aria-pressed={picked === h.id}
                    title={`${h.label} — ${hubs[h.id].detail}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      setPicked((p) => (p === h.id ? null : h.id));
                      setTip(null);
                      if (tipTimer.current) {
                        clearTimeout(tipTimer.current);
                        tipTimer.current = null;
                      }
                    }}
                    onPointerEnter={(e) => {
                      e.stopPropagation();
                      setHovered(h.id);
                      if (picked !== h.id) flashTip(h.id);
                    }}
                    onPointerLeave={() => setHovered(null)}
                  >
                    <i aria-hidden />
                    <span className="hub-tag">{h.label}</span>
                  </button>
                ))}
              <div
                className="view-switch"
                role="group"
                aria-label="3D view"
                onPointerDown={(e) => e.stopPropagation()}
                onClick={(e) => e.stopPropagation()}
              >
                <button
                  type="button"
                  aria-label="Show the brain"
                  aria-pressed={!face}
                  onClick={() => setAppearance({ display: "brain" })}
                >
                  <BrainCircuit size={fit ? 13 : 15} aria-hidden />
                  {!fit && " Brain"}
                </button>
                <button
                  type="button"
                  aria-label="Show VOID Persona"
                  aria-pressed={face}
                  onClick={() => setAppearance({ display: "face" })}
                >
                  <UserRound size={fit ? 13 : 15} aria-hidden />
                  {!fit && " VOID Persona"}
                </button>
              </div>
              <div className="brain-tools">
                <button type="button" className="icon-btn" aria-label="Zoom in" title="Zoom in" onClick={() => zoom(1.2)}>
                  <ZoomIn size={15} aria-hidden />
                </button>
                <button type="button" className="icon-btn" aria-label="Zoom out" title="Zoom out" onClick={() => zoom(1 / 1.2)}>
                  <ZoomOut size={15} aria-hidden />
                </button>
                <button type="button" className="icon-btn" aria-label={`Reset ${face ? "VOID Persona" : "brain"} view`} title="Reset view (double-click)" onClick={reset}>
                  <RotateCcw size={14} aria-hidden />
                </button>
              </div>
            </>
          )}
          <div className="tile-bottom">{children}</div>
        </CoreStage>
      </div>

      <div className="processes">
        <section>
        <h2>Running now</h2>
        {runs.length === 0 ? (
          <p className="muted">Nothing is running.</p>
        ) : (
          <ul aria-label="Active runs">
            {runs.map((r) => (
              <li key={r.id} className="process-run">
                <span className="sat" style={{ background: satelliteColor(r.id) }} aria-hidden />
                <button
                  type="button"
                  className="process-open"
                  disabled={!r.conversationId}
                  title={`Open chat (run ${r.id.slice(0, 8)})`}
                  onClick={() => r.conversationId && onOpen(r.conversationId)}
                >
                  {titleFor(r.conversationId)}
                </button>
                <span className="muted">
                  {r.status === "streaming" ? "writing" : r.status === "running" ? "thinking" : "queued"} · {elapsed(r.since, Date.now())}
                </span>
                <button type="button" className="icon-btn" aria-label={`Stop run ${r.id.slice(0, 8)}`} title="Stop" onClick={() => onStop(r.id)}>
                  <Square size={11} fill="currentColor" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
        </section>
        <section>
        <h2>Systems</h2>
        <ul aria-label="Systems" className="systems">
          {HUBS.map((h) => (
            <li key={h.id} className={`process-hub ${hubs[h.id].level} ${shown === h.id ? "shown" : ""}`}>
              <i aria-hidden />
              <span>{h.label}</span>
              <span className="muted">{hubs[h.id].detail}</span>
            </li>
          ))}
        </ul>
        </section>
        {infoHub && !face && (
          <section ref={detailRef} className="hub-detail" aria-live="polite">
            <header>
              <span className={`hub-card-dot ${hubs[infoHub.id].level}`} aria-hidden />
              <strong>{infoHub.label}</strong>
              <button type="button" className="hub-tip-close" aria-label="Close node details" onClick={() => setPicked(null)}>
                ×
              </button>
            </header>
            <p>{hubs[infoHub.id].detail}</p>
            <p className="hub-detail-brief">{infoHub.brief}</p>
            <p className="muted">Links: {infoHub.links}</p>
          </section>
        )}
      </div>
    </aside>
  );
}
