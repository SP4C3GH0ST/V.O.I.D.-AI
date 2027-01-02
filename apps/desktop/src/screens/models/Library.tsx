import type { ModelItemOut, NewestOut, PicturesOut, SuiteOut } from "@void/contracts";
import { useCallback, useEffect, useState } from "react";
import type { BridgeResult } from "../../../electron/bridge";
import { PictureEngine, PictureModel } from "../PictureSetup";
import { size, Work } from "../work";
import { AddModel } from "./AddModel";
import { Folders } from "./Folders";

const EVERY_MS = 1000;
const FITS: Record<ModelItemOut["fits"], string> = {
  card: "Fits your graphics card",
  shared: "Runs partly in memory, so slower",
  no: "Too large for this PC",
  "": "",
};
/** What V.O.I.D. would take comes first, then what runs best here. */
const first = (b: SuiteOut["shelf"][number]) => (b.advised.length > 0 ? 0 : { card: 1, shared: 2, no: 3 }[b.fits]);
const WORK: Record<string, string> = { chat: "talking", documents: "documents", code: "code", deep: "research", seeing: "seeing" };

/** Every model on this PC in one list: what it does, where it lies, how well it runs, and adding more. */
export function Library() {
  const [has, setHas] = useState<SuiteOut | null>(null);
  const [made, setMade] = useState<PicturesOut | null>(null);
  const [newest, setNewest] = useState<NewestOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const take = useCallback((r: BridgeResult<SuiteOut>) => {
    if (r.ok) setHas(r.value);
    setError(r.ok ? null : r.error);
  }, []);
  const takeMade = useCallback((r: BridgeResult<PicturesOut>) => {
    if (r.ok) setMade(r.value);
    else setError(r.error);
  }, []);
  useEffect(() => {
    void window.void.modelSuite().then(take);
    void window.void.pictures().then(takeMade);
    // Takes a few seconds the first time on a day, and nothing waits for it.
    void window.void.newestModels().then((r) => setNewest(r.ok ? r.value : { at: 0, models: [], error: "" }));
  }, [take, takeMade]);
  const fetching = Boolean(has?.work && !has.work.finished);
  const adding = Boolean(has?.adding && !has.adding.finished);
  const optimising = Boolean(has?.optimise && !has.optimise.finished);
  const painting = Boolean(made?.work && !made.work.finished);
  const working = fetching || adding || optimising || painting;
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => {
      void window.void.modelSuite().then(take);
      void window.void.pictures().then(takeMade);
    }, EVERY_MS);
    // What just ended can have brought a new model.
    return () => {
      clearInterval(timer);
      void window.void.modelSuite().then(take);
      void window.void.pictures().then(takeMade);
    };
  }, [working, take, takeMade]);

  if (!has) return <p className="muted">{error ?? "Looking at this PC and its models\u2026"}</p>;
  const { pc, items, roles, shelf, work, optimise } = has;
  const run = optimise && !optimise.finished ? optimise : null;
  const failed = error ?? (work?.finished ? work.error : "");
  const start = (models: string[]) => void window.void.optimiseModels(models).then(take);
  const missing = made?.supported ? made.models.filter((m) => !m.ready) : [];
  const wanted = shelf.filter((b) => !b.installed).sort((a, b) => first(a) - first(b));
  const fresh = newest?.models.filter((m) => !items.some((i) => i.id === m.id)) ?? [];
  const slow = [...new Set(items.filter((i) => i.slow).map((i) => i.path.slice(0, 2)))];
  return (
    <div className="picture-setup">
      <p>
        {pc.card ? `${pc.card} with ${Math.round(pc.card_gb)} GB, ` : "No graphics card that counts, "}
        {Math.round(pc.memory_gb)} GB of memory. V.O.I.D. sets every model up for this PC by itself. Optimise goes further: it tries each
        model out here, keeps the fastest settings, and finds out which one does which work best.
      </p>
      {!has.reachable && <p className="notice-inline">Ollama does not answer, so its models cannot be shown. Start Ollama and open this page again.</p>}
      <AddModel has={has} take={take} listed={[...shelf, ...fresh].map((m) => m.id)} />
      <div className="model-head">
        <h3>On this PC</h3>
        <button type="button" className="hud-btn" disabled={working || !items.some((i) => i.optimise)} onClick={() => start([])}>
          Optimise all
        </button>
      </div>
      {run && (
        <div className="model-run" role="status">
          <span>
            <strong>{nameOf(items, run.now) || "Getting ready"}</strong> {run.step}
          </span>
          <Work work={{ what: "Optimising", done: run.done, total: run.total }} unit="percent" stop={() => void window.void.stopModelWork().then(take)} />
          <span className="hint">A few minutes for each model, longer from a slow drive. It stops by itself when you ask V.O.I.D. something.</span>
        </div>
      )}
      {optimise?.finished && optimise.error && <p className="notice-inline">{optimise.error}</p>}
      {slow.length > 0 && (
        <p className="hint">
          {slow.join(" and ")} {slow.length === 1 ? "is a slow drive" : "are slow drives"}. The first use of a model on {slow.length === 1 ? "it" : "them"} takes a
          while to start.
        </p>
      )}
      {items.length === 0 ? (
        <p className="muted">No model is here yet. Add one above, or get one of those below.</p>
      ) : (
        <ul className="model-list" aria-label="Models on this PC">
          {items.map((i) => (
            <Row
              key={i.id}
              item={i}
              result={optimise?.results[i.id]}
              current={run?.now === i.id}
              disabled={working}
              optimise={() => start([i.id])}
              picture={made?.models.find((m) => m.id === i.id && m.ready)}
              made={made}
              takeMade={takeMade}
            />
          ))}
        </ul>
      )}
      <h3>Who does what</h3>
      <div className="form-grid model-roles">
        {roles.map((r) => (
          <Role key={r.id} role={r} take={take} />
        ))}
      </div>
      {wanted.length + missing.length > 0 && <h3>More open models</h3>}
      <ul className="model-list" aria-label="More open models">
        {wanted.map((b) => (
          <li key={b.id} className="model-row" aria-label={b.name}>
            <div className="model-what">
              <strong>{b.name}</strong>
              <span className="muted">
                {b.maker} {"\u00b7"} {b.gb} GB {"\u00b7"}{" "}
                <a href={b.licence_url} target="_blank" rel="noreferrer">
                  {b.licence}
                </a>
              </span>
              <p>
                {b.about}.{" "}
                <a href={b.page} target="_blank" rel="noreferrer">
                  About it
                </a>
              </p>
              {b.advised.length > 0 && <p className="hint">Best on this PC for: {b.advised.join(", ").toLowerCase()}.</p>}
            </div>
            <div className="model-do">
              <span className="model-state">{FITS[b.fits]}</span>
              {fetching && work?.model === b.id ? (
                <Work work={work} stop={() => void window.void.cancelFetch().then(take)} />
              ) : (
                <button
                  type="button"
                  className="hud-btn"
                  disabled={working || !has.reachable}
                  aria-label={`Get ${b.name}`}
                  onClick={() => void window.void.fetchModel(b.id).then(take)}
                >
                  Get it ({b.gb} GB)
                </button>
              )}
            </div>
          </li>
        ))}
        {made && missing.map((m) => <PictureModel key={m.id} model={m} has={made} take={takeMade} />)}
      </ul>
      {(!newest || newest.error || fresh.length > 0) && <h3>New, and not tried with V.O.I.D. yet</h3>}
      {!newest && <p className="muted">{"Looking in the library of Ollama\u2026"}</p>}
      {newest?.error && <p className="muted">{newest.error}</p>}
      {fresh.length > 0 && (
        <p className="hint">
          They came out after the ones above and fit this PC. Get one and press Optimise: then V.O.I.D. finds out whether it does better here than those
          you have, and uses it where it does.
        </p>
      )}
      <ul className="model-list" aria-label="New models">
        {fresh.map((m) => (
          <li key={m.id} className="model-row" aria-label={m.name}>
            <div className="model-what">
              <strong>{m.name}</strong>
              <span className="muted">
                {m.gb} GB {"\u00b7"} licence: {m.licence}
              </span>
              <p>
                {m.about}{" "}
                <a href={m.page} target="_blank" rel="noreferrer">
                  About it
                </a>
              </p>
              <p className="hint">Made for: {m.why}.</p>
            </div>
            <div className="model-do">
              <span className="model-state">{FITS.card}</span>
              {fetching && work?.model === m.id ? (
                <Work work={work} stop={() => void window.void.cancelFetch().then(take)} />
              ) : (
                <button
                  type="button"
                  className="hud-btn"
                  disabled={working || !has.reachable}
                  aria-label={`Get ${m.name}`}
                  onClick={() => void window.void.fetchModel(m.id).then(take)}
                >
                  Get it ({m.gb} GB)
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {made && <PictureEngine has={made} />}
      <p className="hint">V.O.I.D. brings no model with it: its licence is between you and its maker.</p>
      <details className="model-folders">
        <summary>Where V.O.I.D. looks</summary>
        <Folders />
      </details>
      {failed && (
        <p className="notice-inline" role="alert">
          {failed}
        </p>
      )}
    </div>
  );
}

const nameOf = (items: ModelItemOut[], id: string) => items.find((i) => i.id === id)?.name ?? "";

interface RowProps {
  item: ModelItemOut;
  /** One line about how optimising it went, while this window is open. */
  result: string | undefined;
  current: boolean;
  disabled: boolean;
  optimise: () => void;
  picture: PicturesOut["models"][number] | undefined;
  made: PicturesOut | null;
  takeMade: (r: BridgeResult<PicturesOut>) => void;
}

function Row({ item: i, result, current, disabled, optimise, picture, made, takeMade }: RowProps) {
  const marks = Object.entries(i.tuned?.marks ?? {});
  const said = i.tuned ? tuned(i) : (result ?? "");
  return (
    <li className="model-row" aria-label={i.name}>
      <div className="model-what">
        <strong>{i.name}</strong>
        <span className="muted">{[i.id !== i.name && i.optimise && i.kind === "talk" ? i.id : "", i.group, size(i.size), i.licence, ...i.can].filter(Boolean).join(" \u00b7 ")}</span>
        {i.used_for.length > 0 && <p>{i.used_for.join(", ")}.</p>}
        <button type="button" className="model-path" title="Show it in its folder" onClick={() => void window.void.showModel(i.path)}>
          {i.path}
        </button>
        {picture && made && (picture.targets.length > 0 || made.work?.model === picture.id) && <PictureModel model={picture} has={made} take={takeMade} only="place" />}
      </div>
      <div className="model-do">
        <span className={i.used_for.length > 0 ? "model-state on" : "model-state"}>{i.used_for.length > 0 ? "In use" : FITS[i.fits] || "Ready"}</span>
        {said && <span className="hint">{said}</span>}
        {marks.length > 0 && (
          <ul className="model-marks" aria-label={`What ${i.name} is good at`}>
            {marks.map(([role, mark]) => (
              <li key={role}>
                <span>{WORK[role] ?? role}</span>
                <span className="bar" aria-hidden>
                  <i style={{ width: `${Math.round(mark * 100)}%` }} />
                </span>
                <span>{Math.round(mark * 100)}</span>
              </li>
            ))}
          </ul>
        )}
        {i.optimise && (
          <button type="button" className="hud-btn" disabled={disabled} aria-label={`Optimise ${i.name}`} onClick={optimise}>
            {current ? "Working on it" : i.tuned ? "Optimise again" : "Optimise"}
          </button>
        )}
      </div>
    </li>
  );
}

function tuned(i: ModelItemOut): string {
  const t = i.tuned;
  if (!t) return "";
  if (i.kind !== "talk") return `Optimised: about ${Math.round(t.load_s)} seconds each`;
  // A token is about three quarters of an English word.
  return `Optimised: about ${Math.round(t.writes * 0.75)} words a second`;
}

function Role({ role, take }: { role: SuiteOut["roles"][number]; take: (r: BridgeResult<SuiteOut>) => void }) {
  const now = role.options.find((o) => o.id === role.now)?.name;
  const id = `role-${role.id}`;
  return (
    <>
      <label htmlFor={id}>{role.label}</label>
      <select id={id} value={role.choice} disabled={role.options.length === 0} onChange={(e) => void window.void.chooseModel(role.id, e.target.value).then(take)}>
        <option value="">{role.options.length === 0 ? "No model here can do this yet" : `V.O.I.D. picks${!role.choice && now ? ` (${now})` : ""}`}</option>
        {role.options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.name}
          </option>
        ))}
      </select>
    </>
  );
}
