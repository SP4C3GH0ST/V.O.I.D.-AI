import { Bell, Mail, MessagesSquare } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { inboxCleared, inboxItems, inboxRead, unreadCount } from "./unread";
import { EMPTY_METER, lasted, readMeter } from "./meter";
import { noticeSeen } from "./Notices";
import { usualMode } from "./conversation/modes";
import { modelName, models } from "./models";
import { overview } from "./overview";
import { panel } from "./panels";
import { useStore } from "./store";
import type { VoidState } from "./useVoid";

const LIVE = new Set(["queued", "running", "waiting_approval"]);

function saved(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function savedModel(fallback: string): string {
  const picked = saved("void.model.v1");
  return picked && picked !== "auto" ? picked : fallback;
}

/** Bottom strip: what the current reply uses, and the way to notifications, inbox and chats. */
export function StatusBar({ state, onOpenChats }: { state: VoidState; onOpenChats: () => void }) {
  const fallback = state.caps?.default_model ?? "ollama/gemma4:12b";
  const [meter, setMeter] = useState(EMPTY_METER);
  const [now, setNow] = useState(() => Date.now());
  const all = useStore(overview);
  const read = useStore(inboxRead);
  const cleared = useStore(inboxCleared);
  const seen = useStore(noticeSeen);
  const open = useStore(panel);
  const known = useStore(models);

  useEffect(() => state.subscribe((e) => setMeter((m) => readMeter(m, e, fallback))), [fallback, state.subscribe]);

  const working = meter.startedAt !== null && meter.endedAt === null;
  useEffect(() => {
    if (!working) return;
    setNow(Date.now());
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, [working]);

  const notices = (state.companion?.notices ?? []).filter((n) => !seen.has(String(n.id))).length;
  const inbox = useMemo(() => unreadCount(inboxItems(all, Date.now()), read, cleared), [all, read, cleared]);
  const tasks = all.runs.filter((r) => LIVE.has(r.status)).length;
  const waiting = all.runs.filter((r) => r.status === "waiting_approval").length;
  const out = meter.completionTokens ?? (meter.written > 0 ? Math.ceil(meter.written) : null);
  const model = modelName(meter.model || savedModel(fallback), known);
  const mode = meter.mode || usualMode(state.caps?.quick_first);

  return (
    <footer className="status-bar" aria-label="Status">
      <span title="Model of the current or last reply">{model}</span>
      <span title="Reply mode">{mode}</span>
      <span className={working ? "status-live" : undefined} title="What the current reply is doing">
        {meter.phase}
        {meter.startedAt !== null && ` ${lasted(meter, now)}`}
      </span>
      <span title="Tokens read and written by the model for this reply">
        {`Tokens in ${meter.promptTokens ?? "\u2013"} \u00b7 out ${out === null ? "\u2013" : `${meter.completionTokens === null ? "~" : ""}${out}`}`}
      </span>
      {meter.tools > 0 && <span title="Tools used for this reply">{`Tools ${meter.tools}`}</span>}
      {meter.tool && <span className="status-tool">{meter.tool}</span>}
      <span className="status-right">
        <button
          type="button"
          className={open === "bell" ? "status-btn on" : "status-btn"}
          title="Open notifications"
          aria-expanded={open === "bell"}
          data-panel-button
          onClick={() => panel.set((p) => (p === "bell" ? null : "bell"))}
        >
          <Bell size={12} aria-hidden /> Notifs <b>{notices}</b>
        </button>
        <button
          type="button"
          className={open === "inbox" ? "status-btn on" : "status-btn"}
          title="Open the inbox"
          aria-expanded={open === "inbox"}
          data-panel-button
          onClick={() => panel.set((p) => (p === "inbox" ? null : "inbox"))}
        >
          <Mail size={12} aria-hidden /> Inbox <b>{inbox}</b>
        </button>
        <button type="button" className="status-btn" title="Open the chat home page" onClick={onOpenChats}>
          <MessagesSquare size={12} aria-hidden /> Chats <b>{all.conversations}</b>
        </button>
        <span title="Tasks that run now">{`Tasks ${tasks}`}</span>
        <span title="Tasks that wait for your decision">{`Waiting ${waiting}`}</span>
      </span>
    </footer>
  );
}
