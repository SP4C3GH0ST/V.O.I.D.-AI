/** Everyday jobs run from chat. This screen only points there. */
export function Tools({ onAsk }: { onAsk: (text: string) => void }) {
  return (
    <div className="screen">
      <header className="screen-head">
        <h1>Tools</h1>
        <p className="muted">
          Spreadsheets, documents, notes, screenshots, web search, and news all run from chat. Ask in your own
          words. VOID asks before it writes or saves. New files never replace old ones.
        </p>
      </header>
      <section className="card">
        <h2>Ask in chat</h2>
        <p className="muted">Open a new chat and say what you want. For example: make a spreadsheet, write a document, or search the web.</p>
        <div className="hud-actions">
          <button type="button" className="hud-btn" onClick={() => onAsk("What can you do with files, search, and screenshots?")}>
            Ask what chat can do
          </button>
        </div>
      </section>
    </div>
  );
}
