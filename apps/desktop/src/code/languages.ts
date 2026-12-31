/** What a file is, how it is coloured in the editor, and how it is run. */

export interface Language {
  /** The editor's name for it. */
  id: string;
  label: string;
  /** Short mark and colour in the tree. */
  mark: string;
  tint: string;
}

const plain: Language = { id: "plaintext", label: "Plain text", mark: "¶", tint: "#8c8c8c" };
const LANGUAGES: readonly [RegExp, Language][] = [
  [/\.html?$/i, { id: "html", label: "HTML", mark: "<>", tint: "#ff8a3d" }],
  [/\.(css|scss|less)$/i, { id: "css", label: "CSS", mark: "#", tint: "#4da3ff" }],
  [/\.(m?js|cjs|jsx)$/i, { id: "javascript", label: "JavaScript", mark: "JS", tint: "#f2d544" }],
  [/\.(ts|tsx|mts|cts)$/i, { id: "typescript", label: "TypeScript", mark: "TS", tint: "#4da3ff" }],
  [/\.pyw?$/i, { id: "python", label: "Python", mark: "PY", tint: "#5fb3e6" }],
  [/\.(json|jsonc|webmanifest)$/i, { id: "json", label: "JSON", mark: "{}", tint: "#e0b44a" }],
  [/\.(md|markdown)$/i, { id: "markdown", label: "Markdown", mark: "M", tint: "#9aa7b4" }],
  [/\.(ya?ml)$/i, { id: "yaml", label: "YAML", mark: "Y", tint: "#c084fc" }],
  [/\.(xml|svg|xaml|csproj)$/i, { id: "xml", label: "XML", mark: "<>", tint: "#3ddc97" }],
  [/\.(toml|ini|cfg|conf|env|properties)$/i, { id: "ini", label: "Settings", mark: "=", tint: "#8c8c8c" }],
  [/\.(ps1|psm1|psd1)$/i, { id: "powershell", label: "PowerShell", mark: ">_", tint: "#5f9ee6" }],
  [/\.(sh|bash|zsh)$/i, { id: "shell", label: "Shell", mark: "$", tint: "#3ddc97" }],
  [/\.(bat|cmd)$/i, { id: "bat", label: "Batch", mark: ">_", tint: "#3ddc97" }],
  [/\.sql$/i, { id: "sql", label: "SQL", mark: "DB", tint: "#e0b44a" }],
  [/\.java$/i, { id: "java", label: "Java", mark: "J", tint: "#ff8a3d" }],
  [/\.kts?$/i, { id: "kotlin", label: "Kotlin", mark: "K", tint: "#c084fc" }],
  [/\.cs$/i, { id: "csharp", label: "C#", mark: "C#", tint: "#7bc47f" }],
  [/\.(c|h)$/i, { id: "c", label: "C", mark: "C", tint: "#5fb3e6" }],
  [/\.(cpp|cc|cxx|hpp|hh|ino)$/i, { id: "cpp", label: "C++", mark: "C+", tint: "#5fb3e6" }],
  [/\.go$/i, { id: "go", label: "Go", mark: "GO", tint: "#2ee6ff" }],
  [/\.rs$/i, { id: "rust", label: "Rust", mark: "RS", tint: "#e08a5a" }],
  [/\.rb$/i, { id: "ruby", label: "Ruby", mark: "RB", tint: "#ff5b66" }],
  [/\.php$/i, { id: "php", label: "PHP", mark: "PHP", tint: "#a08ae6" }],
  [/\.swift$/i, { id: "swift", label: "Swift", mark: "SW", tint: "#ff8a3d" }],
  [/\.lua$/i, { id: "lua", label: "Lua", mark: "LU", tint: "#6a8aff" }],
  [/\.r$/i, { id: "r", label: "R", mark: "R", tint: "#5f9ee6" }],
  [/\.dart$/i, { id: "dart", label: "Dart", mark: "DA", tint: "#2ee6ff" }],
  [/(^|[/\\])dockerfile$/i, { id: "dockerfile", label: "Dockerfile", mark: "DK", tint: "#4da3ff" }],
  [/\.(png|jpe?g|gif|webp|ico|bmp)$/i, { id: "plaintext", label: "Picture", mark: "▣", tint: "#3ddc97" }],
  [/\.(docx?|pdf|pptx?|xlsx?)$/i, { id: "plaintext", label: "Document", mark: "▤", tint: "#ff8a3d" }],
  [/\.(txt|log|csv)$/i, plain],
];

export function languageOf(path: string): Language {
  return LANGUAGES.find(([ending]) => ending.test(path))?.[1] ?? plain;
}

export const isPage = (path: string) => /\.(html?|svg)$/i.test(path);
export const isPicture = (path: string) => /\.(png|jpe?g|gif|webp|ico|bmp)$/i.test(path);
export const isDocument = (path: string) => /\.(docx?|pdf|pptx?|xlsx?|csv|md|markdown)$/i.test(path);
/** Can be looked at, besides being edited. */
export const canPreview = (path: string) => isPage(path) || isPicture(path) || isDocument(path);
/** Is only looked at. */
export const viewOnly = (path: string) => isPicture(path) || /\.(docx?|pdf|pptx?|xlsx?)$/i.test(path);

/** Plain names are safe in every shell. In others, PowerShell would run what is in $(...) between double quotes. */
export const quoted = (path: string) => (/^[\w./\\ ()-]+$/.test(path) ? `"${path}"` : `'${path.replaceAll("'", "''")}'`);

/**
 * What to type into the terminal to run a file, or null when it is looked at instead. `has` are the files of the
 * folder: a project's own Python environment is used when there is one.
 */
export function runCommand(path: string, has: readonly string[] = []): string | null {
  const file = quoted(path);
  const name = path.split("/").pop() ?? path;
  const dir = path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : ".";
  const bare = quoted(path.replace(/\.\w+$/, ".exe"));
  const venv = [".venv", "venv"].find((v) => has.includes(`${v}/Scripts/python.exe`));
  const ending = /\.(\w+)$/.exec(name)?.[1]?.toLowerCase() ?? "";
  switch (ending) {
    case "py":
    case "pyw":
      return `${venv ? `& ".\\${venv}\\Scripts\\python.exe"` : "python"} ${file}`;
    case "js":
    case "mjs":
    case "cjs":
      return `node ${file}`;
    case "ts":
    case "mts":
    case "tsx":
      return `npx tsx ${file}`;
    case "ps1":
      return `powershell -ExecutionPolicy Bypass -File ${file}`;
    case "bat":
    case "cmd":
      return `cmd /c ${file}`;
    case "sh":
      return `bash ${file}`;
    case "go":
      return `go run ${file}`;
    case "rs":
      return has.includes("Cargo.toml") ? "cargo run" : `rustc ${file} -o ${bare}; if ($?) { & ${bare} }`;
    case "java":
      return `java ${file}`;
    case "cs":
      return "dotnet run";
    case "c":
      return `gcc ${file} -o ${bare}; if ($?) { & ${bare} }`;
    case "cpp":
    case "cc":
      return `g++ ${file} -o ${bare}; if ($?) { & ${bare} }`;
    case "rb":
      return `ruby ${file}`;
    case "php":
      return `php ${file}`;
    case "lua":
      return `lua ${file}`;
    case "r":
      return `Rscript ${file}`;
    case "dart":
      return `dart run ${file}`;
    case "ino":
      return `arduino-cli compile ${quoted(dir)}`;
    default:
      return null;
  }
}
