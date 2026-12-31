import { useEffect, useState } from "react";
import type { VoidEvent } from "@void/contracts";
import type { VoidState } from "./useVoid";

type Tag = {
  id: string;
  label: string;
  preview: string;
  category: string;
};

const HOLD_MS = 4200;

function categoryFrom(ev: VoidEvent): { label: string; category: string; preview: string } | null {
  if (ev.type !== "memory.updated") return null;
  const p = (ev.payload ?? {}) as Record<string, unknown>;
  const raw = String(p.category ?? "").toLowerCase() || inferCategory(p);
  const category = raw || "memory";
  const label = String(p.label ?? (category === "memory" ? "Memory updated" : `${category} memory updated`)).toUpperCase();
  const preview = String(p.preview ?? p.scope ?? p.action ?? "").slice(0, 140);
  return { label, category, preview };
}

function inferCategory(p: Record<string, unknown>): string {
  const scope = String(p.scope ?? "").toLowerCase();
  const kind = String(p.kind ?? "").toLowerCase();
  const action = String(p.action ?? "").toLowerCase();
  if (action === "speech" || scope.includes("speech") || kind === "speech") return "speech";
  if (scope.includes("voice")) return "voice";
  if (scope === "routine" || kind === "routine" || scope.includes("workflow")) return "workflow";
  if (scope.includes("research") || kind === "research") return "research";
  if (scope.startsWith("agent") || String(p.source ?? "") === "agent") return "agentic";
  return "memory";
}

/** Small floating tags when anything lands in Postgres memory / speech lexicon. */
export function MemoryTags({ state }: { state: VoidState }) {
  const [tags, setTags] = useState<Tag[]>([]);

  useEffect(() => {
    return state.subscribe((ev) => {
      const hit = categoryFrom(ev);
      if (!hit) return;
      const id = `${ev.seq}-${hit.category}`;
      setTags((prev) => [{ id, ...hit }, ...prev.filter((t) => t.id !== id)].slice(0, 5));
      window.setTimeout(() => {
        setTags((prev) => prev.filter((t) => t.id !== id));
      }, HOLD_MS);
    });
  }, [state.subscribe]);

  if (tags.length === 0) return null;

  return (
    <section className="memory-tags" aria-live="polite" aria-label="Memory updates">
      {tags.map((t) => (
        <div key={t.id} className={`memory-tag memory-hud cat-${t.category}`} role="status">
          <span className="memory-tag-hud">VOID // MEM</span>
          <span className="memory-tag-label">{t.label}</span>
          {t.preview ? <span className="memory-tag-preview">{t.preview}</span> : null}
        </div>
      ))}
    </section>
  );
}
