import { describe, expect, test } from "vitest";
import { applyBlock, blockFile, filesIn, namesUp } from "./apply";
import { canPreview, languageOf, runCommand, viewOnly } from "./languages";

const FILE = "function add(a, b) {\n  return a + b;\n}\n\nconsole.log(add(1, 2));\n";

describe("taking a change from the chat", () => {
  test("a whole file replaces the old one", () => {
    expect(applyBlock(FILE, "const a = 1;")).toEqual({ text: "const a = 1;\n", missed: 0 });
  });

  test("a piece changes only its own lines", () => {
    const block = "<<<<<<< SEARCH\n  return a + b;\n=======\n  return a - b;\n>>>>>>> REPLACE";
    expect(applyBlock(FILE, block)).toEqual({ text: FILE.replace("a + b;", "a - b;"), missed: 0 });
  });

  test("a piece with the wrong depth is still found, and gets the depth of the file", () => {
    const block = "<<<<<<< SEARCH\nreturn a + b;\n=======\nconst sum = a + b;\nreturn sum;\n>>>>>>> REPLACE";
    expect(applyBlock(FILE, block).text).toContain("{\n  const sum = a + b;\n  return sum;\n}");
  });

  test("what is not in the file is counted, not guessed", () => {
    const block = "<<<<<<< SEARCH\nnot there\n=======\nx\n>>>>>>> REPLACE\n<<<<<<< SEARCH\nconsole.log(add(1, 2));\n=======\n>>>>>>> REPLACE";
    const done = applyBlock(FILE, block);
    expect(done.missed).toBe(1);
    expect(done.text).not.toContain("console.log");
  });

  test("windows line ends do not matter", () => {
    const block = "<<<<<<< SEARCH\r\n  return a + b;\r\n=======\r\n  return 0;\r\n>>>>>>> REPLACE\r\n";
    expect(applyBlock(FILE.replaceAll("\n", "\r\n"), block).missed).toBe(0);
  });
});

test("a block says which file it is for", () => {
  expect(blockFile("js", "title=src/app.js")).toBe("src/app.js");
  expect(blockFile("css", 'file="style.css"')).toBe("style.css");
  expect(blockFile("py", "tools/main.py")).toBe("tools/main.py");
  expect(blockFile("css:style.css", "")).toBe("style.css");
  expect(blockFile("js", "")).toBeNull();
  expect(blockFile("powershell", "")).toBeNull();
  // Never out of the open folder.
  expect(blockFile("js", "title=../../secret.js")).toBeNull();
});

test("files are known by their ending, and run with the tool for them", () => {
  expect(languageOf("a/b/App.tsx").id).toBe("typescript");
  expect(languageOf("Dockerfile").id).toBe("dockerfile");
  expect(languageOf("unknown.zzz").id).toBe("plaintext");
  expect(runCommand("src/main.py")).toBe('python "src/main.py"');
  expect(runCommand("main.py", [".venv/Scripts/python.exe"])).toBe('& ".\\.venv\\Scripts\\python.exe" "main.py"');
  expect(runCommand("index.js")).toBe('node "index.js"');
  expect(runCommand("page.html")).toBeNull();
  // A name cannot add a second command.
  expect(runCommand("$(calc).py")).toBe("python '$(calc).py'");
  expect(runCommand("it's.py")).toBe("python 'it''s.py'");
  expect(canPreview("index.html") && canPreview("report.docx") && !canPreview("a.py")).toBe(true);
  expect(viewOnly("report.docx") && !viewOnly("index.html")).toBe(true);
});

describe("the files of an answer", () => {
  test("takes every named block and leaves the others", () => {
    const answer = "Here:\n\n```html title=index.html\n<p>hi</p>\n```\n\nRun it:\n\n```\nnpm start\n```\n\n```css title=css/site.css\nbody {}\n```\n";
    expect(filesIn(answer)).toEqual([
      { path: "index.html", text: "<p>hi</p>\n" },
      { path: "css/site.css", text: "body {}\n" },
    ]);
  });
  test("a name on the line below the fence is a name, not a line of the file", () => {
    for (const name of ["title=test_shop.py", "# title=test_shop.py", 'title = "test_shop.py"']) {
      expect(filesIn(`New:\n\n\`\`\`python\n${name}\nimport pytest\n\`\`\`\n`)).toEqual([{ path: "test_shop.py", text: "import pytest\n" }]);
    }
    const other = "```python\ntitle = 'Mr'\n```\n";
    expect(namesUp(other)).toBe(other);
  });
});
