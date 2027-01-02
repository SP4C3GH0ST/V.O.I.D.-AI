import {
  Activity as ActivityIcon,
  BrainCircuit,
  FolderKanban,
  KeyRound,
  MessageCircle,
  Settings as SettingsIcon,
  ShieldCheck,
  Square,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { STATUS_LABEL } from "./core/state";
import { Activity } from "./screens/Activity";
import { Projects } from "./screens/Projects";
import { Approvals } from "./screens/Approvals";
import { Home } from "./screens/Home";
import { Memory } from "./screens/Memory";
import { Permissions } from "./screens/Permissions";
import { Settings } from "./screens/Settings";
import { MemoryTags } from "./MemoryTags";
import { chatPane, openIn, taskPane } from "./artifacts";
import { Inbox } from "./Inbox";
import { emitMenu } from "./menuBus";
import { modelNews } from "./modelNews";
import { followOverview } from "./overview";
import { NoticeBell, Notices } from "./Notices";
import { LoadingScreen } from "./screens/Loading";
import { AppMenu } from "./AppMenu";
import { ContextMenu } from "./menu/ContextMenu";
import { StatusBar } from "./StatusBar";
import { useAppearance } from "./settings";
import { UpdateBanner } from "./UpdateNotice";
import { followUpdates } from "./updates";
import { useVoid } from "./useVoid";

const SCREENS = [
  { id: "home", label: "Home", icon: MessageCircle },
  { id: "projects", label: "Tasks", icon: FolderKanban },
  { id: "memory", label: "Memory", icon: BrainCircuit },
  { id: "activity", label: "Activity", icon: ActivityIcon },
  { id: "approvals", label: "Approvals", icon: ShieldCheck },
  { id: "permissions", label: "Permissions", icon: KeyRound },
  { id: "settings", label: "Settings", icon: SettingsIcon },
] as const;

type ScreenId = (typeof SCREENS)[number]["id"];
const LIVE: ReadonlySet<ScreenId> = new Set(SCREENS.map((s) => s.id));

export function App() {
  const state = useVoid();
  const [appearance, setAppearance] = useAppearance();
  const [screen, setScreen] = useState<ScreenId>("home");
  const [request, setRequest] = useState<{ text: string } | null>(null);
  const [orbEnabled, setOrbEnabled] = useState(true);
  const [stopNotice, setStopNotice] = useState<string | null>(null);

  useEffect(() => {
    void window.void.orbState().then((r) => {
      if (r.ok) setOrbEnabled(r.value);
    });
    return window.void.onOrb(setOrbEnabled);
  }, []);
  const connected = state.connection === "connected";
  useEffect(() => (connected ? followOverview(state.subscribe) : undefined), [connected, state.subscribe]);
  useEffect(() => (connected ? followUpdates() : undefined), [connected]);
  const toTasks = useCallback(() => setScreen("projects"), []);
  /** A file shows beside the tasks when they are open, and beside the chat from everywhere else. */
  const showFile = useCallback(
    (path: string) => {
      if (screen === "projects") return openIn(taskPane, path);
      emitMenu("view-chat");
      openIn(chatPane, path);
    },
    [screen],
  );
  const toChats = useCallback(() => emitMenu("chat-home"), []);
  const toCode = useCallback((path: string) => emitMenu(`code:${path}`), []);
  useEffect(() => {
    const onMenu = () => setScreen("home");
    window.addEventListener("void-menu", onMenu);
    return () => window.removeEventListener("void-menu", onMenu);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.palette = appearance.palette;
    document.documentElement.style.setProperty("--intensity", String(appearance.intensity));
  }, [appearance.palette, appearance.intensity]);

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
  const go = useCallback((id: string) => setScreen(SCREENS.find((s) => s.id === id)?.id ?? "home"), []);

  const lowPower = state.companion?.low_power ?? false;
  // Redrawing only when something changes leaves the GPU to the game or editor.
  const shownAppearance = useMemo(() => (lowPower ? { ...appearance, motion: "reduced" as const } : appearance), [appearance, lowPower]);

  const runs = state.core.runs.length;
  const fixture = state.caps?.runtime_is_fixture ?? false;
  const [entered, setEntered] = useState(false);
  const [softEnter, setSoftEnter] = useState(false);
  const gateOpen = state.connection === "connected" && state.ready?.ready === true;
  useEffect(() => {
    if (gateOpen) setEntered(true);
  }, [gateOpen]);
  // Soft-enter after 8s of API connectivity so a slow Ollama boot cannot trap the loading screen.
  useEffect(() => {
    if (entered || state.apiError || state.connection !== "connected") return;
    const t = setTimeout(() => {
      setSoftEnter(true);
      setEntered(true);
    }, 8_000);
    return () => clearTimeout(t);
  }, [entered, state.apiError, state.connection]);
  // Once inside, stay. A reconnect or a background Deep warmup must not throw the window back.
  const booting = !entered && !state.apiError && !gateOpen && !softEnter;

  const runtime = state.health?.components.find((c) => c.name === "runtime");
  const runtimeDown = runtime != null && runtime.status === "down";
  const news = modelNews(state.ready);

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
          <img className="brand-icon" src="./icon.png" width={36} height={36} alt="" aria-hidden />
          <span className="name">V.O.I.D.</span>
        </div>
        <AppMenu
          screens={SCREENS}
          screen={screen}
          go={go}
          appearance={appearance}
          setAppearance={setAppearance}
          orb={orbEnabled}
          setOrb={(on) => void setOrb(on)}
          stopAll={() => void stopAll()}
        />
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
            <StatusPill label="events" state={connected ? "ok" : "degraded"} title={state.connection} />
          </div>
          <Inbox onOpenTasks={toTasks} onOpenFile={showFile} />
          <NoticeBell state={state} />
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
      {!state.apiError && runtimeDown && (
        <div className="banner recover" role="status">
          Local model is offline (often after an Ollama update). VOID stays up — chat resumes when the model boots.
        </div>
      )}
      {!state.apiError && !runtimeDown && news && (
        <div className="banner recover" role="status">
          {news}
        </div>
      )}
      {stopNotice && (
        <div className="banner stopped" role="status">
          {stopNotice}
        </div>
      )}

      {!state.apiError && <UpdateBanner runs={runs} />}

      <Notices state={state} />
      <MemoryTags state={state} />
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
          <Home
            state={state}
            appearance={shownAppearance}
            setAppearance={setAppearance}
            visible={screen === "home"}
            request={request}
            onOpenProjects={toTasks}
          />
          {screen === "approvals" && <Approvals state={state} />}
          {screen === "permissions" && <Permissions />}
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
          {screen === "memory" && <Memory state={state} />}
          {screen === "projects" && <Projects state={state} onOpenCode={toCode} />}
        </main>
      </div>
      <StatusBar state={state} onOpenChats={toChats} />
      <ContextMenu />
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
