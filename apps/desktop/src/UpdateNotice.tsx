import { useState } from "react";
import type { UpdatesOut } from "@void/contracts";
import { useStore } from "./store";
import {
  chooseUpdate,
  leaveAndUpdate,
  lookDaily,
  lookedAt,
  lookForUpdates,
  updateFault,
  updateNews,
  updates,
  updateSeen,
  type Choice,
} from "./updates";

/** Update now, when V.O.I.D. closes, or later. `runs` is what "now" would stop. */
function Choices({ u, runs }: { u: UpdatesOut; runs: number }) {
  const [sure, setSure] = useState(false);
  const [sent, setSent] = useState(false);
  const pick = (when: Choice) => {
    setSent(true);
    void chooseUpdate(when).finally(() => setSent(false));
  };
  const busy = runs > 0 && !sure;
  return (
    <>
      {u.when === "now" && u.state === "ready" ? (
        <button type="button" className="primary small" onClick={leaveAndUpdate}>
          Close and update
        </button>
      ) : (
        u.when !== "now" && (
          <button type="button" className="primary small" disabled={sent} onClick={() => (busy ? setSure(true) : pick("now"))}>
            {sure && runs > 0 ? "Stop it and update" : "Update now"}
          </button>
        )
      )}
      {u.when === "" && (
        <button type="button" className="ghost small" disabled={sent} onClick={() => pick("close")}>
          When I close V.O.I.D.
        </button>
      )}
      <button type="button" className="ghost small" disabled={sent} onClick={() => pick("later")}>
        {u.when === "" ? "Later" : "Not now"}
      </button>
      {sure && runs > 0 && <span className="update-note">V.O.I.D. is at work right now. Updating stops that.</span>}
    </>
  );
}

/** The line under the top bar: a new version, how far it is, and how the last update went. */
export function UpdateBanner({ runs }: { runs: number }) {
  const u = useStore(updates);
  const fault = useStore(updateFault);
  const [read, setRead] = useState("");
  const [open, setOpen] = useState(false);
  const news = updateNews(u);
  if (!u || !news || (u.when === "close" && read === u.new_version && !u.last)) return null;
  const choosing = !u.last && (u.asks || u.when !== "");
  return (
    <div className={`banner update ${u.last && !u.last.ok ? "error" : ""}`} role="status">
      <span className="update-said">{news}</span>
      {u.last ? (
        <button type="button" className="ghost small" onClick={() => void updateSeen()}>
          OK
        </button>
      ) : u.when === "close" ? (
        <button type="button" className="ghost small" onClick={() => setRead(u.new_version)}>
          OK
        </button>
      ) : (
        choosing && <Choices u={u} runs={runs} />
      )}
      {(u.last?.ok || (choosing && u.notes)) && (
        <button type="button" className="ghost small" aria-expanded={open} onClick={() => (u.last ? window.open(u.page) : setOpen(!open))}>
          What is new
        </button>
      )}
      {fault && <span className="update-note bad">{fault}</span>}
      {open && !u.last && choosing && <pre className="update-notes">{u.notes}</pre>}
    </div>
  );
}

/** The same in Settings, with the way to look at once. */
export function UpdateSettings({ runs }: { runs: number }) {
  const u = useStore(updates);
  const fault = useStore(updateFault);
  if (!u) return <p className="muted">Unavailable while the API is unreachable.</p>;
  const found = u.state !== "current";
  return (
    <>
      <dl className="kv">
        <div className="kv-row">
          <dt>This version</dt>
          <dd>{u.version}</dd>
        </div>
        <div className="kv-row">
          <dt>Newest version</dt>
          <dd>
            {found ? `${u.new_version}${u.when === "close" ? ", is installed when you close V.O.I.D." : ""}` : u.looked_at ? "you have it" : "not looked yet"}
            <span className="muted"> (looked {lookedAt(u.looked_at)})</span>
          </dd>
        </div>
      </dl>
      <div className="update-acts">
        {found && <Choices u={u} runs={runs} />}
        <button type="button" className="ghost small" disabled={u.looking} onClick={() => void lookForUpdates()}>
          {u.looking ? "Looking…" : "Look for updates"}
        </button>
        <a className="ghost small" href={u.page} target="_blank" rel="noreferrer">
          All versions
        </a>
      </div>
      {(fault || u.problem) && (
        <p className="notice-inline" role="alert">
          {fault || u.problem}
        </p>
      )}
      <label className="check">
        <input type="checkbox" checked={u.look_daily} onChange={(e) => void lookDaily(e.target.checked)} />
        Look for new versions once a day
      </label>
      <p className="hint">
        V.O.I.D. asks its page on GitHub and sends nothing about you or this PC. Nothing is installed unless you choose it. Your chats are saved first, and
        the old version comes back if something goes wrong.
      </p>
    </>
  );
}
