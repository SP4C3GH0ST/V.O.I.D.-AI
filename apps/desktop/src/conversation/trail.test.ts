import { describe, expect, it } from "vitest";
import type { ChatMessage, ToolStep, TrailItem } from "../chat";
import { blocksOf, duration, nowDoing, pastTense, settle, splitAttachments, thoughtSeconds, trailSummary } from "./trail";
import { headingAt } from "./useGreeting";
import { heardAs } from "./useTalk";

const step = (tool: string, more: Partial<ToolStep> = {}): ToolStep => ({
  id: tool,
  tool,
  label: "Searching the web",
  target: "",
  state: "ok",
  summary: "",
  output: "",
  image: false,
  sources: [],
  ...more,
});
const thought = (seconds: number | null): TrailItem => ({ kind: "thought", key: `t${seconds}`, text: "hm", seconds, startedAt: 0 });

describe("the folded line above a reply", () => {
  it("counts the same kind of work once and says the rest in plain words", () => {
    const file = { name: "report.docx", path: "report.docx", location: "" };
    expect(trailSummary({ steps: [step("web_search"), step("read_page"), step("read_page"), step("web_search")] })).toBe(
      "Searched the web and read 2 pages",
    );
    expect(trailSummary({ steps: [step("create_document", { file })] })).toBe("Made report.docx");
    expect(trailSummary({ steps: [step("open_app", { target: "Notepad" }), step("screen_see"), step("screen_click")] })).toBe(
      "Opened Notepad and worked on the screen",
    );
    expect(trailSummary({ steps: [step("something_new", { label: "Taking a note" })] })).toBe("Took a note");
  });

  it("keeps a long list short", () => {
    const steps = ["web_search", "read_page", "remember", "run_python", "open_app"].map((t) => step(t));
    expect(trailSummary({ steps })).toBe("Searched the web, read a page and 3 more steps");
  });

  it("falls back to the time it thought, and is empty when nothing was done", () => {
    expect(trailSummary({ trail: [thought(4), thought(0.5)] })).toBe("Thought for 5 s");
    expect(trailSummary({ trail: [thought(0.2)] })).toBe("Thought for a moment");
    expect(trailSummary({ steps: [step("load_model")] })).toBe("Loaded the model");
    expect(trailSummary({})).toBe("");
    expect(thoughtSeconds({})).toBeNull();
    expect([duration(0.4), duration(59), duration(135)]).toEqual(["1 s", "59 s", "2 min 15 s"]);
  });

  it("speaks of finished work in the past", () => {
    for (const [now, then] of [
      ["Searching the web", "Searched the web"],
      ["Reading the page", "Read the page"],
      ["Stopping it", "Stopped it"],
      ["Moving a file", "Moved a file"],
      ["Screenshot", "Screenshot"],
    ]) {
      expect(pastTense(now!)).toBe(then);
    }
  });
});

describe("what it does right now", () => {
  const doing = (m: Partial<ChatMessage>) => nowDoing(m);

  it("names the running tool and what it works on", () => {
    const running = step("web_search", { state: "running", target: "tide tables" });
    expect(doing({ trail: [{ kind: "step", key: "a", step: running }] })).toBe("Searching the web: tide tables…");
    expect(doing({ trail: [{ kind: "step", key: "a", step: { ...running, target: "x".repeat(60) } }] })).toBe("Searching the web…");
    expect(doing({ trail: [{ kind: "step", key: "a", step: step("web_search") }] })).toBe("Working out the next step…");
  });

  it("covers thinking, stages and waiting", () => {
    expect(doing({ trail: [thought(null)] })).toBe("Thinking…");
    expect(doing({ stage: "Working out what this needs..." })).toBe("Working out what this needs…");
    expect(doing({ status: "queued" })).toBe("Queued…");
    expect(doing({ status: "running" })).toBe("One moment…");
  });
});

describe("drawing a growing answer", () => {
  it("cuts between paragraphs and never inside code or a list", () => {
    expect(blocksOf("One.\n\nTwo.\n\nThree.")).toEqual(["One.\n", "Two.\n", "Three."]);
    const code = "```js\na\n\nb\n```";
    expect(blocksOf(code)).toEqual([code]);
    const list = "- one\n\n- two\n\n  more";
    expect(blocksOf(list)).toEqual([list]);
    expect(blocksOf("See [it][1].\n\nMore.\n\n[1]: https://example.com")).toHaveLength(1);
    for (const text of ["a\n\nb\n\n- c\n- d\n\ne", "# H\n\n```\nx\n\ny\n```\n\nz"]) expect(blocksOf(text).join("\n")).toBe(text);
  });

  it("closes marks that are still being written", () => {
    expect(settle("This is **bo")).toBe("This is **bo**");
    expect(settle("This is **")).toBe("This is ");
    expect(settle("This is **bold*")).toBe("This is **bold**");
    expect(settle("Run `npm")).toBe("Run `npm`");
    expect(settle("See [the page](https://exa")).toBe("See the page");
    expect(settle("Done **here**.")).toBe("Done **here**.");
    expect(settle("```js\nconst a = `")).toBe("```js\nconst a = `");
  });
});

describe("what the owner wrote", () => {
  it("is shown apart from the files sent along", () => {
    const sent = "Read this\n\nAttached file: plan.txt\nWorkspace path: uploads/plan.txt";
    expect(splitAttachments(sent)).toEqual({ said: "Read this", files: ["plan.txt"] });
    expect(splitAttachments("Just words")).toEqual({ said: "Just words", files: [] });
  });
});

describe("talking", () => {
  it("keeps quiet on a hush, ends on goodbye, and sends everything that needs an answer", () => {
    for (const text of ["stop", "Okay, stop.", "shut up", "be quiet please", "thanks", "okay"]) expect(heardAs(text, null)).toBe("ignore");
    for (const text of ["stop listening", "goodbye", "Thank you, bye.", "end the conversation"]) expect(heardAs(text, null)).toBe("end");
    for (const text of ["that will be all", "stop the music", "what time is it"]) expect(heardAs(text, null)).toBe("send");
  });

  it("takes a short word as the answer when V.O.I.D. asked something", () => {
    for (const text of ["okay", "stop", "thanks"]) expect(heardAs(text, "setup")).toBe("send");
    expect(heardAs("goodbye", "setup")).toBe("end");
  });
});

describe("after a question in ordinary talk", () => {
  it("takes okay and thanks as an answer, and still goes quiet when told to", () => {
    for (const text of ["okay", "ok, thanks", "yes please", "please"]) expect(heardAs(text, "question")).toBe("send");
    for (const text of ["stop", "okay stop", "shut up", "be quiet"]) expect(heardAs(text, "question")).toBe("ignore");
  });
});

describe("the heading of an empty chat", () => {
  it("follows the time of day", () => {
    const at = (hour: number) => headingAt(new Date(2026, 5, 1, hour, 30));
    expect([at(2), at(9), at(13), at(18), at(22)].map((h) => h.replace("What's on your mind ", ""))).toEqual([
      "tonight?",
      "this morning?",
      "this afternoon?",
      "this evening?",
      "tonight?",
    ]);
  });
});
