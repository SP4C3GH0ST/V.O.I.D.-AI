import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Conversation } from "@void/contracts";
import { activeRunId, addEvents, foldMessages, removeConversation, toMarkdown, type EventStore } from "../chat";
import { ArtifactRail } from "../conversation/ArtifactRail";
import { ChatApprovals } from "../conversation/ChatApprovals";
import { ChatPermissionsBar } from "../conversation/ChatPermissions";
import { Composer } from "../conversation/Composer";
import { CopyButton } from "../conversation/CopyButton";
import { sortConversations, titleOf } from "../conversation/groups";
import { MessageView } from "../conversation/Message";
import { useMode } from "../conversation/modes";
import { Sidebar } from "../conversation/Sidebar";
import { TalkPanel } from "../conversation/TalkPanel";
import { Thread } from "../conversation/Thread";
import { useTalk } from "../conversation/useTalk";
import { BrainPanel } from "../core/BrainPanel";
import type { Appearance } from "../settings";
import type { VoidState } from "../useVoid";

const NEW = "new";
const SEARCH_DELAY_MS = 200;
const NO_MODELS: readonly string[] = [];

const STARTERS = [
  { title: "Write a document", text: "Write a one-page Word document that explains how solar panels work." },
  { title: "PC status", text: "List my open windows and any notifications, then summarise what needs attention." },
  { title: "Today's news", text: "What are the most important technology news stories today?" },
  { title: "Agentic research", text: "Do agentic AI research comparing two topics I name, with a spreadsheet and Word brief." },
] as const;

