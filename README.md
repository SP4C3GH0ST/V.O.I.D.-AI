# V.O.I.D.

**Virtual Orchestration Intelligence Daemon**: a personal assistant that runs on your own Windows PC. You type or talk to it. It answers, looks things up, makes documents, pictures and videos, writes code with you, works in your apps, and carries on with tasks while you do something else.

The language models, speech recognition, voice, pictures and videos all run on your PC. The internet is used for web searches, the pages it reads, the downloads you ask for, and to look for new versions and models.

[<img src="docs/images/download.svg" alt="Download for Windows" width="300" height="64">](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/releases/latest/download/VOID-Setup-0.8.35.exe)

Free for private use · Windows 11 · NVIDIA graphics card with 8 GB or more · [What is new](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/releases/latest) · [How to install it](#install)

[![V.O.I.D. at work: a question, a document, a spoken conversation, a picture, a video and a change to a program](docs/video/preview.webp)](docs/video/void-at-work.mp4?raw=true)

**[▶ Get the whole film](docs/video/void-at-work.mp4?raw=true)** (4 minutes 51 seconds, with sound, 22 MB). GitHub has no player for it, so your browser downloads it first. It was recorded in the real program with the real models. Waiting times are shortened, and each one says by how much. [What is in it](docs/video/README.md)

- [What it does](#what-it-does)
- [What you need](#what-you-need)
- [Install](#install)
- [First steps](#first-steps)
- [How to use it](#how-to-use-it)
- [Models](#models)
- [Privacy and security](#privacy-and-security)
- [Update, back up, remove](#update-back-up-remove)
- [When something does not work](#when-something-does-not-work)
- [Questions](#questions)
- [Where the project stands](#where-the-project-stands)
- [For developers](#for-developers)
- [Licence](#licence)

## What it does

| | |
|---|---|
| **Talks with you** | By voice or in chat, from greeting to goodbye. You can talk over it at any time. It can learn your voice and at least two more. |
| **Shows its work** | You see each step while it happens. Afterwards one line sums it up and opens on a click. |
| **Makes finished files** | Reports, Word files, slides, workbooks, PDFs and web pages, shown beside the chat. |
| **Paints and films** | Pictures, logos, wallpapers, and short videos with sound, from a description. Thumbnails from your own photos. |
| **Looks things up** | Reads news, Wikipedia and web pages, and names its sources. |
| **Writes code with you** | An editor with a folder tree, a terminal, and changes that you take or leave. |
| **Works in your apps** | Opens them, searches in them, records, changes volume and brightness. Only in apps that you allowed. |
| **Carries on by itself** | Tasks run in the background, once or on certain days, and survive a restart. |
| **Remembers** | Lasting facts and preferences, in a list that you can read and change. |
| **Steps aside** | When a game needs the graphics card, the large model leaves it, and a small one answers. |

It does not pay, sign in to websites, or act on messages. The models that fit on one PC make mistakes that a large cloud model would not, so check what matters.

## What you need

| | |
|---|---|
| **Windows** | Windows 11, 64 bit |
| **Graphics card** | NVIDIA with at least 8 GB of its own memory. 12 GB or more is better, because a larger language model fits. Below 8 GB it starts to make real mistakes, and without a card a short answer takes about a minute. Cards by AMD and Intel have not been tested |
| **Memory** | At least 16 GB. 32 GB is better |
| **Drive** | About 25 GB on a PC that has none of the programs, and more for larger models. Each kind of model can go on a drive of its own. Keep them on an SSD: from a USB hard drive each one takes minutes to load |
| **Programs** | Node.js 24 (from 24.16) or 26 (from 26.1), uv, Docker Desktop, Ollama. The installer brings what is missing |

How this was measured, and which models V.O.I.D. picks for which card: [`docs/HARDWARE.md`](docs/HARDWARE.md).

## Install

### 1. Download

**[VOID-Setup-0.8.35.exe](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/releases/latest/download/VOID-Setup-0.8.35.exe)**, about 22 MB. All versions are on the [releases page](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/releases).

### 2. Start it

Windows says "unknown publisher", because the program has no certificate: one costs money every year. Press **More info → Run anyway** if you got the file from this page. It needs no administrator rights for itself.

<details>
<summary>Make sure that the file is the right one</summary>

```powershell
Get-FileHash .\VOID-Setup-0.8.35.exe
```

The result has to be the same as in `VOID-Setup-0.8.35.exe.sha256` on the [releases page](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/releases/latest). The file ending in `.sig` is the signature by which V.O.I.D. itself recognises updates; you do not need it.

</details>

### 3. Answer the pages

**It looks at your PC** and says whether it is strong enough.

![A page of the setup program: what it found out about this PC](docs/images/setup-pc.png)

**You choose where everything goes:** V.O.I.D. itself, the language models, the models for pictures and videos, the ones for hearing and speaking, and the files V.O.I.D. makes for you. Each can be on a drive of its own.

![A page of the setup program: a folder for each kind of model and for the finished files](docs/images/setup-folders.png)

**It suggests models for your graphics card,** the most useful first: what is needed, what is recommended, and what is good to have, each with its size and what it is for. A click on one shows its maker and licence. Then it looks in the public library of Ollama for models that came out since and fit your PC, and lists them separately, because nobody has tried them with V.O.I.D. yet. It counts what each drive has to take, and changes nothing before the last page.

![A page of the setup program: numbered models under Needed, Recommended, Good to have and New, each with its size and what it is for](docs/images/setup-models.png)

### 4. Wait for the downloads

It now fetches what is missing: Node.js, uv, Docker Desktop, Ollama, and the models you chose. A window shows how far it is. If Docker asks for a restart, restart, then open **V.O.I.D. setup and repair** in the Start menu: it goes on where it stopped.

### 5. Start V.O.I.D.

Use the new icon on the desktop. The first start loads the model, which takes seconds from an SSD and minutes from a hard drive.

This was tried on a PC that already had the four programs, and in parts on a fresh PC in the cloud, but not yet by somebody who has none of them. If something goes wrong there, please [tell me](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/issues/new/choose).

### Without the setup program

<details>
<summary>With the files from this page, or with Git</summary>

1. **Get the files.** On this page, press **Code → Download ZIP** and unpack it into a folder where it can stay, for example `C:\VOID`. With Git:

   ```powershell
   git clone https://github.com/SP4C3GH0ST/V.O.I.D.-AI.git C:\VOID
   ```

2. **Double-click `Install VOID.cmd`.** If Windows warns about a downloaded file, choose to run it. The installer first lists what is there and what is missing. Then it asks before each program and each model. Enter takes the suggested answer.
3. **Restart if it asks you to.** Docker often needs that the first time. Then double-click `Install VOID.cmd` again. It goes on where it stopped.
4. **Wait for the downloads,** most of them for the language model (8 GB) and the voice files (about 2.5 GB).
5. **Start V.O.I.D.** with the new icon on the desktop.

To see what is missing without changing anything:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\install.ps1 -Check
```

</details>

<details>
<summary>Install by hand</summary>

Install Node.js, uv, Docker Desktop and Ollama yourself and start Docker Desktop. Then, in the folder of V.O.I.D.:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\setup.ps1          # packages, database, window
ollama pull gemma4:12b                                                                 # the usual language model
.venv\Scripts\python.exe scripts\setup_voice.py                                        # speech recognition and voice
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\make-shortcut.ps1  # desktop icon
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1            # start
```

`scripts\doctor.ps1` checks everything and changes nothing.

</details>

## First steps

![The V.O.I.D. window: chats on the left, a new conversation in the middle, the 3D brain and the state of each part on the right](docs/images/home.png)

1. **Say hello.** Type into the message box, or press **Initiate link** under the brain and talk.
2. **Tell it your name:** "Call me Alex."
3. **Teach it your voice,** if you want to talk to it: **Settings → Voice → Teach me your voice**. Four short steps, about two minutes. After that it hears you over its own voice and leaves the television out.
4. **Allow the apps it may open:** **Permissions**, then **Grant** beside each app.
5. **Get a model for pictures or videos,** if you want them: **Settings → Models → More open models**, then **Get it**.

## How to use it

### Chat

Ask in plain words. While V.O.I.D. works, the chat shows what it is doing. A finished file opens beside the conversation.

![A chat about solar panels: the steps of the reply on the left, the finished Word document beside it](docs/images/chat-document.png)

- **Quick, Balanced, Deep** under the message box set how long it thinks. **Auto** picks the model; click it to choose one yourself.
- **The paper clip** attaches a file.
- **Go on from there:** "make that a PowerPoint", "shorter", "add a table with the costs".
- **Sources** are listed under an answer that used the web.

![An answer about heat pumps with a list of the web pages it is based on](docs/images/chat-sources.png)

### Voice

Press **Initiate link**, or the microphone in the message box to dictate only.

- Speak normally and pause. It answers, then listens again.
- **To interrupt,** just start talking. "Stop" works too.
- **To finish,** say "goodbye" or press **End**. After three minutes of silence it ends by itself.
- With a loud speaker close to the microphone, short remarks can go unnoticed. Turn it down, or use headphones.

![A spoken conversation, with what was said on both sides written along](docs/images/voice.png)

### Documents, slides and workbooks

Name the subject and the kind of file: "a Word file about …", "slides about …", "a spreadsheet for my monthly budget, with a chart". Everything is saved in the workspace of V.O.I.D. The buttons above the file show its folder, open it in its own app, or fill the window with it.

![Slides about the history of tea beside the chat that asked for them](docs/images/slides.png)

![A monthly budget as a workbook with a chart](docs/images/spreadsheet.png)

### Pictures and videos

Press **Picture** or **Video** under the message box, choose the format, quality and length, and describe what you want. Or just ask: "draw a dragon over a neon city", "a logo for my shop".

![The Picture button is on: format and quality above the message box, the description in it](docs/images/picture-options.png)

![The finished picture in the chat: a lighthouse in a storm at night](docs/images/picture.png)

Then go on in words: "make it wider", "another one", "as an oil painting", "make it move".

**Thumbnails from your photos:** attach one to six photos and write "make a thumbnail for my video about …". V.O.I.D. cuts the people out, sets them before a bold background and writes the title. The photos themselves are not repainted, and it needs no graphics card. Then: "give it another title", "make the background red", "make it vertical". Use photos that you may use.

![A video of waves at sunset, ready to play in the chat](docs/images/video.png)

- With 16 GB of graphics memory, a picture takes about half a minute from an SSD. From a USB hard drive, and for a video, count on several minutes.
- V.O.I.D. asks before it fetches a model for this. Each has a licence of its own, shown beside it.
- It does not make sexual pictures. Invented people and characters from films look as real as you ask; people who really exist are painted, like on a film poster. Every video carries the note that AI made it.

### Code

**Chat** and **Code** are two tabs at the top. Open a folder or something V.O.I.D. made, and ask about the open file. A change is shown together with the old lines, and nothing is written until you accept it.

![The Code tab: folder tree, a web page with its preview, and the chat beside it](docs/images/code.png)

![A suggested change to a program: old lines in red, new ones in green, with buttons to accept or reject it](docs/images/code-change.png)

### Tasks

Say "schedule a task", or fill in the form on the **Tasks** tab. V.O.I.D. asks one question at a time: subject, depth, days, kind of file. A task runs now, or on the days you chose, and goes on after a restart.

![V.O.I.D. asks a question about a new task and offers answers as buttons](docs/images/task-question.png)

![The Tasks tab with the form for a new task: topic, what to cover, online or offline, depth, schedule and kinds of file](docs/images/tasks.png)

### Apps, sound and screen

Allow an app under **Permissions** first. Then for example:

- "Open Audacity and start recording", "stop the recording"
- "Search for noise cancelling headphones on YouTube"
- "Set the volume to 40", "make the second screen darker"
- "What is on my screen?"

### Notifications

V.O.I.D. says which app has a message, never from whom or what it says. "Who is it from?" and "read it" are answered only when you ask. Turn it off under **Settings → Gaming and notifications**.

### Useful keys

| Keys | What they do |
|---|---|
| Ctrl+N | New chat |
| Ctrl+K | Search the chats. In Code: change the selected lines |
| Ctrl+Alt+1, Ctrl+Alt+2 | Chat, Code |
| Ctrl+Shift+P | All commands |
| Ctrl+P, Ctrl+Shift+F | In Code: go to a file, find in all files |
| Ctrl+` | Terminal |
| Ctrl+, | Settings |
| **Ctrl+Shift+S** | **Stop everything** |

## Models

V.O.I.D. brings no model. It works with every open model that Ollama can load, and with the picture and video models it knows. **Settings → Models** lists them all.

![The list of models in Settings, with size, licence, what each can do and what it is used for](docs/images/models.png)

- **Add a model:** drop a file or folder there, type its path, or type a name such as `qwen3:14b`. V.O.I.D. says what it is before it does anything.
- **Optimise** tries a model out on your PC, keeps the fastest settings, and finds out what it does best. The best one for each kind of work is then used by itself.
- **New models:** the page looks up what came out since this version and fits your PC. Get one and press Optimise, and V.O.I.D. finds out whether it does better here.
- **Choose yourself** under *Who does what*, or for the chat in the list under the message box.

![The list under the message box: models for chat, pictures and videos by name](docs/images/model-picker.png)

- **Large models** that do not fit on the graphics card also use the memory and are slower. While one loads, a smaller one answers.

Each model has a licence, which is between you and its maker. Two have conditions to read before business use: Krea 2 Turbo and MiniMax H3. The second may not be used in the EU, the UK, South Korea and the USA, and is not offered there.

## Privacy and security

- **Only on this PC.** The program answers on `127.0.0.1` and needs a key that is new at every start.
- **Nothing is uploaded:** no chats, files, pictures, recordings or usage data.
- **Once a day it asks its page on GitHub** whether there is a new version, and the library of Ollama for new models when you open their page. It sends nothing about you or your PC. The daily question can be switched off under **Settings → Updates**.
- **Updates are signed.** V.O.I.D. takes only a version that carries the signature of its owner.
- **Apps need your grant,** and write actions from the tool list wait for your approval.
- **Specialist agents and tasks** can read the web and write their own files. They cannot run commands or use your apps.
- **Your own chat can do more:** it can run commands with your Windows rights. Those that would read saved passwords, weaken Windows' protection or hide what they do are refused. Still, a web page or something on the screen can try to mislead a model, so do not leave it alone with something important.

![The Permissions page: three rules at the top, and a list of apps with a Grant button beside each](docs/images/permissions.png)

[`SECURITY.md`](SECURITY.md) says what you decide, what leaves the PC and which risks are left. Found a weak spot? [Report it in private](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/security/advisories/new).

## Update, back up, remove

**Update:** when there is a new version, a line at the top of the window says so, and what is new. You choose:

- **Update now:** V.O.I.D. fetches it, closes, updates itself and opens again. That takes a few minutes.
- **When I close V.O.I.D.:** go on working. It updates itself the next time you close the window.
- **Later:** it asks again the next day.

To look right away: **File → Look for updates**, or **Settings → Updates**. Chats, settings, models and files stay. The chats are saved first, and if the new version cannot be put in place, the old one comes back by itself. Docker Desktop has to run, and 4 GB have to be free on the drive of V.O.I.D.

![Settings with the part about updates, and above it the line about a new version with the buttons Update now, When I close V.O.I.D. and Later](docs/images/update.png)

This works with a copy from the setup program and with one from Git. If you unpacked a ZIP, or your version is older than 0.8.34, do it by hand: close V.O.I.D., unpack the new ZIP over the old folder, and double-click `Install VOID.cmd` again.

**Back up** chats, memories and tasks:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\backup-db.ps1
```

The copy goes to `%LOCALAPPDATA%\VOID\backups`. An update makes one by itself. How to bring one back: [`docs/OPERATIONS.md`](docs/OPERATIONS.md#backups). Files that V.O.I.D. made are not in it.

**Remove:** close V.O.I.D. and delete its folder and its icon. These hold your personal data, and **deleting them cannot be undone**:

| What | Where |
|---|---|
| Chats, memories, tasks | Docker Desktop: container `void-postgres-1` and volume `void_void-pgdata` |
| Files it made, voice profile, settings, logs | `%LOCALAPPDATA%\VOID` |
| Two keys | Windows Credential Manager, under *VOID* |
| Language models | `ollama rm <name>` for each |

## When something does not work

| What you see | What to do |
|---|---|
| "VOID API is not reachable" | Close V.O.I.D. and start it with the icon. The reason is in `%LOCALAPPDATA%\VOID\logs\api.log` |
| The database is not reachable | Start Docker Desktop, then V.O.I.D. |
| The first answer takes minutes | The model is on a slow drive. Move the folder of Ollama to an SSD |
| It does not hear you while it talks | Turn the speaker down or away from the microphone, and teach it your voice |
| It does not open an app | Grant the app under **Permissions** |
| An app records silence | The app listens to another device. V.O.I.D. names it and offers to switch |
| No Picture or Video button | V.O.I.D. does not know a model for it on this PC. Look under **Settings → Models** |
| Anything else | Run `scripts\doctor.ps1`. More answers are in [`docs/OPERATIONS.md`](docs/OPERATIONS.md#troubleshooting) |

## Questions

**What does it cost?** Nothing, for private use, study, schools, charities and public institutions. There is no account and no subscription. For use in a business, ask its owner first: see [Licence](#licence).

**Does it work without the internet?** After the installation, yes. Without it there are no web searches, news or downloads.

**My graphics card has less than 8 GB, or is not by NVIDIA.** You can try. Below 8 GB the small models make real mistakes, and without a card a short answer takes about a minute. Cards by AMD and Intel were not tested.

**Does it run on a Mac, on Linux or on Windows 10?** It is made for Windows 11. Nothing else was tested, and much of it works with Windows itself.

**Which model answers me?** The best one on your PC for the kind of work, or the one you pick. The line under each answer and the list under the message box name it.

**Is it as good as the large assistants in the cloud?** No. A model that fits on one graphics card knows less and makes more mistakes. In return it stays on your PC, and you may use it as much as you like.

**Is anything in it when I install it?** No. It starts empty: no chats, no memories, no name. It learns only from you, and only on your PC.

**Where are my things?** Chats and memories in a database in Docker, everything else in `%LOCALAPPDATA%\VOID`, models where you put them.

## Where the project stands

Phases 0 to 7 and the updates H1 to H35 are on `main`. Phase 8 is being built. Last updated 2 January 2027.

**The version number says the same.** In 0.8.35 the 0 means that not every planned phase is finished, 8 is the phase being built, and 35 the update. It becomes 1.0.0 when all planned phases have passed their tests.

| Phase | What it adds | Status |
|---|---|---|
| 0 | Research, compatibility tests, first decisions | Done, approved |
| 1 | Desktop chat with a local model, API, database, permissions | Done, approved |
| 2 | 3D brain, main screens, orb | Done, approved |
| 3 | Voice, web, files, screenshots, approvals | Done, approved |
| 4 | Memory and choice of models | Built; review open |
| 5 | Specialist agents | Built; review open |
| 6 | Background tasks and schedules | Built; **gate not fully passed**, review open |
| 7 | Tool factory, Docker sandbox, learned skills | Built; review open |
| 8 | Phone access, installer, hardening | Installer and updates work; phone access not started |
| 9 | Polished avatar (optional) | An early talking face exists |

The updates after Phase 7. The commits on `main` begin with these numbers:

| Update | Phase | What it brought |
|---|---|---|
| H1–H5 | 2, 3, 5 | Stop by voice, PC control, general work, safeguards |
| H6–H7 | 3, 5 | Loading and choosing models, safer fetching from the web |
| H8–H10 | 2, 3, 6 | Personal data apart from the program, tasks page, inbox |
| H11–H13 | 2, 3, 6 | Reports as web pages, checks on every push |
| **H14** | 1, 3 | Conversation: steps in sight, questions, greeting |
| **H15** | 6 | Tasks by answering questions |
| **H16** | 3 | Searching inside apps |
| **H17** | 2, 3 | One voice level, tidy layout at every size |
| **H18** | 8 | Installer, privacy |
| **H19** | 3 | Several known voices, talking over a reply |
| **H20** | 3 | Notifications by voice |
| **H21** | 3, 6 | Designed documents beside the chat |
| **H22** | 2 | Menus, status bar, Memory and Permissions pages |
| **H23** | 7 | Code editor and terminal |
| **H24** | 3 | Working in apps, for example recording |
| **H25** | 4 | Learning from conversations |
| **H26** | 7 | Pictures |
| **H27** | 4 | Any open model, set up for the PC |
| **H28** | 7 | Videos, more picture models |
| **H29** | 4 | One list of models, Optimise |
| **H30** | 4 | A small model answers while a large one loads |
| **H31** | 1 | Packages with known faults replaced |
| **H32** | 3, 4 | Picture and Video buttons, models by name, calmer loading |
| **H33** | 3, 7, 8 | Public release: security review, licences, the film, quicker start without a graphics card, thumbnails from your photos |
| **H34** | 8 | Looks for new versions and updates itself when you say so |
| **H35** | 4, 5, 8 | First release: signed versions, newest models looked up, more commands refused, all documents renewed |

[`docs/ROADMAP.md`](docs/ROADMAP.md) says what each phase has to prove, and which tests passed, are partial or were not run. [`docs/PROGRESS.md`](docs/PROGRESS.md) describes every update.

## For developers

Python 3.12 (FastAPI) and PostgreSQL with pgvector behind a local API; Electron, React and Three.js in the window; Ollama for language models.

| Folder | What is in it |
|---|---|
| `void/` | The core: models, voice, tools, documents, pictures, memory, security |
| `services/api/` | The local API, chats, tasks, agents, notifications |
| `apps/desktop/` | The window |
| `packages/contracts/` | TypeScript types, generated from the API |
| `migrations/`, `infra/` | Database |
| `scripts/` | Install, start, check, back up |
| `tests/`, `apps/desktop/e2e/` | Tests |

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\test.ps1        # lint, types, unit and database tests
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\test.ps1 -Ui    # also the tests in the real window
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 -Fixture # start without a model
```

After a change to the API, run `npm run contracts`. GitHub runs the checks on every push, on Windows and Linux.

| Document | Contents |
|---|---|
| [`docs/OPERATIONS.md`](docs/OPERATIONS.md) | Everything about using and running it |
| [`SECURITY.md`](SECURITY.md) | What you decide, what leaves the PC, known risks |
| [`docs/SAFEGUARDS.md`](docs/SAFEGUARDS.md) | Every safeguard with its test |
| [`docs/HARDWARE.md`](docs/HARDWARE.md) | Which PC it needs, and how that was measured |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Parts, boundaries and design decisions |
| [`docs/API.md`](docs/API.md) | The local API |
| [`docs/THIRD_PARTY.md`](docs/THIRD_PARTY.md) | Parts made by others, and their licences |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Phases, gates and test results |
| [`docs/PROGRESS.md`](docs/PROGRESS.md) | Every change, with measurements and known gaps |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Reporting a fault, and what goes for changes by others |

V.O.I.D. builds on open source, among others FastAPI, PostgreSQL, Electron, React, Three.js, Monaco, Ollama, faster-whisper, Kokoro and stable-diffusion.cpp. [`docs/THIRD_PARTY.md`](docs/THIRD_PARTY.md) names the parts made by others and their licences.

## Licence

[PolyForm Noncommercial 1.0.0](LICENSE.md). In short, and the full text is what counts:

- **You may** use V.O.I.D. free of charge, look into all of it, change it, and pass it on with or without your changes, for yourself, for study, and in schools, charities and public institutions.
- **You may not** sell it, build it into something that is sold, or use it in a business. For that, ask its owner first.
- Whoever gets a copy from you has to get the licence and its first line too.

The code is open to everyone, but this is not "open source" in the strict sense of the word, because that would allow commercial use. Parts made by others keep their own licences. If you want to send a change, read [`CONTRIBUTING.md`](CONTRIBUTING.md).
