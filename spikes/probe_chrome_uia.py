"""Read-only probe: what UI Automation sees in the owner's Chrome page content."""

import time

import psutil
import uiautomation as auto

root = auto.GetRootControl()
chromes = [
    w
    for w in root.GetChildren()
    if w.ClassName == "Chrome_WidgetWin_1" and w.Name and psutil.Process(w.ProcessId).name().lower() == "chrome.exe"
]
print("chrome windows", [w.Name for w in chromes])
for attempt in range(4):
    for w in chromes:
        docs = []
        for c, d in auto.WalkControl(w, maxDepth=14):
            if c.ControlTypeName == "DocumentControl":
                docs.append(c)
        print(f"attempt {attempt}: docs", [(d.Name[:50], d.GetChildren().__len__()) for d in docs])
        for doc in docs:
            n = 0
            kinds = {}
            sample = []
            for c, d in auto.WalkControl(doc, maxDepth=60):
                n += 1
                kinds[c.ControlTypeName] = kinds.get(c.ControlTypeName, 0) + 1
                if c.ControlTypeName in ("EditControl", "ButtonControl", "HyperlinkControl") and len(sample) < 25:
                    sample.append((c.ControlTypeName[:-7], (c.Name or "")[:50]))
                if n > 3000:
                    break
            print("  nodes", n, dict(sorted(kinds.items(), key=lambda x: -x[1])[:8]))
            print("  sample", sample)
    time.sleep(1.0)
