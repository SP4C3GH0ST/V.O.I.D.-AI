import * as monaco from "monaco-editor";
import EditorWorker from "monaco-editor/editor/editor.worker.js?worker";
import CssWorker from "monaco-editor/language/css/css.worker.js?worker";
import HtmlWorker from "monaco-editor/language/html/html.worker.js?worker";
import JsonWorker from "monaco-editor/language/json/json.worker.js?worker";
import TsWorker from "monaco-editor/language/typescript/ts.worker.js?worker";

// The editor's own helpers. Everything is part of the app: nothing is fetched.
self.MonacoEnvironment = {
  getWorker(_id, label) {
    if (label === "json") return new JsonWorker();
    if (label === "css" || label === "scss" || label === "less") return new CssWorker();
    if (label === "html" || label === "handlebars" || label === "razor") return new HtmlWorker();
    if (label === "typescript" || label === "javascript") return new TsWorker();
    return new EditorWorker();
  },
};

const THEME = "void";

/** Pitch black with the accent of the chosen theme, as everywhere else in V.O.I.D. */
export function paint(): void {
  const css = getComputedStyle(document.documentElement);
  const accent = css.getPropertyValue("--accent").trim() || "#ffe014";
  const hex = /^#[0-9a-f]{6}$/i.test(accent) ? accent : "#ffe014";
  const a = hex.slice(1);
  monaco.editor.defineTheme(THEME, {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "", foreground: "d8dadd" },
      { token: "comment", foreground: "6d757d", fontStyle: "italic" },
      { token: "keyword", foreground: a },
      { token: "tag", foreground: a },
      { token: "metatag", foreground: "8c8c8c" },
      { token: "string", foreground: "8fd6a8" },
      { token: "attribute.value", foreground: "8fd6a8" },
      { token: "attribute.name", foreground: "9ccbe8" },
      { token: "number", foreground: "e6a86a" },
      { token: "regexp", foreground: "e68a8a" },
      { token: "type", foreground: "9ccbe8" },
      { token: "delimiter", foreground: "9a9fa5" },
      { token: "variable.predefined", foreground: "9ccbe8" },
    ],
    colors: {
      "editor.background": "#000000",
      "editor.foreground": "#d8dadd",
      "editorGutter.background": "#000000",
      "editorLineNumber.foreground": "#45494e",
      "editorLineNumber.activeForeground": hex,
      "editorCursor.foreground": hex,
      "editor.selectionBackground": `${hex}38`,
      "editor.inactiveSelectionBackground": `${hex}1f`,
      "editor.lineHighlightBackground": "#0b0b0b",
      "editor.lineHighlightBorder": "#00000000",
      "editor.findMatchBackground": `${hex}66`,
      "editor.findMatchHighlightBackground": `${hex}2b`,
      "editorBracketMatch.border": hex,
      "editorBracketMatch.background": "#00000000",
      "editorIndentGuide.background1": "#17191b",
      "editorIndentGuide.activeBackground1": "#33373b",
      "editorWidget.background": "#0a0a0a",
      "editorWidget.border": "#26292c",
      "editorSuggestWidget.background": "#0a0a0a",
      "editorSuggestWidget.border": "#26292c",
      "editorSuggestWidget.selectedBackground": "#1c1f22",
      "editorSuggestWidget.highlightForeground": hex,
      "editorHoverWidget.background": "#0a0a0a",
      "editorHoverWidget.border": "#26292c",
      "input.background": "#000000",
      "input.border": "#26292c",
      "focusBorder": hex,
      "list.activeSelectionBackground": "#1c1f22",
      "list.hoverBackground": "#121416",
      "list.highlightForeground": hex,
      "quickInput.background": "#0a0a0a",
      "scrollbarSlider.background": "#2a2d3080",
      "scrollbarSlider.hoverBackground": "#3a3e42a0",
      "scrollbarSlider.activeBackground": "#4a4f54c0",
      "minimap.background": "#000000",
      "diffEditor.insertedTextBackground": "#3ddc9733",
      "diffEditor.removedTextBackground": "#ff5b6633",
      "diffEditor.insertedLineBackground": "#3ddc9714",
      "diffEditor.removedLineBackground": "#ff5b6614",
      "editorOverviewRuler.border": "#00000000",
    },
  });
  monaco.editor.setTheme(THEME);
}

const ts = monaco.typescript;
for (const defaults of [ts.javascriptDefaults, ts.typescriptDefaults]) {
  defaults.setEagerModelSync(true);
  defaults.setCompilerOptions({
    target: ts.ScriptTarget.ESNext,
    module: ts.ModuleKind.ESNext,
    moduleResolution: ts.ModuleResolutionKind.NodeJs,
    jsx: ts.JsxEmit.ReactJSX,
    allowJs: true,
    allowNonTsExtensions: true,
    esModuleInterop: true,
  });
  // Packages are not read from the disk, so an import of one is no mistake.
  defaults.setDiagnosticsOptions({ noSuggestionDiagnostics: true, diagnosticCodesToIgnore: [2307, 2792, 7016, 2304, 2580, 2581, 2582, 2591, 2875, 7026, 1259] });
}

paint();
new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ["data-palette"] });

export { monaco };
