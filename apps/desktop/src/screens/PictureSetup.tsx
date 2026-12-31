import type { PictureModelOut, PicturesOut } from "@void/contracts";
import { useCallback, useEffect, useState } from "react";
import type { BridgeResult } from "../../electron/bridge";
import { size, Work } from "./work";

const EVERY_MS = 1000;

/** The picture and video models: which are here, fetching one, and bringing it into V.O.I.D.'s own folder. */
export function PictureSetup() {
  const [has, setHas] = useState<PicturesOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const take = useCallback((r: BridgeResult<PicturesOut>) => {
    if (r.ok) setHas(r.value);
    setError(r.ok ? null : r.error);
  }, []);
  useEffect(() => void window.void.pictures().then(take), [take]);
  const running = has?.work && !has.work.finished ? has.work : null;
  const working = running !== null;
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => void window.void.pictures().then(take), EVERY_MS);
    return () => clearInterval(timer);
  }, [working, take]);

  if (!has) return <p className="muted">{error ?? "Looking for the picture models\u2026"}</p>;
  if (!has.supported) return <p className="muted">Pictures are not available on this system yet.</p>;
  const { engine } = has;
  return (
    <div className="picture-setup">
      <ul className="model-list">
        {has.models.map((m) => (
          <Model key={m.id} model={m} work={has.work?.model === m.id ? has.work : null} busy={working} engineSize={engine.installed ? 0 : engine.size} take={take} />
        ))}
      </ul>
      <p className="hint">
        All of them run on this PC with{" "}
        <a href={engine.page} target="_blank" rel="noreferrer">
          {engine.name}
        </a>{" "}
        {engine.version} ({engine.licence}), {engine.installed ? "which is ready" : `which is fetched with the first model, ${size(engine.size)}`}.
        V.O.I.D. brings no model with it: you fetch it from its maker, under its maker&apos;s licence.
      </p>
      {error && (
        <p className="notice-inline" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

interface ModelProps {
  model: PictureModelOut;
  work: PicturesOut["work"];
  busy: boolean;
  engineSize: number;
  take: (r: BridgeResult<PicturesOut>) => void;
}

function state(m: PictureModelOut): string {
  if (!m.allowed) return "Its licence leaves this country out";
  if (m.ready) return m.used ? (m.kind === "video" ? "Ready, films your videos" : "Ready, paints your pictures") : "Ready";
  if (!m.fits) return `Slow here: made for a graphics card with ${m.card_gb} GB or more`;
  return m.to_fetch < m.size ? "Partly here" : "Not on this PC";
}

function Model({ model: m, work, busy, engineSize, take }: ModelProps) {
  const [target, setTarget] = useState("");
  const missing = m.to_fetch + engineSize;
  const fast = m.slow ? m.targets.filter((t) => !t.slow) : [];
  const places = m.to_fetch > 0 ? m.targets : m.own ? fast : m.targets;
  const to = places.find((t) => t.path === target) ?? places[0];
  const running = work && !work.finished ? work : null;
  const canFetch = missing > 0 && m.allowed;
  const canMove = m.to_fetch === 0 && !m.own && to !== undefined;
  const canCopy = m.to_fetch === 0 && m.own && to !== undefined;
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
        {running ? (
          <Work work={running} stop={() => void window.void.cancelPictures().then(take)} />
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
              <button type="button" className="hud-btn" disabled={busy} aria-label={`Get ${m.name}`} onClick={() => void window.void.setUpPictures(m.id, target).then(take)}>
                Get it ({size(missing)})
              </button>
            )}
            {canMove && (
              <button type="button" className="hud-btn" disabled={busy} onClick={() => void window.void.movePictures(m.id, to.path, false).then(take)}>
                Move it
              </button>
            )}
            {canCopy && (
              <button type="button" className="hud-btn" disabled={busy} onClick={() => void window.void.movePictures(m.id, to.path, true).then(take)}>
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
      </div>
    </li>
  );
}
