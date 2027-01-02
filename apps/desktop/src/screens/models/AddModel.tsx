import type { LookOut, SuiteOut } from "@void/contracts";
import { useRef, useState, type DragEvent } from "react";
import type { BridgeResult } from "../../../electron/bridge";
import { size, Work } from "../work";

const WHAT: Record<LookOut["kind"], string> = {
  language: "Language model",
  store: "Ollama folder",
  pictures: "Pictures and videos",
  hearing: "Listening",
  voice: "Speaking",
  voiceprint: "Knowing voices",
  unknown: "Not usable",
};

/** A place on this PC, and not the name of a model on the internet. */
export function isPlace(text: string): boolean {
  return /^["']?([a-z]:[\\/]|%\w+%|\\\\)/i.test(text.trim());
}

interface Props {
  has: SuiteOut;
  take: (r: BridgeResult<SuiteOut>) => void;
  /** Models whose progress is shown in a list of their own. */
  listed: string[];
}

/** One field for every way to add a model: a file, a folder, or a name to fetch. V.O.I.D. finds out what it is. */
export function AddModel({ has, take, listed }: Props) {
  const [text, setText] = useState("");
  const [seen, setSeen] = useState<LookOut | null>(null);
  const [looking, setLooking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const last = useRef(0);
  const adding = has.adding;
  const fetching = has.work && !has.work.finished ? has.work : null;
  const busy = (adding && !adding.finished) || fetching !== null;
  const place = isPlace(text);

  const look = (path: string) => {
    setText(path);
    setSeen(null);
    setError(null);
    if (!isPlace(path)) return;
    const mine = ++last.current;
    setLooking(true);
    void window.void.lookAtModel(path).then((r) => {
      if (mine !== last.current) return;
      setLooking(false);
      if (r.ok) setSeen(r.value);
      else setError(r.error);
    });
  };
  const choose = (pick: () => Promise<BridgeResult<string | null>>) =>
    void pick().then((r) => {
      if (!r.ok) setError(r.error);
      else if (r.value) look(r.value);
    });
  const done = (r: BridgeResult<SuiteOut>) => {
    if (r.ok) {
      setText("");
      setSeen(null);
      setError(null);
      take(r);
    } else setError(r.error);
  };
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    const file = e.dataTransfer.files[0];
    const path = file ? window.void.pathOf(file) : "";
    if (path) look(path);
  };

  return (
    <form
      className={over ? "model-add over" : "model-add"}
      aria-label="Add a model"
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      onSubmit={(e) => {
        e.preventDefault();
        if (!text.trim() || busy) return;
        if (!place) void window.void.fetchModel(text.trim()).then(done);
        else if (seen && seen.kind !== "unknown") void window.void.addModel(text.trim()).then(done);
        else look(text);
      }}
    >
      <label htmlFor="add-model">Add a model</label>
      <div className="model-add-line">
        <input
          id="add-model"
          value={text}
          maxLength={1000}
          spellCheck={false}
          placeholder={"Drop a file or folder here, or type a path or a name such as qwen3:14b"}
          onChange={(e) => {
            last.current += 1;
            setText(e.target.value);
            setSeen(null);
            setLooking(false);
            setError(null);
          }}
        />
        <button type="button" className="hud-btn" onClick={() => choose(window.void.pickModelFile)}>
          Choose a file
        </button>
        <button type="button" className="hud-btn" onClick={() => choose(window.void.pickFolder)}>
          Choose a folder
        </button>
      </div>
      {looking && <p className="muted">Looking at it{"\u2026"}</p>}
      {seen && (
        <p className={seen.kind === "unknown" ? "notice-inline" : "model-seen"}>
          <strong>{seen.kind === "unknown" ? seen.title : `${WHAT[seen.kind]}: ${seen.title}`}</strong>
          {seen.detail && ` (${seen.detail})`}
          {seen.size > 0 && `, ${size(seen.size)}`}
          {seen.others.length > 0 && `. ${seen.others.length} more in this folder: add them one by one as files.`}
        </p>
      )}
      {text.trim() !== "" && !(seen && seen.kind === "unknown") && (
        <button type="submit" className="primary small" disabled={busy || looking || (!place && !has.reachable)}>
          {!place ? "Get it from the internet" : seen ? "Add it" : "Look at it"}
        </button>
      )}
      {adding && !adding.finished && <Work work={{ ...adding, what: `Adding ${adding.what}` }} stop={() => void window.void.stopModelWork().then(take)} />}
      {adding?.finished && !text && (adding.error ? <p className="notice-inline" role="alert">{adding.error}</p> : <p className="hint">{adding.note}</p>)}
      {fetching && !listed.includes(fetching.model) && (
        <Work work={{ ...fetching, what: fetching.model }} stop={() => void window.void.cancelFetch().then(take)} />
      )}
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
      <p className="hint">
        V.O.I.D. finds out what it is and where it belongs. A file stays where it is. A language model on the drive of your Ollama folder
        takes no second room, from another drive it is copied there. A name is fetched from Ollama&apos;s library or from Hugging Face
        (hf.co/maker/model-GGUF:Q4_K_M), under its maker&apos;s licence.
      </p>
    </form>
  );
}
