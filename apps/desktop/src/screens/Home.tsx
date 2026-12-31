import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { Conversation } from "@void/contracts";
import { activeRunId, addEvents, chatListChanged, foldMessages, removeConversation, toMarkdown, type EventStore } from "../chat";
import { ArtifactRail } from "../conversation/ArtifactRail";
import { ChatApprovals } from "../conversation/ChatApprovals";
import { ChatProjectRuns } from "../conversation/ChatProjectRuns";
import { Composer } from "../conversation/Composer";
import { CopyButton } from "../conversation/CopyButton";
import { sortConversations, titleOf } from "../conversation/groups";
import { MessageView } from "../conversation/Message";
import { useMode } from "../conversation/modes";
import { RenameField, Sidebar } from "../conversation/Sidebar";
import { TalkPanel } from "../conversation/TalkPanel";
import { Thread } from "../conversation/Thread";
import { useGreeting } from "../conversation/useGreeting";
import { useTalk } from "../conversation/useTalk";
import { BrainPanel } from "../core/BrainPanel";
import { usePaneWidth } from "../paneWidth";
import { Ide } from "./Ide";
import { MAX_MESSAGE_CHARS, MAX_TITLE_CHARS } from "../../electron/bridge";
import type { FilePreviewOut } from "../../electron/bridge";
import type { Appearance } from "../settings";
import type { VoidState } from "../useVoid";

type Attached = { path: string; name: string; kind: FilePreviewOut["kind"]; text: string | null };

function withAttachments(text: string, files: readonly Attached[]): string {
  const parts: string[] = [];
  if (text.trim()) parts.push(text.trim());
  for (const file of files) {
    parts.push(`Attached file: ${file.name}\nWorkspace path: ${file.path}`);
    if (file.text) {
      const used = parts.join("\n\n").length;
      const room = Math.max(0, MAX_MESSAGE_CHARS - used - 8);
      parts.push(file.text.slice(0, room));
    } else {
      parts.push(`[${file.kind} file saved in the VOID workspace]`);
    }
  }
  return parts.join("\n\n").slice(0, MAX_MESSAGE_CHARS);
}

const NEW = "new";
const SEARCH_DELAY_MS = 200;
const NO_MODELS: readonly string[] = [];

/** The one way into a new task from here: V.O.I.D. asks for the rest, one question at a time. */
const SCHEDULE = "Schedule a task";
const STARTERS = [
  { title: "Write a document", text: "Write a one-page Word document that explains how solar panels work." },
  { title: "Today's news", text: "What are the most important technology news stories today?" },
  { title: "PC briefing", text: "List my open windows and notifications, then say what needs attention and what can wait." },
  { title: "Compare two options", text: "Compare two options I name. Use public sources, list the sources, and finish with a short brief of which fits better and why." },
  { title: "Make a spreadsheet", text: "Make a spreadsheet for a monthly budget with income, rent, food, savings, and what is left over. Open it when it is ready." },
] as const;

