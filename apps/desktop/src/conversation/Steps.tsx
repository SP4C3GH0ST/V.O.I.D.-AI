import {
  AppWindow,
  Bell,
  BookmarkPlus,
  Brain,
  Check,
  ChevronRight,
  Clapperboard,
  CodeXml,
  Cpu,
  Download,
  Eye,
  FileText,
  FolderOpen,
  Globe,
  Image,
  Keyboard,
  LoaderCircle,
  type LucideIcon,
  MousePointerClick,
  Newspaper,
  PanelsTopLeft,
  PenLine,
  Presentation,
  Search,
  SlidersHorizontal,
  Sparkles,
  Table2,
  TriangleAlert,
  Wrench,
} from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { ChatMessage, ToolStep, TrailItem } from "../chat";
import { duration, nowDoing, pastTense, trailSummary } from "./trail";

const ICONS: Record<string, LucideIcon> = {
  web_search: Search,
  edge_search: Search,
  app_search: Search,
  news_search: Newspaper,
  read_page: Globe,
  read_article: Globe,
  open_website: Globe,
  steam_page: Globe,
  browser_search: Globe,
  browser_play: Globe,
  browser_look: Globe,
  browser_click: MousePointerClick,
  browser_type: Keyboard,
  open_app: AppWindow,
  close_app: AppWindow,
  focus_window: AppWindow,
  list_windows: AppWindow,
  running_apps: AppWindow,
  app_open_result: MousePointerClick,
  screen_see: Eye,
  screen_read: Eye,
  take_screenshot: Eye,
  view_image: Eye,
  screen_click: MousePointerClick,
  screen_click_at: MousePointerClick,
  screen_scroll: MousePointerClick,
  screen_type: Keyboard,
  screen_keys: Keyboard,
  screen_press: Keyboard,
  create_document: FileText,
  create_report: PanelsTopLeft,
  create_page: PanelsTopLeft,
  create_presentation: Presentation,
  create_pdf: FileText,
  write_part: PenLine,
  make_picture: Image,
  make_video: Clapperboard,
  create_note: FileText,
  create_spreadsheet: Table2,
  create_folder: FolderOpen,
  reveal_file: FolderOpen,
  folder_size: FolderOpen,
  assess_move: FolderOpen,
  download_file: Download,
  run_python: CodeXml,
  run_shell: CodeXml,
  run_script: CodeXml,
  run_personal_script: CodeXml,
  save_personal_script: CodeXml,
  remember: BookmarkPlus,
  remember_routine: BookmarkPlus,
  recall_memory: Brain,
  list_memories: Brain,
  forget_memory: Brain,
  pc_inventory: Cpu,
  load_model: Cpu,
  check_notifications: Bell,
  set_volume: SlidersHorizontal,
  set_brightness: SlidersHorizontal,
  set_microphone: SlidersHorizontal,
  set_lighting: SlidersHorizontal,
  read_peripherals: SlidersHorizontal,
  revert_peripheral: SlidersHorizontal,
};

/** The answer has properly begun, so what led to it folds away. A short line said before the next tool does not. */
const ANSWERING = 160;

/** How a reply comes about: shown live, step by step, and folded to one line when the answer is there. */
export function Trail({ message: m, active }: { message: ChatMessage; active: boolean }) {
  const items = m.trail ?? [];
  const [choice, setChoice] = useState<boolean | null>(null);
  const answering = m.text.length > ANSWERING;
  if (items.length === 0) {
    if (!active || m.text) return null;
    return (
      <div className="trail live">
        <div className="trail-head typing" role="status">
          <Pulse />
          <span className="shimmer">{nowDoing(m)}</span>
          <Clock since={m.startedAt} slow />
        </div>
      </div>
    );
  }
  const working = active && !m.text;
  const open = choice ?? (active && !answering);
  const summary = trailSummary(m);
  const took = m.startedAt && m.endedAt ? (m.endedAt - m.startedAt) / 1000 : null;
  const alone = items.length === 1;
  return (
    <section className={working ? "trail live" : "trail"} aria-label="How this was done">
      <button
        type="button"
        className={working ? "trail-head typing" : "trail-head"}
        aria-expanded={open}
        title={open ? "Hide the steps" : "Show the steps"}
        onClick={() => setChoice(!open)}
      >
        {working ? <Pulse /> : <ChevronRight size={14} className="trail-chevron" aria-hidden />}
        <span className={working ? "shimmer" : "trail-summary"}>{working ? nowDoing(m) : summary || "Worked on it"}</span>
        {working ? <Clock since={m.startedAt} /> : took !== null && took >= 1 && <span className="trail-time">{duration(took)}</span>}
      </button>
      <Fold open={open}>
        <ol className="trail-list">
          {items.map((item) => (
            <Item key={item.key} item={item} active={active} alone={alone} />
          ))}
        </ol>
      </Fold>
    </section>
  );
}

function Pulse() {
  return (
    <span className="pulse" aria-hidden>
      <i />
      <i />
      <i />
    </span>
  );
}

const SLOW_S = 15;

