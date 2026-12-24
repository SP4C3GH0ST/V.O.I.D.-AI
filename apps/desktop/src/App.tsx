import {
  Activity as ActivityIcon,
  Bot,
  BrainCircuit,
  FolderKanban,
  MessageCircle,
  Settings as SettingsIcon,
  ShieldCheck,
  Square,
  Workflow,
  Wrench,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { STATUS_LABEL } from "./core/state";
import { Activity } from "./screens/Activity";
import { Agents } from "./screens/Agents";
import { Projects } from "./screens/Projects";
import { Approvals } from "./screens/Approvals";
import { Home } from "./screens/Home";
import { Memory } from "./screens/Memory";
import { Tools } from "./screens/Tools";
import { Settings } from "./screens/Settings";
import { PLANNED, PlannedScreenView } from "./screens/Unavailable";
import { Notices } from "./Notices";
import { LoadingScreen } from "./screens/Loading";
import { useAppearance } from "./settings";
import { useVoid } from "./useVoid";

const SCREENS = [
  { id: "home", label: "Home", icon: MessageCircle },
  { id: "projects", label: "Projects", icon: FolderKanban },
  { id: "agents", label: "Agents", icon: Bot },
  { id: "tools", label: "Tools", icon: Wrench },
  { id: "workflows", label: "Workflows", icon: Workflow },
  { id: "memory", label: "Memory", icon: BrainCircuit },
  { id: "activity", label: "Activity", icon: ActivityIcon },
  { id: "approvals", label: "Approvals", icon: ShieldCheck },
  { id: "settings", label: "Settings", icon: SettingsIcon },
] as const;

type ScreenId = (typeof SCREENS)[number]["id"];
const LIVE: ReadonlySet<ScreenId> = new Set(["home", "projects", "tools", "approvals", "agents", "activity", "settings"]);

export function App() {
  const state = useVoid();
  const [appearance, setAppearance] = useAppearance();
  const [screen, setScreen] = useState<ScreenId>("home");
  const [request, setRequest] = useState<{ text: string } | null>(null);
  const [orbEnabled, setOrbEnabled] = useState(false);
  const [stopNotice, setStopNotice] = useState<string | null>(null);

  useEffect(() => window.void.onOrb(setOrbEnabled), []);
  useEffect(() => {
    document.documentElement.dataset.palette = appearance.palette;
  }, [appearance.palette]);

  const stopAll = useCallback(async () => {
    const r = await window.void.stopAll();
    setStopNotice(r.ok ? `Stopped: ${r.value.cancelled_runs.length} run(s) cancelled` : `Stop failed: ${r.error}`);
    setTimeout(() => setStopNotice(null), 5000);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void stopAll();
      }
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [stopAll]);

  const setOrb = async (enabled: boolean) => {
    const r = await window.void.setOrb(enabled);
    if (r.ok) setOrbEnabled(r.value);
  };

  const lowPower = state.companion?.low_power ?? false;
  // Redrawing only when something changes leaves the GPU to the game or editor.
  const shownAppearance = useMemo(() => (lowPower ? { ...appearance, motion: "reduced" as const } : appearance), [appearance, lowPower]);

  const runs = state.core.runs.length;
  const fixture = state.caps?.runtime_is_fixture ?? false;
  const [entered, setEntered] = useState(false);
  const gateOpen = state.connection === "connected" && state.ready?.ready === true;
  useEffect(() => {
    if (gateOpen) setEntered(true);
  }, [gateOpen]);
  // Once the default model and speech are up, stay in the app. A reconnect or a background
  // Deep warmup must not throw the window back to the loading screen.
  const booting = !entered && !state.apiError && !gateOpen;

  if (booting && !state.apiError) {
    return (
      <div className="shell" data-status="starting">
        <LoadingScreen
          detail={state.ready?.detail || (state.connection === "connected" ? "Loading models…" : "Connecting…")}
          warming={state.ready?.warming ?? []}
        />
      </div>
    );
  }

  return (
    <div className="shell" data-status={state.core.status}>
      <header className="topbar">
        <div className="brand" title="Virtual Orchestration Intelligence Daemon">
          <span className="mark" aria-hidden />
          <span className="name">V.O.I.D.</span>
        </div>
        <div className="status">
          <span className={`state-chip ${state.core.status}`} title={state.core.detail}>
            {STATUS_LABEL[state.core.status]}
            {runs > 0 ? ` · ${runs} run${runs === 1 ? "" : "s"}` : ""}
          </span>
          {lowPower && (
            <span className="state-chip" title={`Small model, less drawing${state.companion?.because ? `: ${state.companion.because} needs the GPU` : ""}`}>
              Low power
            </span>
          )}
          <div className="pills">
            <StatusPill label="API" state={state.apiError ? "down" : state.health ? "ok" : "pending"} />
          {state.health?.components.map((c) => (
            <StatusPill key={c.name} label={c.name} state={c.status} title={c.detail ?? undefined} />
          ))}
          <StatusPill label="events" state={state.connection === "connected" ? "ok" : "degraded"} title={state.connection} />
          </div>
          <button className="stop" onClick={() => void stopAll()} title="Cancel every running task (Ctrl+Shift+S)" data-testid="stop-all">
            <Square size={11} fill="currentColor" aria-hidden />
            Stop
          </button>
        </div>
      </header>

      {fixture && (
        <div className="banner fixture" role="status">
          FIXTURE MODE: replies are generated by a test fixture. No model is called.
        </div>
      )}
      {state.apiError && (
        <div className="banner error" role="alert">
          {state.apiError}. Start V.O.I.D. with scripts\dev.ps1; this window reconnects automatically.
        </div>
      )}
      {stopNotice && (
        <div className="banner stopped" role="status">
          {stopNotice}
        </div>
      )}

      <Notices state={state} />
      <div className="body">
        <nav className="rail" aria-label="Screens">
          {SCREENS.map((s) => (
            <button
              key={s.id}
              className={`rail-item ${screen === s.id ? "active" : ""} ${LIVE.has(s.id) ? "" : "soon"}`}
              title={LIVE.has(s.id) ? s.label : `${s.label} (not available yet)`}
              aria-current={screen === s.id ? "page" : undefined}
              onClick={() => setScreen(s.id)}
            >
              <s.icon size={19} strokeWidth={1.75} aria-hidden />
              {s.label}
              {!LIVE.has(s.id) && <span className="sr-only"> (not available yet)</span>}
            </button>
          ))}
        </nav>
        <main className="outlet">
          {/* Stays mounted so the open chat, drafts and scroll positions survive a visit to another screen. */}
          <Home state={state} appearance={shownAppearance} setAppearance={setAppearance} visible={screen === "home"} request={request} />
          {screen === "tools" && (
            <Tools
              onAsk={(text) => {
                setRequest({ text });
                setScreen("home");
              }}
            />
          )}
          {screen === "approvals" && <Approvals state={state} />}
          {screen === "agents" && <Agents state={state} />}
          {screen === "activity" && <Activity state={state} />}
          {screen === "settings" && (
            <Settings
              state={state}
              appearance={appearance}
              setAppearance={setAppearance}
              orbEnabled={orbEnabled}
              setOrb={(v) => void setOrb(v)}
            />
          )}
          {screen === "memory" && <Memory />}
          {screen === "projects" && <Projects state={state} />}
          {screen === "workflows" && (
            <PlannedScreenView screen={PLANNED[screen]} />
          )}
        </main>
      </div>
    </div>
  );
}

function StatusPill({ label, state, title }: { label: string; state: string; title?: string }) {
  return (
    <span className={`pill ${state}`} title={title ?? state}>
      <span className="dot" aria-hidden />
      {label}
      <span className="sr-only">: {state}</span>
    </span>
  );
}
