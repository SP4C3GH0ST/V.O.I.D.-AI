import type { SuiteOut } from "@void/contracts";
import { useCallback, useEffect, useState } from "react";
import type { BridgeResult } from "../../electron/bridge";
import { Work } from "./work";

const EVERY_MS = 1000;
const FITS: Record<SuiteOut["shelf"][number]["fits"], string> = {
  card: "Fits your graphics card",
  shared: "Runs partly in memory, so slower",
  no: "Too large for this PC",
};

/** Which language model does what on this PC, and getting more of them. Every open model Ollama can run will do. */
export function ModelSuite() {
  const [has, setHas] = useState<SuiteOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [other, setOther] = useState("");
  const take = useCallback((r: BridgeResult<SuiteOut>) => {
    if (r.ok) setHas(r.value);
    setError(r.ok ? null : r.error);
  }, []);
  useEffect(() => void window.void.modelSuite().then(take), [take]);
  const running = has?.work && !has.work.finished ? has.work : null;
  const working = running !== null;
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => void window.void.modelSuite().then(take), EVERY_MS);
    return () => clearInterval(timer);
  }, [working, take]);

  if (!has) return <p className="muted">{error ?? "Looking at this PC and its models\u2026"}</p>;
  const { pc, roles, shelf, work } = has;
  const get = (model: string) => void window.void.fetchModel(model).then(take);
  const failed = error ?? (work?.finished ? work.error : "");
  return (
    <div className="picture-setup">
      <p>
        {pc.card ? `${pc.card} with ${Math.round(pc.card_gb)} GB, ` : "No graphics card that counts, "}
        {Math.round(pc.memory_gb)} GB of memory. V.O.I.D. sets every model up for this PC by itself: how much it reads at once, what
        runs on the graphics card, and what it is used for.
      </p>
      {!has.reachable && <p className="notice-inline">Ollama does not answer, so the models cannot be shown. Start Ollama and open this page again.</p>}
      <div className="form-grid model-roles">
        {roles.map((r) => (
          <Role key={r.id} role={r} take={take} />
        ))}
      </div>
      <h3>More open models</h3>
      <ul className="model-list">
        {shelf.map((b) => (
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
              <span className={b.installed ? "model-state on" : "model-state"}>{b.installed ? "On this PC" : FITS[b.fits]}</span>
              {running?.model === b.id ? (
                <Work work={running} stop={() => void window.void.cancelFetch().then(take)} />
              ) : (
                !b.installed && (
                  <button type="button" className="hud-btn" disabled={working || !has.reachable} aria-label={`Get ${b.name}`} onClick={() => get(b.id)}>
                    Get it ({b.gb} GB)
                  </button>
                )
              )}
            </div>
          </li>
        ))}
      </ul>
      <form
        className="model-other"
        onSubmit={(e) => {
          e.preventDefault();
          if (other.trim()) get(other.trim());
        }}
      >
        <label htmlFor="other-model">Any other open model</label>
        <input id="other-model" value={other} maxLength={160} spellCheck={false} placeholder="qwen3:32b, or hf.co/maker/model-GGUF:Q4_K_M" onChange={(e) => setOther(e.target.value)} />
        <button type="submit" className="hud-btn" disabled={working || !other.trim() || !has.reachable}>
          Get it
        </button>
        <span className="hint">
          From Ollama&apos;s library or from Hugging Face. V.O.I.D. reads what the model can do and how much room it needs, and tunes itself
          to it. V.O.I.D. brings no model with it: its licence is between you and its maker.
        </span>
        {running && !shelf.some((b) => b.id === running.model) && (
          <Work work={{ ...running, what: running.model }} stop={() => void window.void.cancelFetch().then(take)} />
        )}
      </form>
      {failed && (
        <p className="notice-inline" role="alert">
          {failed}
        </p>
      )}
    </div>
  );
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
