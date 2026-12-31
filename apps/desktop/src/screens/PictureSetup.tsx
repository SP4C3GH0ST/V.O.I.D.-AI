import type { PictureModelOut, PicturesOut } from "@void/contracts";
import { useState } from "react";
import type { BridgeResult } from "../../electron/bridge";
import { size, Work } from "./work";

/** The program that makes the pictures, and whether it is here. */
export function PictureEngine({ has }: { has: PicturesOut }) {
  const { engine } = has;
  if (!has.supported) return <p className="muted">Pictures are not available on this system yet.</p>;
  return (
    <p className="hint">
      Pictures and videos are made on this PC with{" "}
      <a href={engine.page} target="_blank" rel="noreferrer">
        {engine.name}
      </a>{" "}
      {engine.version} ({engine.licence}), {engine.installed ? "which is ready" : `which is fetched with the first model, ${size(engine.size)}`}.
    </p>
  );
}

interface ModelProps {
  model: PictureModelOut;
  has: PicturesOut;
  take: (r: BridgeResult<PicturesOut>) => void;
  /** Only where it lies and moving it: the rest is told beside it. */
  only?: "place";
}

function state(m: PictureModelOut): string {
  if (!m.allowed) return "Its licence leaves this country out";
  if (m.ready) return m.used ? (m.kind === "video" ? "Ready, films your videos" : "Ready, paints your pictures") : "Ready";
  if (!m.fits) return `Slow here: made for a graphics card with ${m.card_gb} GB or more`;
  return m.to_fetch < m.size ? "Partly here" : "Not on this PC";
}

/** One picture or video model: what it is, and fetching it or bringing it to another drive. */
export function PictureModel({ model: m, has, take, only }: ModelProps) {
  const [target, setTarget] = useState("");
  const [error, setError] = useState<string | null>(null);
  const work = has.work?.model === m.id ? has.work : null;
  const busy = Boolean(has.work && !has.work.finished);
  const engineSize = has.engine.installed ? 0 : has.engine.size;
  const told = (r: BridgeResult<PicturesOut>) => {
    setError(r.ok ? null : r.error);
    if (r.ok) take(r);
  };
  const missing = m.to_fetch + engineSize;
  const fast = m.slow ? m.targets.filter((t) => !t.slow) : [];
  const places = m.to_fetch > 0 ? m.targets : m.own ? fast : m.targets;
  const to = places.find((t) => t.path === target) ?? places[0];
  const running = work && !work.finished ? work : null;
  const canFetch = missing > 0 && m.allowed;
  const noRoom = canFetch && m.to_fetch > 0 && places.length === 0;
  const canMove = m.to_fetch === 0 && !m.own && to !== undefined;
  const canCopy = m.to_fetch === 0 && m.own && to !== undefined;
  const acts = (
    <>
      {running ? (
        <Work work={running} stop={() => void window.void.cancelPictures().then(told)} />
      ) : (
        <>
          {(canFetch || canMove || canCopy) && to && places.length > 0 && (m.to_fetch > 0 || canMove || canCopy) && (
            <label className="picture-place">
              <span className="hud-label">{canCopy ? "Second copy on" : canMove ? "Move it to" : "Keep it in"}</span>
              <select value={to.path} aria-label={`Folder for ${m.name}`} onChange={(e) => setTarget(e.target.value)}>
                {places.map((t) => (
                  <option key={t.path} value={t.path}>
                    {t.path} ({size(t.free)} free{t.slow ? ", slow drive" : ""})
                  </option>
                ))}
              </select>
            </label>
          )}
          {canFetch && (
            <button type="button" className="hud-btn" disabled={busy || noRoom} aria-label={`Get ${m.name}`} onClick={() => void window.void.setUpPictures(m.id, target).then(told)}>
              Get it ({size(missing)})
            </button>
          )}
          {noRoom && <span className="hint">No drive on this PC has that much free.</span>}
          {canMove && (
            <button type="button" className="hud-btn" disabled={busy} onClick={() => void window.void.movePictures(m.id, to.path, false).then(told)}>
              Move it
            </button>
          )}
          {canCopy && (
            <button type="button" className="hud-btn" disabled={busy} onClick={() => void window.void.movePictures(m.id, to.path, true).then(told)}>
              Copy it to the fast drive
            </button>
          )}
          {canMove && <span className="hint">The program it came with will no longer find these files.</span>}
        </>
      )}
      {work?.finished && work.error && (
        <p className="notice-inline" role="alert">
          {work.error}
        </p>
      )}
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
    </>
  );
  if (only) return running || canMove || canCopy ? <div className="model-place">{acts}</div> : null;
  return (
    <li className="model-row" aria-label={m.name}>
      <div className="model-what">
        <strong>{m.name}</strong>
        <span className="muted">
          {m.kind === "video" ? "Videos" : "Pictures"} {"\u00b7"} {m.maker} {"\u00b7"} {size(m.size)}
        </span>
        <p>{m.about}.</p>
        <p className="hint">
          <a href={m.licence_url} target="_blank" rel="noreferrer">
            {m.licence}
          </a>
          {m.terms ? `. ${m.terms}` : ". Free for every use."}
        </p>
        {m.folder && <p className="hint">In {m.folder}</p>}
        {m.slow && <p className="hint">This drive is slow, so every picture or video takes minutes to start.</p>}
      </div>
      <div className="model-do">
        <span className={m.ready ? "model-state on" : "model-state"}>{state(m)}</span>
        {acts}
      </div>
    </li>
  );
}
