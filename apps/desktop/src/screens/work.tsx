export const size = (bytes: number) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`);

/** How far something long is, with a way to stop it. */
export function Work({ work, stop, unit = "bytes" }: { work: { what?: string; done: number; total: number }; stop: () => void; unit?: "bytes" | "percent" }) {
  const what = work.what ?? "Fetching";
  const percent = work.total > 0 ? Math.min(100, Math.floor((work.done / work.total) * 100)) : 0;
  return (
    <div className="picture-work">
      <div className="bar" role="progressbar" aria-label={what} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
        <i style={{ width: `${percent}%` }} />
      </div>
      <span className="hint">{work.total === 0 ? "Starting\u2026" : unit === "percent" ? `${percent} %` : `${size(work.done)} of ${size(work.total)}`}</span>
      <button type="button" className="hud-btn" onClick={stop}>
        Stop
      </button>
    </div>
  );
}
