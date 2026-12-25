import { describe, expect, it } from "vitest";
import type { Conversation } from "@void/contracts";
import { groupConversations, sortConversations } from "./groups";
import { modeLabel } from "./modes";

const NOW = new Date(2026, 11, 24, 1, 0, 0);

function conv(id: string, at: Date, pinned = false): Conversation {
  return { id, principal_id: "owner", runtime_session_ref: id, title: id, pinned, created_at: at.toISOString(), updated_at: at.toISOString() };
}

describe("conversation list", () => {
  it("groups by local calendar day, pinned first", () => {
    const items = [
      conv("pin", new Date(2026, 0, 1), true),
      conv("today", new Date(2026, 11, 24, 0, 5)),
      conv("yesterday", new Date(2026, 11, 23, 23, 55)),
      conv("week", new Date(2026, 11, 18)),
      conv("old", new Date(2026, 10, 1)),
    ];
    expect(groupConversations(items, NOW).map((g) => [g.label, g.items.map((c) => c.id)])).toEqual([
      ["Pinned", ["pin"]],
      ["Today", ["today"]],
      ["Yesterday", ["yesterday"]],
      ["Previous 7 days", ["week"]],
      ["Older", ["old"]],
    ]);
  });

  it("sorts like the API", () => {
    const a = conv("a", new Date(2026, 1, 1));
    const b = conv("b", new Date(2026, 1, 2));
    const p = conv("p", new Date(2026, 0, 1), true);
    expect(sortConversations([a, b, p]).map((c) => c.id)).toEqual(["p", "b", "a"]);
  });

  it("labels replies with the mode that produced them", () => {
    expect(modeLabel("ollama/gemma4:12b", false)).toBe("Quick · gemma4:12b");
    expect(modeLabel("ollama/qwen3:14b", true)).toBe("Balanced · qwen3:14b");
    expect(modeLabel("ollama/qwen3:8b", true, true)).toBe("Deep · qwen3:8b");
    expect(modeLabel("ollama/qwen3:8b", undefined)).toBe("qwen3:8b");
    expect(modeLabel(undefined, true)).toBeNull();
  });
});