export function Home({ state, appearance, setAppearance, visible, request, onOpenProjects }: {
  state: VoidState;
  appearance: Appearance;
  setAppearance: (patch: Partial<Appearance>) => void;
  visible: boolean;
  /** A task started from another screen; a new object sends it in a new chat. */
  request: { text: string } | null;
  onOpenProjects: () => void;
}) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [matches, setMatches] = useState<Conversation[] | null>(null);
  const [query, setQuery] = useState("");
  const [selected, setSelectedState] = useState<string | null>(null);
  const [store, setStore] = useState<EventStore>(new Map());
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [unread, setUnread] = useState<ReadonlySet<string>>(new Set());
  const [renaming, setRenaming] = useState(false);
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
    setRenaming(false);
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

  const reloadList = useCallback(() => {
    void window.void.listConversations().then((r) => {
      if (r.ok) setConversations(r.value);
    });
  }, []);
  const reloadRef = useRef(reloadList);
  reloadRef.current = reloadList;

  useEffect(
    () =>
      state.subscribe((e) => {
        setStore((s) => addEvents(s, [e]));
        const id = e.conversation_id;
        if (e.type === "model.stream.completed" && id && id !== selectedRef.current) setUnread((u) => new Set(u).add(id));
        // The ambient orb starts chats in another window. Reload so they appear in this list.
        if (chatListChanged(e)) reloadRef.current();
      }),
    [state.subscribe],
  );

  // The API can come up after this window does, so load the list whenever the event stream (re)connects.
  useEffect(() => {
    if (state.connection !== "connected") return;
    reloadList();
  }, [state.connection, reloadList]);

  // Coming back to Home after talking to the orb should show those chats.
  useEffect(() => {
    if (!visible || state.connection !== "connected") return;
    reloadList();
  }, [visible, state.connection, reloadList]);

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
      const files = spoken ? [] : attachmentsRef.current;
      const outgoing = spoken ? text.trim() : withAttachments(text, files);
      if (!outgoing || sending.current) return null;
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
        const r = await window.void.sendMessage(id, outgoing, {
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
        if (!spoken) setAttachments([]);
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
  const greeting = useGreeting(visible && selected === null && state.connection === "connected");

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
  const answer = useCallback((text: string) => void submit(text), [submit]);
  const toTasks = useRef(onOpenProjects);
  toTasks.current = onOpenProjects;
  const openTasks = useCallback(() => toTasks.current(), []);

  const speak = useCallback(
    (text: string) => {
      // Long research replies used to hit "speech text invalid" (4k cap). Speak in sentence chunks.
      const limit = 7_500;
      const chunks: string[] = [];
      if (text.length <= limit) {
        chunks.push(text);
      } else {
        const parts = text.match(/[^.!?]+[.!?]+|[^.!?]+$/g) ?? [text];
        let buf = "";
        for (const p of parts) {
          if ((buf + p).length > limit && buf) {
            chunks.push(buf.trim());
            buf = p;
          } else {
            buf += p;
          }
        }
        if (buf.trim()) chunks.push(buf.trim());
      }
      void (async () => {
        for (const chunk of chunks) {
          const r = await window.void.speak(chunk);
          if (!r.ok) {
            setNotice(r.error);
            return;
          }
        }
        void state.refresh();
      })();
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
  const artifactCount = new Set(
    messages.flatMap((m) => (m.steps ?? []).filter((s) => s.file && !s.image).map((s) => s.file!.path)),
  ).size;
  const [maxed, setMaxed] = useState(false);
  const history = usePaneWidth("void.history-width.v1", 256, 200, 420);
  const [workbench, setWorkbench] = useState<"chat" | "code">(() =>
    localStorage.getItem("void.workbench.v1") === "code" ? "code" : "chat",
  );
  const [codeFile, setCodeFile] = useState<string | null>(null);
  const [codeFiles, setCodeFiles] = useState<string[]>([]);
  const [ideCommand, setIdeCommand] = useState<string | null>(null);
  const clearIdeCommand = useCallback(() => setIdeCommand(null), []);
  const [attachments, setAttachments] = useState<Attached[]>([]);
  const attachmentsRef = useRef(attachments);
  attachmentsRef.current = attachments;
  const setModeView = (next: "chat" | "code") => {
    localStorage.setItem("void.workbench.v1", next);
    setWorkbench(next);
  };
  const openInCode = (path: string) => {
    setCodeFile(path);
    setCodeFiles([path]);
    setModeView("code");
  };
  const attachFiles = useCallback(async () => {
    const r = await window.void.pickFiles();
    if (!r.ok) {
      setNotice(r.error);
      return;
    }
    if (r.value.length === 0) return;
    setModeView("chat");
    setAttachments((cur) => {
      const seen = new Set(cur.map((f) => f.path));
      return [...cur, ...r.value.filter((f) => !seen.has(f.path)).map((f) => ({ path: f.path, name: f.name, kind: f.kind, text: f.text ?? null }))];
    });
  }, []);
  const openPicked = useCallback(async () => {
    const r = await window.void.pickFiles();
    if (!r.ok) {
      setNotice(r.error);
      return;
    }
    if (r.value.length === 0) return;
    const paths = r.value.map((f) => f.path);
    setCodeFiles(paths);
    setCodeFile(paths[0] ?? null);
    setModeView("code");
  }, []);
  useEffect(() => {
    const onMenu = (event: Event) => {
      const cmd = (event as CustomEvent<string>).detail;
      if (cmd === "view-chat") setModeView("chat");
      else if (cmd === "view-code") setModeView("code");
      else if (cmd === "attach-file") void attachFiles();
      else if (cmd === "open-file") void openPicked();
      else {
        setModeView("code");
        setIdeCommand(cmd);
      }
    };
    window.addEventListener("void-menu", onMenu);
    const onKey = (e: KeyboardEvent) => {
      if (!visible || !e.ctrlKey || e.shiftKey || e.altKey) return;
      if (e.key.toLowerCase() === "o") {
        e.preventDefault();
        void openPicked();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("void-menu", onMenu);
      window.removeEventListener("keydown", onKey);
    };
  }, [attachFiles, openPicked, visible]);
  useEffect(() => {
    const apply = (next: boolean) => setMaxed(next);
    const fallback = () =>
      apply(window.outerWidth >= screen.availWidth - 24 && window.outerHeight >= screen.availHeight - 24);
    if (typeof window.void?.windowMaximized === "function") {
      void window.void.windowMaximized().then((r) => {
        if (r.ok) apply(r.value);
        else fallback();
      });
      const off = window.void.onMaximized?.(apply);
      window.addEventListener("resize", fallback);
      return () => {
        off?.();
        window.removeEventListener("resize", fallback);
      };
    }
    fallback();
    window.addEventListener("resize", fallback);
    return () => window.removeEventListener("resize", fallback);
  }, []);
  useEffect(() => {
    void window.void.fitArtifacts(Boolean(visible && workbench === "chat" && artifactCount && !maxed));
  }, [visible, workbench, artifactCount, maxed]);
  const workbenchSwitch = (
        <div className="workbench-switch" role="tablist" aria-label="Chat or Code">
          <button type="button" role="tab" aria-selected={workbench === "chat"} className={workbench === "chat" ? "on" : ""} onClick={() => setModeView("chat")}>
            Chat
          </button>
          <button type="button" role="tab" aria-selected={workbench === "code"} className={workbench === "code" ? "on" : ""} onClick={() => setModeView("code")}>
            Code
          </button>
        </div>
  );
  const dock = (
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
          <ChatProjectRuns subscribe={state.subscribe} />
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
            attachments={attachments}
            onAttach={() => void attachFiles()}
            onDetach={(path) => setAttachments((cur) => cur.filter((f) => f.path !== path))}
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
        </div>
  );
  const chatPane = (
      <section className={empty ? "home-main empty" : "home-main"}>
        {workbenchSwitch}
        {empty ? (
          <div className="home-empty">
            <div className="home-empty-top">
              <div className="hero">
                <h1>{greeting.heading}</h1>
                {!chatAvailable ? (
                  <p className="muted">Waiting for the local model to be ready.</p>
                ) : (
                  greeting.hello && (
                    <p className="greeting">
                      <strong>{greeting.hello}</strong> {greeting.news ?? greeting.line}
                    </p>
                  )
                )}
              </div>
            </div>
            {dock}
            <div className="home-empty-more" tabIndex={0} role="region" aria-label="Ideas to start with">
              <div className="starters">
                <button type="button" className="starter" disabled={!chatAvailable || busy} onClick={() => void submit(SCHEDULE)}>
                  <strong>{SCHEDULE}</strong>
                  <span>I ask for the topic, the depth and the days, one question at a time. Answer here or by voice.</span>
                </button>
                {STARTERS.map((s) => (
                  <button key={s.title} type="button" className="starter" onClick={() => reuse(s.text)}>
                    <strong>{s.title}</strong>
                    <span>{s.text}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <>
            <header className="chat-head">
              {current && renaming ? (
                <RenameField
                  title={titleOf(current)}
                  onDone={(next) => {
                    setRenaming(false);
                    if (next && next !== titleOf(current)) void change(current.id, { title: next.slice(0, MAX_TITLE_CHARS) });
                  }}
                />
              ) : (
                <h1
                  title={current ? `${titleOf(current)} — double-click to rename` : undefined}
                  onDoubleClick={() => {
                    if (current) setRenaming(true);
                  }}
                >
                  {current ? titleOf(current) : "Chat"}
                </h1>
              )}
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
                  onAnswer={m.key === lastReply && !runId ? answer : undefined}
                  subscribe={state.subscribe}
                  onOpenTasks={openTasks}
                />
              ))}
            </Thread>
            {dock}
          </>
        )}
      </section>
  );

  return (
    <div
      className={`home${artifactCount && workbench === "chat" ? " has-artifact" : ""}${maxed ? " maxed" : " compact"}${workbench === "code" ? " code-mode" : ""}`}
      hidden={!visible}
      style={{ "--history-w": `${history.width}px` } as CSSProperties}
    >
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
        onResizeStart={history.onResizeStart}
      />
      {workbench === "code" ? (
        <Ide
          openPath={codeFile}
          openPaths={codeFiles}
          menuCommand={ideCommand}
          onMenuHandled={clearIdeCommand}
          switcher={workbenchSwitch}
        />
      ) : (
        chatPane
      )}
      {visible && workbench === "chat" && artifactCount > 0 && (
        <ArtifactRail steps={messages.flatMap((m) => m.steps ?? [])} onOpenCode={openInCode} />
      )}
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
            greeting={talk.greeting}
            onStart={startTalk}
            onInterrupt={talk.interrupt}
            onEnd={() => talk.end()}
          />
        </BrainPanel>
      )}
    </div>
  );
}
