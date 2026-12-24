/** Full-window gate while chat and speech models load from disk. */

export function LoadingScreen({ detail, warming }: { detail: string; warming: readonly string[] }) {
  const lines = [
    detail || "Loading models",
    ...(warming.length ? warming.map((m) => `Warming ${m}`) : []),
    "Speech recognition",
    "Chat model",
  ];
  return (
    <div className="boot-gate" role="status" aria-live="polite" data-testid="boot-loading">
      <div className="boot-card">
        <div className="boot-mark" aria-hidden />
        <h1>V.O.I.D.</h1>
        <p className="boot-detail">{detail || "Loading models…"}</p>
        <ul className="boot-list">
          {lines.slice(0, 4).map((line) => (
            <li key={line}>
              <span className="boot-dot" aria-hidden />
              {line}
            </li>
          ))}
        </ul>
        <p className="muted boot-hint">Models on a slow disk can take a minute the first time.</p>
      </div>
    </div>
  );
}
