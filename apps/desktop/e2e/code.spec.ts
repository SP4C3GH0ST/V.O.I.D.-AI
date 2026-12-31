import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import type { VoidBridge } from "../electron/bridge";
import { launchDesktop, setContentPixels, shot, TestApi, type Desktop } from "./harness";

// Code mode: what V.O.I.D. made opens with its files, a real terminal runs below, and suggestions wait for a yes.
test.describe.configure({ mode: "serial" });

const api = new TestApi(8775, "fixture");
let main: Desktop;
let root = "";

declare global {
  interface Window {
    void: VoidBridge;
  }
}

const PAGE = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <title>Shop</title>
    <link rel="stylesheet" href="style.css" />
  </head>
  <body>
    <h1 id="title">Coffee</h1>
    <script src="script.js"></script>
  </body>
</html>
`;

async function write(page: Page, file: string, text: string): Promise<string> {
  const r = await page.evaluate(([f, t]) => window.void.writeFile(f, t), [file, text] as const);
  if (!r.ok) throw new Error(r.error);
  return r.value.location;
}

test.beforeAll(async () => {
  await api.start();
  main = await launchDesktop(api);
  const { page } = main;
  root = path.dirname(await write(page, "shop/index.html", PAGE));
  await write(page, "shop/style.css", "body { background: rgb(10, 20, 30); color: white; }\n");
  await write(page, "shop/script.js", 'document.getElementById("title").textContent = "Coffee and cake";\n');
  await write(page, "shop/tools/count.py", 'print("counted", 6 * 7)\n');
  await write(page, "elsewhere/notes.md", "# Not part of the shop\n");
});

test.afterAll(async () => {
  await main?.app.close();
  await api.stop();
});

const tabs = (page: Page) => page.getByRole("tablist", { name: "Open files" }).getByRole("tab");
const tree = (page: Page) => page.getByRole("tree");

test("nothing open: folders, projects and what V.O.I.D. made", async () => {
  const { page } = main;
  await page.getByRole("tab", { name: "Code", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Code" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Open folder/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /notes\.md/ })).toBeVisible();
  await shot(page, "code-welcome");
});

test("something V.O.I.D. made opens with all its files, and the tree shows only its folder", async () => {
  const { page } = main;
  await page.getByRole("button", { name: /index\.html/ }).click();
  await expect(tabs(page)).toHaveCount(4);
  await expect(tabs(page)).toHaveText([/index\.html/, /index\.html/, /style\.css/, /script\.js/]);
  // The page itself is in front, and it runs with its own style and program.
  const frame = page.frameLocator('iframe[title="Preview of index.html"]');
  await expect(frame.locator("#title")).toHaveText("Coffee and cake");
  expect(await frame.locator("body").evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(10, 20, 30)");
  await expect(tree(page).getByRole("treeitem")).toHaveCount(4);
  await expect(tree(page)).not.toContainText("notes.md");
  await shot(page, "code-artifact");

  // Folders open like a drawer.
  await tree(page).getByRole("button", { name: "tools" }).click();
  await expect(tree(page).getByRole("button", { name: "count.py" })).toBeVisible();
});

test("editing, saving, and the preview follows", async () => {
  const { page } = main;
  await tree(page).getByRole("button", { name: "script.js" }).click();
  const editor = page.locator(".editor-host .monaco-editor").first();
  await expect(editor).toContainText("textContent");
  // Colours come from the language, so the editor's own parts are there.
  await expect(editor.locator(".view-line span span").first()).toBeVisible();
  await editor.locator(".view-lines").click();
  await page.keyboard.press("Control+a");
  await page.keyboard.type('document.getElementById("title").textContent = "Tea";');
  await expect(page.locator(".ide-tab.dirty")).toHaveCount(1);
  await page.keyboard.press("Control+s");
  await expect(page.locator(".ide-tab.dirty")).toHaveCount(0);
  expect(fs.readFileSync(path.join(root, "script.js"), "utf8")).toContain("Tea");
  await tabs(page).first().click();
  await expect(page.frameLocator('iframe[title="Preview of index.html"]').locator("#title")).toHaveText("Tea");

  // Another program changes a file that is open here.
  fs.writeFileSync(path.join(root, "script.js"), 'document.getElementById("title").textContent = "Cocoa";\n');
  await tabs(page).filter({ hasText: "script.js" }).click();
  await expect(editor).toContainText("Cocoa");
});

test("a change from the chat is shown beside the old text and written only after a yes", async () => {
  const { page } = main;
  await expect(page.locator(".code-sees")).toContainText("script.js");
  const answer = 'Here:\n\n```js title=script.js\ndocument.getElementById("title").textContent = "Juice";\n```\n\n```css title=extra.css\nh1 { color: red; }\n```\n';
  await page.locator("#composer").fill(answer);
  await page.keyboard.press("Enter");
  const reply = page.locator(".message.assistant").last();
  await expect(reply).toContainText("Open in the editor: script.js", { timeout: 30_000 });
  await reply.getByRole("button", { name: "Review all 2 files" }).click();
  await expect(page.locator(".diff-what")).toHaveText("Suggested change to script.js");
  await expect(page.locator(".diff-count")).toContainText("+1");
  await page.waitForTimeout(400);
  await shot(page, "code-diff");
  expect(fs.readFileSync(path.join(root, "script.js"), "utf8")).toContain("Cocoa");
  expect(fs.existsSync(path.join(root, "extra.css"))).toBe(false);
  await page.getByRole("button", { name: "Accept all 2" }).click();
  await expect.poll(() => fs.existsSync(path.join(root, "extra.css"))).toBe(true);
  expect(fs.readFileSync(path.join(root, "script.js"), "utf8")).toContain("Juice");
  await expect(page.locator(".file-diff")).toHaveCount(0);
});

test("the terminal is a real one, and can be hidden", async () => {
  const { page } = main;
  await page.keyboard.press("Control+Backquote");
  const terminal = page.getByRole("region", { name: "Terminal" });
  await expect(terminal.locator(".xterm-rows")).toContainText("shop", { timeout: 20_000 });
  await terminal.locator(".xterm-helper-textarea").focus();
  await page.keyboard.type("echo ('real' + 7 * 6)");
  await page.keyboard.press("Enter");
  await expect(terminal.locator(".xterm-rows")).toContainText("real42", { timeout: 20_000 });
  await shot(page, "code-terminal");
  await page.getByRole("button", { name: "Hide the terminal" }).click();
  await expect(terminal).toBeHidden();
  await page.keyboard.press("Control+Backquote");
  // The same shell is still there.
  await expect(terminal.locator(".xterm-rows")).toContainText("real42");
});

test("panes can be hidden, files found by name and by what is in them", async () => {
  const { page } = main;
  await page.getByRole("button", { name: "Hide the side menu" }).click();
  await expect(tree(page)).toHaveCount(0);
  await page.keyboard.press("Control+b");
  await expect(tree(page)).toBeVisible();
  await page.getByRole("button", { name: "Hide the chat" }).click();
  await expect(page.locator("#composer")).toHaveCount(0);
  await page.getByRole("button", { name: "Chat and persona", exact: true }).click();
  await expect(page.locator("#composer")).toBeVisible();

  await page.locator(".editor-host").first().click();
  await page.keyboard.press("Control+p");
  await page.keyboard.type("count");
  await shot(page, "code-go-to-file");
  await page.keyboard.press("Enter");
  await expect(tabs(page).filter({ hasText: "count.py" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Control+Shift+f");
  await page.getByPlaceholder("Find in all files").fill("stylesheet");
  await expect(page.getByText("1 in 1 file")).toBeVisible();
  await page.locator(".find-hit").first().click();
  await expect(page.locator(".ide-facts")).toContainText("Line 6");
  await shot(page, "code-search");
});

test("the menus on top do real things", async () => {
  const { page } = main;
  const bar = page.getByRole("menubar");
  await bar.getByRole("menuitem", { name: "View" }).click();
  await page.getByRole("menuitem", { name: "Theme" }).hover();
  await shot(page, "menu-theme");
  await page.getByRole("menuitemcheckbox", { name: "Cyan" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-palette", "cyan");

  await bar.getByRole("menuitem", { name: "Go" }).click();
  await page.getByRole("menuitemcheckbox", { name: "Memory" }).click();
  await expect(page.getByRole("heading", { name: "Memory", exact: true })).toBeVisible();

  await page.keyboard.press("Control+Shift+p");
  await page.keyboard.type("theme amber");
  await page.keyboard.press("Enter");
  await expect(page.locator("html")).toHaveAttribute("data-palette", "amber");

  // Paste goes where the cursor is, although a menu was pressed in between.
  await page.keyboard.press("Control+Alt+1");
  await page.locator("#composer").fill("");
  await page.locator("#composer").focus();
  await page.evaluate(() => window.void.copyText("from the clipboard"));
  await bar.getByRole("menuitem", { name: "Edit" }).click();
  await page.getByRole("menuitem", { name: "Paste" }).click();
  await expect(page.locator("#composer")).toHaveValue("from the clipboard");
});

test("a new project starts with its files, and closing keeps them", async () => {
  const { page } = main;
  await page.keyboard.press("Control+Alt+2");
  await page.getByRole("button", { name: /^shop/ }).click();
  await page.getByRole("menuitem", { name: "New project…" }).click();
  await page.getByLabel("Name").fill("My first page");
  await shot(page, "code-new-project");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(tabs(page).filter({ hasText: "script.js" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^My first page/ })).toBeVisible();
  await expect(page.frameLocator('iframe[title="Preview of index.html"]').getByRole("heading")).toHaveText("My first page");

  // The name of something new is typed into the tree itself.
  await page.getByRole("button", { name: "New file" }).click();
  await page.getByLabel("Name of the new file").fill("notes/todo.md");
  await page.keyboard.press("Enter");
  await expect(tabs(page).filter({ hasText: "todo.md" })).toHaveAttribute("aria-selected", "true");
  await tree(page).getByRole("button", { name: "todo.md" }).click({ button: "right" });
  await shot(page, "code-tree-menu");
  await page.getByRole("menuitem", { name: "Rename" }).click();
  await page.getByLabel("New name for todo.md").fill("later.md");
  await page.keyboard.press("Enter");
  await expect(tabs(page).filter({ hasText: "later.md" })).toBeVisible();
  await shot(page, "code-project");
});

test("there is room for everything in a small window, and beside the persona", async () => {
  const { app, page } = main;
  await page.getByRole("tab", { name: "Persona" }).click();
  await expect(page.locator(".code-beside [data-testid=core-stage]")).toBeVisible();
  await page.waitForTimeout(2500);
  await shot(page, "code-persona");
  await page.getByRole("tab", { name: "Ask V.O.I.D." }).click();
  await setContentPixels(app, 1080, 640);
  await page.waitForTimeout(300);
  const widths = await page.evaluate(() => {
    const wide = (q: string) => document.querySelector(q)?.getBoundingClientRect().width ?? 0;
    return { editor: wide(".ide-editor"), chat: wide(".code-beside"), side: wide(".ide-side"), over: document.documentElement.scrollWidth - innerWidth };
  });
  expect(widths.editor).toBeGreaterThan(380);
  expect(widths.chat).toBeGreaterThan(300);
  expect(widths.side).toBeGreaterThan(160);
  expect(widths.over).toBeLessThanOrEqual(0);
  await shot(page, "code-small");
});