export function Home({ state, appearance, setAppearance, visible, request }: {
  state: VoidState;
  appearance: Appearance;
  setAppearance: (patch: Partial<Appearance>) => void;
  visible: boolean;
  /** A task started from another screen; a new object sends it in a new chat. */
  request: { text: string } | null;
}) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [matches, setMatches] = useState<Conversation[] | null>(null);
  const [query, setQuery] = useState("");
  const [selected, setSelectedState] = useState<string | null>(null);
  const [store, setStore] = useState<EventStore>(new Map());
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [unread, setUnread] = useState<ReadonlySet<string>>(new Set());
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sends, setSends] = useState(0);
  const [positions] = useState(() => new Map<string, number>());
  const [mode, setMode, modes, answerModel, setAnswerModel, installedModels] = useMode(
    state.caps?.allowed_models ?? NO_MODELS,
    state.caps?.default_model ?? "ollama/gemma4:12b",
  );
  // A keypress can arrive before React re-renders, so refs decide where a message goes and whether one is in flight.
  const selectedRef = useRef<string | null>(null);
  const sending = useRef(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const search = useRef<HTMLInputElement>(null);

  const draftKey = selected ?? NEW;
  const draft = drafts[draftKey] ?? "";
  const setDraft = useCallback((text: string) => {
    const key = selectedRef.current ?? NEW;
    setDrafts((d) => ({ ...d, [key]: text }));
  }, []);

  const select = useCallback((id: string | null) => {
    selectedRef.current = id;
    setSelectedState(id);
    setSends(0);
    setNotice(null);
    if (id) {
      setUnread((u) => {
        if (!u.has(id)) return u;
        const next = new Set(u);
        next.delete(id);
        return next;
      });
    }
    input.current?.focus();
  }, []);

  const upsert = useCallback((c: Conversation) => {
    setConversations((cs) => sortConversations([c, ...cs.filter((x) => x.id !== c.id)]));
    setMatches((ms) => ms && ms.map((x) => (x.id === c.id ? c : x)));
  }, []);

  useEffect(
    () =>
      state.subscribe((e) => {
        setStore((s) => addEvents(s, [e]));
        const id = e.conversation_id;
        if (e.type === "model.stream.completed" && id && id !== selectedRef.current) setUnread((u) => new Set(u).add(id));
      }),
    [state.subscribe],
  );

  // The API can come up after this window does, so load the list whenever the event stream (re)connects.
  useEffect(() => {
    if (state.connection !== "connected") return;
    void window.void.listConversations().then((r) => {
      if (r.ok) setConversations(r.value);
    });
  }, [state.connection]);

  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setMatches(null);
      return;
    }
    let current = true;
    const timer = setTimeout(() => {
      void window.void.listConversations(q).then((r) => {
        if (!current) return;
        if (r.ok) setMatches(r.value);
        else setNotice(r.error);
      });
    }, SEARCH_DELAY_MS);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [query]);

  useEffect(() => {
    if (!selected) return;
    void window.void.history(selected).then((r) => {
      if (r.ok) setStore((s) => addEvents(s, r.value));
      else if (selectedRef.current === selected) setNotice(r.error);
    });
  }, [selected]);

  // Depends on this chat's events only: output in other chats must not touch what is on screen.
  const events = selected ? store.get(selected) : undefined;
  const messages = useMemo(() => foldMessages(events), [events]);
  const runId = activeRunId(messages);
  const running = useMemo(
    () => new Set(state.core.runs.flatMap((r) => (r.conversationId ? [r.conversationId] : []))),
    [state.core.runs],
  );
  const chatAvailable = state.caps?.items.find((i) => i.name === "chat")?.available ?? false;
  const current = conversations.find((c) => c.id === selected);

  const submit = useCallback(
    async (text: string, spoken = false): Promise<string | null> => {
      if (!text.trim() || sending.current) return null;
      sending.current = true;
      setBusy(true);
      setNotice(null);
      try {
        let id = selectedRef.current;
        if (!id) {
          const created = await window.void.createConversation();
          if (!created.ok) {
            setNotice(created.error);
            return null;
          }
          id = created.value.id;
          upsert(created.value);
          // Unless the owner opened another chat meanwhile, move to the new one with the draft.
          if (selectedRef.current === null) {
            setDrafts((d) => ({ ...d, [created.value.id]: d[NEW] ?? "", [NEW]: "" }));
            select(id);
          }
        }
        const r = await window.void.sendMessage(id, text, {
          model: mode.model,
          reasoning: mode.reasoning,
          spoken,
          deep: mode.id === "deep",
          researchModel: mode.researchModel ?? (mode.id === "deep" ? mode.model : null),
        });
        if (!r.ok) {
          setNotice(r.error);
          return null;
        }
        upsert(r.value.conversation);
        const sentTo = id;
        setDrafts((d) => (d[sentTo] === undefined || d[sentTo]?.trim() !== text.trim() ? d : { ...d, [sentTo]: "" }));
        if (selectedRef.current === id) setSends((n) => n + 1);
        return id;
      } finally {
        sending.current = false;
        setBusy(false);
      }
    },
    [mode.model, mode.reasoning, mode.researchModel, select, upsert],
  );

  const sendSpoken = useCallback((text: string) => submit(text, true), [submit]);
  const talk = useTalk(state.subscribe, sendSpoken, setNotice);

  const handled = useRef(request);
  useEffect(() => {
    if (!request || handled.current === request) return;
    handled.current = request;
    select(null);
    void submit(request.text);
  }, [request, select, submit]);

  const lastUser = messages.findLast((m) => m.role === "user")?.text;
  const askAgain = useMemo(() => (lastUser ? () => void submit(lastUser) : undefined), [lastUser, submit]);
  const lastReply = messages.findLast((m) => m.role === "assistant")?.key;

  const speak = useCallback(
    (text: string) => {
      void window.void.speak(text).then((r) => {
        if (!r.ok) setNotice(r.error);
        else void state.refresh();
      });
    },
    [state],
  );

  /** One spoken message: it ends by itself at a pause, is sent, and is answered aloud. */
  const micToggle = useCallback(() => {
    if (state.voice?.listening) return void window.void.voiceCancel();
    void window.void.voiceTurn(false).then((r) => {
      if (!r.ok) setNotice(r.error);
      else if (r.value.text) void sendSpoken(r.value.text);
      else if (r.value.ended !== "cancelled") setNotice("I did not hear anything.");
    });
  }, [sendSpoken, state.voice?.listening]);

  const startTalk = () => {
    if (appearance.enable3d) setAppearance({ display: "face" });
    talk.start();
  };
  const talkBlocked = !state.voice?.asr_available
    ? "Speech recognition is not available."
    : state.voice.muted
      ? "Voice is muted."
      : !chatAvailable
        ? "The local model is not ready yet."
        : runId || state.voice.listening
          ? "One moment: something is still running."
          : null;

  const muteToggle = useCallback(() => {
    const v = state.voice;
    if (!v) return;
    void window.void.setMuted(!v.muted).then((r) => {
      if (!r.ok) setNotice(r.error);
      else void state.refresh();
    });
  }, [state]);

  const reuse = useCallback(
    (text: string) => {
      setDraft(text);
      input.current?.focus();
    },
    [setDraft],
  );

  const stop = async (id: string | null) => {
    if (!id) return;
    const r = await window.void.cancelRun(id);
    if (!r.ok) setNotice(r.error);
  };

  const change = async (id: string, patch: { title?: string; pinned?: boolean }) => {
    const r = await window.void.updateConversation(id, patch);
    if (r.ok) upsert(r.value);
    else setNotice(r.error);
  };

  const remove = async (id: string) => {
    const r = await window.void.deleteConversation(id);
    if (!r.ok) return setNotice(r.error);
    setConversations((cs) => cs.filter((c) => c.id !== id));
    setMatches((ms) => ms && ms.filter((c) => c.id !== id));
    setStore((s) => removeConversation(s, id));
    positions.delete(id);
    if (selectedRef.current === id) select(null);
  };

  useEffect(() => {
    if (!visible) return;
    const onKey = (e: KeyboardEvent) => {
      if (!e.ctrlKey || e.shiftKey || e.altKey) return;
      if (e.key.toLowerCase() === "n") {
        e.preventDefault();
        select(null);
      } else if (e.key.toLowerCase() === "k") {
        e.preventDefault();
        search.current?.focus();
      }
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [visible, select]);

  const empty = selected === null;
  return (
    <div className="home" hidden={!visible}>
      <Sidebar
        conversations={matches ?? conversations}
        selected={selected}
        running={running}
        unread={unread}
        query={query}
        setQuery={setQuery}
        searchRef={search}
        onNew={() => select(null)}
        onSelect={select}
        onRename={(id, title) => void change(id, { title })}
        onPin={(id, pinned) => void change(id, { pinned })}
        onDelete={(id) => void remove(id)}
      />
      <section className={empty ? "home-main empty" : "home-main"}>
        {empty ? (
          <div className="hero">
            <h1>What's on your mind?</h1>
            <p className="muted">
              {chatAvailable
                ? "Ask anything in chat or by voice — search, memory, projects, agents, workflows, files, apps. Tabs browse; chat does the work."
                : "Waiting for the local model to be ready."}
            </p>
          </div>
        ) : (
          <>
            <header className="chat-head">
              <h1 title={current ? titleOf(current) : undefined}>{current ? titleOf(current) : "Chat"}</h1>
              {messages.length > 0 && (
                <CopyButton text={() => toMarkdown(current ? titleOf(current) : "Chat", messages)} label="Copy whole chat as Markdown" />
              )}
            </header>
            <Thread key={selected} id={selected} positions={positions} sends={sends}>
              {messages.map((m) => (
                <MessageView
                  key={m.key}
                  message={m}
                  onReuse={reuse}
                  onSpeak={m.role === "assistant" && m.text ? speak : undefined}
                  onAgain={m.key === lastReply && !runId ? askAgain : undefined}
                />
              ))}
            </Thread>
          </>
        )}
        <div className="dock">
          {notice && (
            <div className="notice" role="alert">
              {notice}
              <button type="button" className="ghost small" onClick={() => setNotice(null)}>
                Dismiss
              </button>
            </div>
          )}
          <ChatApprovals subscribe={state.subscribe} />
          <ChatPermissionsBar />
          <Composer
            inputRef={input}
            draft={draft}
            setDraft={setDraft}
            mode={mode}
            modes={modes}
            setMode={setMode}
            models={installedModels}
            model={answerModel}
            setModel={setAnswerModel}
            available={chatAvailable}
            busy={busy}
            running={runId !== null}
            onSend={() => {
              if (!runId) void submit(input.current?.value ?? "");
            }}
            onStop={() => void stop(runId)}
            voice={
              state.voice
                ? {
                    muted: state.voice.muted,
                    listening: state.voice.listening,
                    speaking: state.voice.speaking,
                    asrAvailable: state.voice.asr_available,
                  }
                : { muted: true, listening: false, speaking: false, asrAvailable: false }
            }
            talking={talk.phase !== "off"}
            onMicToggle={micToggle}
            onMuteToggle={muteToggle}
            onStopSpeaking={() =>
              void window.void.stopSpeaking().then((r) => {
                if (!r.ok) setNotice(r.error);
                void state.refresh();
              })
            }
          />
          {empty && (
            <div className="starters">
              {STARTERS.map((s) => (
                <button key={s.title} type="button" className="starter" onClick={() => reuse(s.text)}>
                  <strong>{s.title}</strong>
                  <span>{s.text}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </section>
      {visible && <ArtifactRail steps={messages.flatMap((m) => m.steps ?? [])} />}
      {visible && (
        <BrainPanel
          state={state}
          appearance={appearance}
          setAppearance={setAppearance}
          titleFor={(id) => {
            const c = conversations.find((x) => x.id === id);
            return c ? titleOf(c) : "Chat";
          }}
          onOpen={select}
          onStop={(id) => void stop(id)}
        >
          <TalkPanel
            phase={talk.phase}
            blocked={talkBlocked}
            duplex
            said={lastUser ?? ""}
            reply={messages.at(-1)?.role === "assistant" ? (messages.at(-1)?.text ?? "") : ""}
            onStart={startTalk}
            onInterrupt={talk.interrupt}
            onEnd={() => talk.end()}
          />
        </BrainPanel>
      )}
    </div>
  );
}
