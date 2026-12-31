import type { PicturesOut } from "@void/contracts";
import { useCallback, useEffect, useState } from "react";
import type { BridgeResult } from "../../electron/bridge";

const size = (bytes: number) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`);
const EVERY_MS = 1000;

/** The picture model: whether it is ready, fetching what is missing, and bringing it into V.O.I.D.'s own folder. */
export function PictureSetup() {
  const [has, setHas] = useState<PicturesOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [target, setTarget] = useState("");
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

  if (!has) return <p className="muted">{error ?? "Looking for the picture model\u2026"}</p>;
  const { model, engine, work, targets } = has;
  if (!has.supported) return <p className="muted">Pictures are not available on this system yet.</p>;
  const missing = (engine.installed ? 0 : engine.size) + model.to_fetch;
  const to = targets.find((t) => t.path === target) ?? targets[0];
  const needsPlace = model.to_fetch > 0 && !model.folder;
  const canMove = model.to_fetch === 0 && !model.own && to !== undefined;
  const done = running && running.total > 0 ? Math.min(100, Math.floor((running.done / running.total) * 100)) : 0;
  return (
    <div className="picture-setup">
      <dl className="kv">
        <div className="kv-row">
          <dt>Model</dt>
          <dd>
            {model.name} by {model.maker}. {model.about}{" "}
            <a href={model.licence_url} target="_blank" rel="noreferrer">
              {model.licence}
            </a>
          </dd>
        </div>
        <div className="kv-row">
          <dt>Files</dt>
          <dd>
            {model.to_fetch > 0
              ? `${size(model.to_fetch)} of ${size(model.size)} still to fetch`
              : `${size(model.size)}, complete, in ${model.folder}${model.own ? "" : " (another program\u2019s folder)"}`}
          </dd>
        </div>
        <div className="kv-row">
          <dt>Engine</dt>
          <dd>
            <a href={engine.page} target="_blank" rel="noreferrer">
              {engine.name}
            </a>{" "}
            {engine.version} ({engine.licence}), {engine.installed ? "ready" : `not here yet, ${size(engine.size)}`}
          </dd>
        </div>
      </dl>
      {model.slow && <p className="notice-inline">This drive is slow, so the first picture after a pause takes minutes to start.</p>}
      {running ? (
        <div className="picture-work">
          <div className="bar" role="progressbar" aria-label={running.what} aria-valuemin={0} aria-valuemax={100} aria-valuenow={done}>
            <i style={{ width: `${done}%` }} />
          </div>
          <span className="hint">
            {running.what}: {size(running.done)} of {size(running.total)}
          </span>
          <button type="button" className="hud-btn" onClick={() => void window.void.cancelPictures().then(take)}>
            Stop
          </button>
        </div>
      ) : (
        <>
          {(needsPlace || canMove) && to && (
            <label className="picture-place">
              <span className="hud-label">{canMove ? "Move the model to" : "Keep the model in"}</span>
              <select value={to.path} onChange={(e) => setTarget(e.target.value)}>
                {targets.map((t) => (
                  <option key={t.path} value={t.path}>
                    {t.path} ({size(t.free)} free{t.slow ? ", slow drive" : ""})
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="picture-acts">
            {missing > 0 && (
              <button type="button" className="hud-btn" onClick={() => void window.void.setUpPictures(needsPlace && to ? to.path : "").then(take)}>
                Fetch what is missing ({size(missing)})
              </button>
            )}
            {canMove && (
              <button type="button" className="hud-btn" onClick={() => void window.void.movePictures(to.path).then(take)}>
                Move it
              </button>
            )}
            {has.ready && <span className="hint">Ready. Ask for a picture in the chat.</span>}
          </div>
          {canMove && (
            <p className="hint">
              Once the model is in V.O.I.D.&apos;s own folder, the program it came with is no longer needed for pictures and will no
              longer find these files.
            </p>
          )}
        </>
      )}
      {(error ?? work?.error) && (
        <p className="notice-inline" role="alert">
          {error ?? work?.error}
        </p>
      )}
    </div>
  );
}
