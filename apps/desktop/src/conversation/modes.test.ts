import { afterEach, expect, it, vi } from "vitest";
import { usualMode } from "./modes";

afterEach(() => vi.unstubAllGlobals());

const saved = (value: string | null) => vi.stubGlobal("localStorage", { getItem: () => value });

it("starts in Quick only on a PC without a graphics card, and only until something is chosen", () => {
  saved(null);
  expect([usualMode(undefined), usualMode(false), usualMode(true)]).toEqual(["balanced", "balanced", "quick"]);
  saved("deep");
  expect(usualMode(true)).toBe("deep");
  saved("something else");
  expect(usualMode(false)).toBe("balanced");
});
