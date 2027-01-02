import { afterEach, describe, expect, it, vi } from "vitest";
import type { UpdatesOut } from "@void/contracts";
import { chooseUpdate, lookedAt, percent, updateFault, updateNews, updates } from "./updates";

const base: UpdatesOut = {
  version: "0.8.34",
  state: "available",
  when: "",
  asks: true,
  new_version: "0.8.35",
  title: "",
  notes: "",
  page: "",
  done: 0,
  size: 200,
  looking: false,
  look_daily: true,
  looked_at: 0,
  problem: "",
  last: null,
};
const said = (more: Partial<UpdatesOut>) => updateNews({ ...base, ...more });

describe("the line about a new version", () => {
  it("asks once, and is quiet when there is nothing new or later was chosen", () => {
    expect(said({})).toBe("Version 0.8.35 of V.O.I.D. is here. You have 0.8.34.");
    expect(said({ asks: false })).toBeNull();
    expect(updateNews(null)).toBeNull();
  });

  it("says how far it is and what happens then", () => {
    expect(said({ when: "now", state: "fetching", done: 99 })).toMatch(/^Fetching version 0\.8\.35, 49 percent\. Then V\.O\.I\.D\. closes/);
    expect(said({ when: "now", state: "fetching", size: 0 })).toMatch(/^Fetching version 0\.8\.35\. Then/);
    expect(said({ when: "close", state: "ready" })).toBe("Version 0.8.35 is installed when you close V.O.I.D.");
    expect(percent({ ...base, done: 900 })).toBe(100);
  });

  it("tells how the last update went before anything else", () => {
    expect(said({ last: { version: "0.8.34", ok: true, message: "" } })).toBe("V.O.I.D. was updated to version 0.8.34.");
    expect(said({ last: { version: "0.8.35", ok: false, message: "No room." } })).toBe("The update to version 0.8.35 did not work. No room.");
    expect(said({ last: { version: "", ok: false, message: "It was cut off." } })).toBe("The update did not work. It was cut off.");
  });

  it("names the day it looked", () => {
    const now = new Date(2027, 0, 2, 18, 0);
    expect(lookedAt(0, now)).toBe("not yet");
    expect(lookedAt(new Date(2027, 0, 2, 14, 5).getTime() / 1000, now)).toMatch(/^today at /);
    expect(lookedAt(new Date(2026, 11, 30, 14, 5).getTime() / 1000, now)).toMatch(/^on .*30/);
  });
});

describe("choosing", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("closes the window once, when it was for now and all is there", async () => {
    const quit = vi.fn();
    let told: UpdatesOut = { ...base, when: "now", state: "fetching" };
    vi.stubGlobal("window", { void: { quit, chooseUpdate: () => Promise.resolve({ ok: true, value: told }) } });
    await chooseUpdate("now");
    expect(quit).not.toHaveBeenCalled();
    told = { ...told, state: "ready" };
    await chooseUpdate("now");
    await chooseUpdate("now");
    expect(quit).toHaveBeenCalledTimes(1);
    told = { ...told, when: "close" };
    await chooseUpdate("close");
    expect(quit).toHaveBeenCalledTimes(1);
  });

  it("shows why it did not work", async () => {
    updates.set(base);
    vi.stubGlobal("window", { void: { chooseUpdate: () => Promise.resolve({ ok: false, error: "needs 4 GB free" }) } });
    await chooseUpdate("now");
    expect(updateFault.get()).toBe("needs 4 GB free");
    expect(updates.get()?.state).toBe("available");
  });
});
