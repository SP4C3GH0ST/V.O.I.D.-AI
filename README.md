# V.O.I.D. (Virtual Orchestration Intelligence Daemon)

A personal assistant that runs on one Windows PC: chat and voice, a 3D brain or face, web research, files and documents, specialist agents, and background projects. The language models, speech recognition and voice all run locally. Web searches do leave the PC.

## Where the project stands

**Phases 0 to 7 are pushed. Phase 8 is next.** Last updated 31 December 2026. Hardening through that date is on `main`; see [`docs/PROGRESS.md`](docs/PROGRESS.md).

| Phase | What it adds | Status |
|---|---|---|
| 0 | Research, compatibility tests, first decisions | Done, approved |
| 1 | Desktop chat with a local model, API, database, permissions | Done, approved |
| 2 | 3D brain, main screens, orb | Done, approved |
| 3 | Voice, web, files, screenshots, approvals | Done, approved; extended (owner voice, browser URLs, honesty) |
| 4 | Memory and model routing | Built and pushed; owner review open |
| 5 | Specialist agents | Built and pushed; owner review open |
| 6 | Background projects and schedules | Built and pushed; **gate not fully passed**, owner review open |
| 7 | Tool factory, Docker sandbox, learned skills, evaluator | Built and pushed; owner review open |
| 8 | Phone access, installer, hardening | **Not started; next** |
| 9 | Polished avatar (optional) | Not started as a phase; an early talking face exists |

What each gate requires, and which tests passed, are partial or were not run: [`docs/ROADMAP.md`](docs/ROADMAP.md). What changed and when: [`docs/PROGRESS.md`](docs/PROGRESS.md). Hardening on 25 Dec 2026: [`docs/acceptance/hardening-2026-12-25.md`](docs/acceptance/hardening-2026-12-25.md). Hardening on 28 Dec 2026: [`docs/acceptance/hardening-2026-12-28.md`](docs/acceptance/hardening-2026-12-28.md).

## What it does today

- **Talk or type.** Conversations with an open microphone. Say anything over a reply and it stops and listens. Teach it your voice and those of others in Settings, and strangers are left out.
- **Do things.** Makes spreadsheets, documents and notes, takes screenshots, opens installed apps and sites, and can work in granted apps by looking at the screen. In your own chat it can also run code it writes, run a PowerShell command, and download a public HTTPS file, then look at the result. It must not claim success unless the screen or the tool result shows it. Specialist agents do not get those PC tools.
- **Make finished work.** Reports, slides, Word files, workbooks, PDFs and web artifacts, researched, designed and shown beside the chat.
- **Paint and film.** Pictures, logos, wallpapers and short videos with sound from a description, made on this PC.
- **Use any open model.** V.O.I.D. brings none. One list shows them all; add one by dropping its file or typing its name. "Optimise" finds out what each does best on your PC.
- **Write code with you.** An editor with a folder tree, terminal and suggestions that you take or leave.
- **Look things up.** Reads Wikipedia, news and web pages before answering factual questions, and shows its sources.
- **Answer at once.** When a large model needs minutes to load, a small one answers until it is there.
- **Step aside.** While a game or editor needs the graphics card, the large model leaves it and a small one answers when spoken to.
- **Keep notifications private.** Says which app has a message. Who it is from and what it says is read only after a yes.
- **Remember, delegate, continue.** It keeps lasting facts and preferences by itself, in a memory you can read and change; bounded specialist agents, and projects that carry on after a restart.

It does not log in to websites, pay, or act on messages. In your chat, with your grants, it can operate programs on this PC. Specialist agents cannot. It runs a 12-billion-parameter model, which makes mistakes that a large cloud model would not.

## Run

On a new PC, double-click **`Install VOID.cmd`**. It shows what is there and what is missing, asks before it installs a program or downloads a model, and ends with an icon on the desktop. If it asks for a restart, start it again afterwards; it goes on where it was. Nothing personal comes with it: V.O.I.D. learns each owner's name, voice, apps and habits on their own PC and keeps them there.

The same by hand:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\setup.ps1   # once
.venv\Scripts\python.exe scripts\setup_voice.py                                # once: voice models
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1     # start V.O.I.D.
```

Requires Windows 11, Node 24.16+ or 26.1+, uv, Docker Desktop, an NVIDIA GPU, and Ollama. The installer looks at the PC and offers the models that suit it.

## Documentation

| Document | Contents |
|---|---|
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Phases, gates and the result of every acceptance test |
| [`docs/PROGRESS.md`](docs/PROGRESS.md) | Log of changes, measurements, corrections and known gaps |
| [`docs/OPERATIONS.md`](docs/OPERATIONS.md) | Starting, using, settings, logs, troubleshooting |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Every safeguard by phase, and known risks |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Parts, boundaries and design decisions |
| [`docs/API.md`](docs/API.md) | Local API |
| [`docs/acceptance/`](docs/acceptance/) | Evidence for each phase |
| [`docs/adr/`](docs/adr/) | Decision records |
| [`VOID_BUILD_SPEC.md`](VOID_BUILD_SPEC.md) | The full plan |