function Clock({ since, slow = false }: { since: number | undefined; slow?: boolean }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const seconds = since === undefined ? 0 : Math.max(0, Math.floor((now - since) / 1000));
  if (seconds < 1) return null;
  return (
    <>
      <span className="trail-time" aria-hidden>
        {duration(seconds)}
      </span>
      {slow && seconds >= SLOW_S && (
        <span className="slow-hint">After a break or a change of model, loading it can take over a minute.</span>
      )}
    </>
  );
}

/** Opens and closes smoothly; what is folded away is not in the page. */
export function Fold({ open, children }: { open: boolean; children: ReactNode }) {
  const [shown, setShown] = useState(open);
  if (open && !shown) setShown(true);
  return (
    <div
      className="fold"
      data-open={open}
      onTransitionEnd={(e) => {
        if (e.target === e.currentTarget && !open) setShown(false);
      }}
    >
      <div className="fold-in">{shown && children}</div>
    </div>
  );
}

function Item({ item, active, alone }: { item: TrailItem; active: boolean; alone: boolean }) {
  if (item.kind === "note") return <li className="trail-note">{item.text.trim()}</li>;
  if (item.kind === "thought") return <Thought item={item} active={active} alone={alone} />;
  return <Step step={item.step} active={active} />;
}

function Thought({ item, active, alone }: { item: Extract<TrailItem, { kind: "thought" }>; active: boolean; alone: boolean }) {
  const live = active && item.seconds === null;
  const [choice, setChoice] = useState<boolean | null>(null);
  const open = choice ?? (live || alone);
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (live && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [live, item.text]);
  const label = live ? "Thinking" : item.seconds !== null && item.seconds >= 1 ? `Thought for ${duration(item.seconds)}` : "Thought for a moment";
  const text = item.text.trim();
  return (
    <li className={live ? "step thought running" : "step thought"}>
      <span className="step-icon">
        <Sparkles size={14} aria-hidden />
      </span>
      <div className="step-main">
        {text ? (
          <button type="button" className="step-line" aria-expanded={open} onClick={() => setChoice(!open)}>
            <span className="step-label">{label}</span>
            <ChevronRight size={13} className="trail-chevron" aria-hidden />
          </button>
        ) : (
          <div className="step-line">
            <span className="step-label">{label}</span>
          </div>
        )}
        {text && (
          <Fold open={open}>
            <div ref={box} className={live ? "thought-text live" : "thought-text"} tabIndex={0}>
              {text}
            </div>
          </Fold>
        )}
      </div>
    </li>
  );
}

const SHOWN_SOURCES = 5;

/** One tool: what it did, on what, and what came back. */
export function Step({ step: s, active }: { step: ToolStep; active: boolean }) {
  const running = s.state === "running" && active;
  const [open, setOpen] = useState(false);
  const Icon = ICONS[s.tool] ?? Wrench;
  const summary = running ? "" : s.state === "running" ? "Stopped" : discreet(s.summary);
  const state = running ? "running" : s.state === "ok" ? "ok" : "failed";
  const line = (
    <>
      <span className="step-label">{running ? s.label : pastTense(s.label)}</span>
      {s.target && (
        <span className="step-target" title={s.target}>
          {s.target}
        </span>
      )}
      <span className="step-state">
        {running ? (
          <LoaderCircle size={13} className="spin" aria-label="Running" />
        ) : state === "ok" ? (
          <Check size={13} aria-label="Done" />
        ) : (
          <TriangleAlert size={13} aria-label="Did not work" />
        )}
      </span>
      {s.output && <ChevronRight size={13} className="trail-chevron" aria-hidden />}
    </>
  );
  return (
    <li className={`step ${state}`}>
      <span className="step-icon">
        <Icon size={14} aria-hidden />
      </span>
      <div className="step-main">
        {s.output ? (
          <button type="button" className="step-line" aria-expanded={open} title="Show what came back" onClick={() => setOpen(!open)}>
            {line}
          </button>
        ) : (
          <div className="step-line">{line}</div>
        )}
        {summary && <p className="step-summary">{summary}</p>}
        {s.sources.length > 0 && (
          <p className="step-sources">
            {s.sources.slice(0, SHOWN_SOURCES).map((x) => (
              <a key={x.url} href={x.url} target="_blank" rel="noreferrer" title={x.title}>
                {hostOf(x.url)}
              </a>
            ))}
            {s.sources.length > SHOWN_SOURCES && <span>+{s.sources.length - SHOWN_SOURCES}</span>}
          </p>
        )}
        {s.output && (
          <Fold open={open}>
            <pre className="step-output" tabIndex={0}>
              {s.output}
            </pre>
          </Fold>
        )}
      </div>
    </li>
  );
}

/** Coordinates and window numbers mean nothing to the owner. */
function discreet(summary: string): string {
  const s = summary.trim();
  if (/^Clicked\s*\(\s*\d+/i.test(s) || /^Clicked the control/i.test(s)) return "Clicked a control";
  if (/^Screen\s+\d+/i.test(s) || /^Looked at the screen/i.test(s)) return "Looked at the screen";
  return s;
}

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}
