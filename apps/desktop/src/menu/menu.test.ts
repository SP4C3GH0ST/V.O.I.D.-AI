import { describe, expect, it } from "vitest";
import { combo, everyItem, fits, type Entry } from "./items";

const key = (over: Partial<KeyboardEvent>) => combo({ ctrlKey: false, shiftKey: false, altKey: false, key: "", code: "", ...over });

describe("keys", () => {
  it("are written the way the menus write them", () => {
    expect(key({ ctrlKey: true, key: "s", code: "KeyS" })).toBe("Ctrl+S");
    expect(key({ ctrlKey: true, shiftKey: true, key: "F", code: "KeyF" })).toBe("Ctrl+Shift+F");
    expect(key({ ctrlKey: true, shiftKey: true, key: "~", code: "Backquote" })).toBe("Ctrl+Shift+`");
    expect(key({ key: "F5", code: "F5" })).toBe("F5");
    expect(key({ ctrlKey: true, altKey: true, key: "ArrowUp", code: "ArrowUp" })).toBe("Ctrl+Alt+Up");
  });
  it("follow the letter on other keyboards", () => {
    // On a French keyboard the letter A is where Q is.
    expect(key({ ctrlKey: true, key: "a", code: "KeyQ" })).toBe("Ctrl+A");
  });
});

describe("looking for a name", () => {
  it("finds letters in order, whole words first", () => {
    expect(fits("idx", "src/index.html")).toBeGreaterThan(0);
    expect(fits("xyz", "src/index.html")).toBe(0);
    expect(fits("style", "style.css")).toBeGreaterThan(fits("style", "docs/old-lifestyle.md"));
    expect(fits("", "anything")).toBeGreaterThan(0);
  });
});

it("every command is reachable, also in submenus", () => {
  const menu: Entry[] = [{ label: "Theme", items: [{ label: "Amber" }, null, { label: "Cyan" }] }, null, { label: "Save", keys: "Ctrl+S" }];
  expect([...everyItem(menu, "View")].map((x) => x.name)).toEqual(["View: Theme: Amber", "View: Theme: Cyan", "View: Save"]);
});
