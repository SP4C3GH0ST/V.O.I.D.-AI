# Operations

## Install on a PC

Double-click `Install VOID.cmd`. It lists what is there and what is missing, asks before it installs a program (winget) or downloads a model, runs the setup below, and puts the icon on the desktop. It can be started again at any time and goes on where it stopped, for example after a restart that Docker asks for. To look without changing anything:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\install.ps1 -Check
```

### The Windows setup program

`installer/void.iss` is the script for [Inno Setup](https://jrsoftware.org/isinfo.php) 7. It looks at the PC (`scripts\check-pc.ps1`), asks for the folders and the models, copies the files, and starts `Install VOID.cmd` with the answers, which are in `%LOCALAPPDATA%\VOID\setup.json`. What it suggests for which card is the advice of the program itself, as a table (`python -m void.models.table`).

```powershell
winget install JRSoftware.InnoSetup
.\scripts\package.ps1                                            # dist\VOID-Setup-<version>.exe, from the last commit
.\scripts\try-package.ps1 -Setup .\dist\VOID-Setup-0.8.34.exe     # installs it unseen, compares, uninstalls
```

GitHub does the same on a clean Windows PC after each change to it, builds the window there, and tries an update (`.github/workflows/package.yml`). That PC has no graphics card and no Docker Desktop, so V.O.I.D. is not started on it.

### How an update works

1. `void/updates.py` asks GitHub for the latest release of this repository: once a day, 60 seconds after the start at the earliest, or when the owner presses "Look for updates". It counts when its number is higher and it holds `VOID-Setup-<version>.exe` with a SHA-256 from GitHub.
2. On "Update now" or "When I close V.O.I.D." the file is fetched into `%LOCALAPPDATA%\VOID\update` and checked. What is planned is in `plan.json` there.
3. When the window is closed, `dev.ps1` starts `update.ps1`. It checks the file again, saves the database (`backup-db.ps1`), moves the old version to `.before-update` in the folder of V.O.I.D., runs the setup program without its pages, and then `setup.ps1`.
4. Only when all of it worked is the old version deleted. Otherwise it is put back. After a power cut the next start does that.
5. The window says how it went. Details are in `update.log` in the same folder.

A copy that was fetched with Git is updated with Git, to the tag of the release. If it holds changes that are not committed, V.O.I.D. says so and leaves it alone. Nothing is begun while Windows is shutting down; the update then waits for the next time V.O.I.D. is closed.

### Publishing a release

The version is `0.<phase>.<number of the update>`, see `void/version.py`.

1. Raise it in `void/version.py`, `pyproject.toml`, the `package.json` files of `apps/desktop` and `packages/contracts`, and the file names in `README.md` and in this document. Then run `uv lock`, `npm install --package-lock-only` and `npm run contracts`. `tests/test_updates.py` names any place that was forgotten.
2. Describe the update in `docs/PROGRESS.md`, commit, push, and wait until `ci` and `package` are green.
3. Build and try the file, then publish both files with a tag of that name:

```powershell
.\scripts\package.ps1
.\scripts\package.ps1 -OutDir "$env:TEMP\newer" -PretendedVersion 99.0.0
.\scripts\try-package.ps1 -Setup .\dist\VOID-Setup-0.8.34.exe -Prepare -Newer "$env:TEMP\newer\VOID-Setup-99.0.0.exe"
gh release create v0.8.34 .\dist\VOID-Setup-0.8.34.exe .\dist\VOID-Setup-0.8.34.exe.sha256 --title "V.O.I.D. 0.8.34" --notes-file notes.md
```

Every V.O.I.D. that looks sees the release from then on, and its notes as "What is new". A release that is marked as a draft or as a pre-release is not offered to anybody.

Nothing personal is installed. Each owner's name, voice, app names, habits and scripts are learned on their own PC and stay in `%LOCALAPPDATA%\VOID`.

## What has to be installed

The versions V.O.I.D. was built and tested with. The installer fetches what is missing.

| Tool | Version | Notes |
|---|---|---|
| Node.js | 26.15.1 | OpenClaw runs on 24.16+ (not 25) and 26.1+ |
| uv | 0.14.0 | Manages pinned Python 3.12 for project environments |
| Git | 2.56.1 | |
| Ollama | 0.40.25 | Models in `<models folder>` (`OLLAMA_MODELS`, user env) |
| Docker Desktop | 29.10.2 | May need a restart of the PC before its first start |
| WSL | 3.0.5 | Comes with Docker Desktop; no Linux distribution is needed |

A Python that is already on the PC is not touched: uv brings the one V.O.I.D. uses.

## Running V.O.I.D.

All commands run from the repository root in Windows PowerShell. `-ExecutionPolicy RemoteSigned` applies to that one process only.

```powershell
# Once (repeatable): dependencies, secrets in Credential Manager, Postgres, migrations, desktop build
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\setup.ps1

# Read-only health report
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\doctor.ps1

# Start: Postgres -> API (starts and supervises OpenClaw) -> desktop window
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1
#   -Fixture  labelled echo runtime, no model (window shows FIXTURE MODE)
#   -NoBuild  skip rebuilding the desktop

# Checks: lint, types, unit + integration tests, desktop tests
#   -Live  real OpenClaw/Ollama tests
#   -Ui    desktop UI harness (Playwright + Electron, fixture runtime, void_test database); opens
#          windows for about a minute, leave them alone; screenshots in apps\desktop\test-results\screens
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\test.ps1 -Live -Ui

# T22 performance measurement (needs Ollama with qwen3:8b; about 4 minutes; results in
# apps\desktop\test-results\t22.json). Runs its own API on 8776 and gateway on 18789.
cd apps\desktop; $env:VOID_LIVE = '1'; npx playwright test t22; Remove-Item Env:VOID_LIVE
```

## Using the desktop

- **Stop:** the red Stop button in the top bar, **Ctrl+Shift+S** anywhere in the window, or "Stop all runs" in the tray menu cancels every active run. The core shows STOPPED for a few seconds.
- **Neural core states:** IDLE (slow sway), QUEUED (pulses between API and database), EXECUTING (pulses along the routes in use; one orbiting light per active run, listed under the brain), ERROR (red), STOPPED (grey, almost still), DISCONNECTED (grey; the API or event stream is down). Listening, speaking and approval states arrive with voice and approvals in Phase 3.
- **Tray:** left-click shows the window; the menu has Show, Ambient orb, Stop all runs and Quit. Closing the main window quits V.O.I.D.
- **Brain tile** (Home, top right): drag to turn, scroll to zoom, double-click to reset; arrow keys, + and - work when it has focus. Hover or click a region for what it is. Below it: active runs (click to open the chat, square to stop) and the state of each part.
- **Ambient orb:** Settings → Ambient orb (or the tray menu). A 220 px always-on-top core in the bottom-right corner; drag it anywhere; hover for Open and Hide.
- **Appearance** (Settings, saved per Windows user): 3D on/off, motion (follow Windows / reduced / full), 30 or 60 fps cap, low-power core during runs (default on: 30 fps and half the particles while the model works), colour (cyan or amber), intensity.
- **Diagnostics** (Settings): health of each component, event stream state, measured core frame rate, GPU, log folder. Every 10 s the core also writes a `frames ...` line to `desktop.log`.

What `dev.ps1` does, in order:

1. Stops processes left by a previous session that died (only PIDs recorded in `%LOCALAPPDATA%\VOID\run\dev.json` that are still VOID's).
2. Starts the Postgres container if it is not healthy, then applies any pending database migrations (`alembic upgrade head`).
3. Builds the desktop shell (unless `-NoBuild`).
4. Generates a fresh 256-bit owner token for this launch.
5. Starts the API hidden, waits for `GET /healthz`. The API writes the OpenClaw config and persona files, starts the gateway in a kill-on-close job and waits for its readiness probe in the background; until then the window shows the runtime as starting or degraded.
6. Opens the desktop window with the token in its environment.
7. When the window closes (or Ctrl+C), asks the API to shut down gracefully (20 s), then force-stops it. The gateway exits with the API.

Ollama is started if it is not running. Any model will do; `python -m void.models` names the ones that suit this PC.

## Using voice and tools

- **Tools:** used from chat. The fixed registry — List windows and Read a public page (read-only, no approval), Open a note in Notepad and Write a spreadsheet (approval), Screenshot (approval; whole screen). For an approval-gated action: Preview → read the exact preview and hash → Approve → Execute. The green "Verified" line plus the outcome JSON is a checked postcondition, not a guess. Files are written inside the VOID workspace (`<data_dir>\workspace`, i.e. `%LOCALAPPDATA%\VOID\workspace` on this PC unless `workspace_root` is configured); editing arbitrary existing files is deliberately not offered.
- **Approvals screen:** every preview created, with risk, status (pending/approved/denied/consumed/revoked/expired) and expiry time. Approve or deny pending ones; revoke approved ones before they run. Approvals expire after five minutes and work once. Changing the arguments after approval invalidates it — that is the tamper defence (T17) working as designed.
- **Voice:** the voice button starts a conversation: talk, pause, and V.O.I.D. acts and answers aloud, then listens again. Say goodbye, press End, or stay silent for three minutes to finish; Interrupt cuts a reply short and listens at once. The microphone button only dictates into the message box. Mute turns microphone and speech off. Install the natural voice with `scripts\setup_voice.py`. The face button on the brain tile, or Settings → Appearance → Show, switches between the brain and the face.
- **Settings → Voice:** transcription engine and microphone status, current voice state, and the mute checkbox. The whisper model files live on `<models folder>\whisper` on this PC (`asr_model_root` setting).
- **Volume while it talks:** one level from the first word to the last. V.O.I.D. no longer gets quieter to listen for you.
- **If V.O.I.D. answers itself:** it should not. Please keep the log: `%LOCALAPPDATA%\VOID\logs`, lines with `after echo removal`. They give the level before and after and the measured delay of the speaker. Less than 15 dB of difference means the echo is not being found.
- **Test account for broader desktop control:** UFO-style automation stays disabled until it can run in the separate standard account. The owner creates it once, elevated: `powershell -ExecutionPolicy RemoteSigned -File scripts\setup-test-account.ps1` (prompts for a password; the script stores nothing). Remove it later with `Remove-LocalUser -Name voidtest` in an elevated shell.

## Teaching V.O.I.D. your voice

Settings → Voice → **Teach me your voice (about 2 minutes)**. Sit where you usually sit, at your usual volume, and follow the four steps: read a text, say four short words, stay quiet while V.O.I.D. speaks, then talk over it. Do it again after changing the microphone or the speaker. Nothing is recorded to disk, only numbers that describe the voice.

- **Talking over it:** say anything, in your normal voice. It falls silent, listens, and answers. This also works before your voice is known; then anyone in the room can do it.
- **Others:** "+ Add a voice" teaches it another person; there are places for at least three voices with yours. "Whose voice is this?" tells you who it hears. Someone with a voice very much like yours can pass for you. This is not a login.
- **"Try talking over me"** repeats the last step alone, to see whether it hears you in this room.
- **It does not hear you over itself:** the speaker is much louder than you at the microphone. Turn it down or move it away from the microphone.
- **Misheard words:** look at the wrong word on the Memory page under Speech and correct it once.

## Gaming and notifications

Settings → **Gaming and notifications**.

- **Low power, Automatic:** turns on when another program uses more than 35% of the graphics card for 8 seconds and holds at least 700 MB of its memory, or a full-screen game starts. A moving wallpaper or a web page draws busily too, but needs hardly any of that memory, so the models stay. It turns off after 45 seconds below 15%. The top bar shows "Low power". Measured: graphics memory in use fell from 10.4 GB to 0.9 GB. `qwen3:8b` takes about 6 GB while it answers and for a minute after.
- **Slow first answers:** this happens when the models are on a USB hard drive. Launch loads your last mode's model (`preferred-model.txt` — Deep is `qwen3:14b`) while the database comes up; the desktop also warms that model when it connects. The first boot after a reboot can still take one to two minutes from that disk; later answers are seconds. Moving `OLLAMA_MODELS` to an SSD makes cold start much faster. Auto low-power waits 90 s after start so a GPU spike from the desktop does not unload the model.
- **Long voice requests:** listening waits for a real pause (about 0.7 to 1 s after a finished sentence, longer when it sounds unfinished) and allows up to three minutes per turn. Say anything over a long reply to cut it, also before voice setup. Quiet / low-pitch speech is boosted before recognition.
- **Loading screen:** until a model that can talk is loaded, and for eight seconds at most, the desktop shows a loading gate instead of the chat window.
- **Files:** project artifacts and chat files show the full drive path, Preview, Open, and Folder.
- **Notifications:** every Windows toast (apps, Phone Link, Bluetooth, system, hardware) is watched. V.O.I.D. says which app it is from and asks before reading the text. If you are in a voice conversation, it waits until that ends, then announces. You can also press Show on the card. Toasts that were already there when V.O.I.D. started are listed but not spoken.
- **Nothing is announced:** turn on Settings → Gaming and notifications → Announce; unmute voice; grant Windows access (Settings → Privacy & security → Notifications). Programs that never post a Windows toast cannot be seen.

## Talking and chatting

- **Greeting:** a new chat and a new voice conversation open with a short greeting. Teach the name it uses once: "call me Captain".
- **It keeps talking:** a reply may end with a question. "That will be all", "stop" or a goodbye ends the subject; V.O.I.D. then stays quiet and listens. "Goodbye" and "stop listening" close the voice link.
- **How a reply was made:** while V.O.I.D. works, the chat shows its reasoning and each step as it happens. Afterwards one line sums it up; click it to read the steps, and a step to read what came back.
- **Open window or a new one:** the window or tab that is already open is used without asking. Say "open a new one" for this time, or "always use a new window", "always ask me which window to use" and "always use the open one" for good. This is kept in `%LOCALAPPDATA%\VOID\personal\habits.json`; deleting that file starts over.
- **It learns by itself:** when it is quiet, V.O.I.D. keeps lasting facts and preferences from what you said. They are marked "learned" on the Memory page, where they can be changed or deleted. Settings → Gaming and notifications → "Learn from our conversations" turns it off.

## Documents and artifacts

Ask for a report, a presentation, a Word file, a spreadsheet, a PDF or an artifact, about any subject or about the conversation ("make that a PPT"). It opens beside the chat; on the Tasks tab beside the tasks. The buttons above it copy, reload, show the folder, open the file in its own app, or fill the window. Files are in the workspace; a click on one in the mail box opens it too.

## Models

Settings → Models is one list of everything V.O.I.D. works with on this PC: talking, code, pictures, videos, listening and speaking. Each row shows what the model is used for, what it can do, its size and licence, and the path of its file; a click on the path shows it in Explorer.

- **V.O.I.D. brings no model.** It works with every open model that Ollama can load, from Ollama's library or from Hugging Face. Each model has a licence of its own, named beside it; that is between you and its maker.
- **Adding one:** drop a file or folder on "Add a model", choose it, or type its path. V.O.I.D. reads what it is, says so, and puts it where it belongs. Nothing is moved or deleted. A language model (GGUF, also in several files, and with its eyes when they lie beside it) on the drive of your Ollama folder is linked in and takes no second room; from another drive it is copied. Pictures, videos and speech are used where they lie. A name such as `qwen3:14b` or `hf.co/maker/model-GGUF:Q4_K_M` is fetched instead.
- **Every model is set up by itself** from what it says about itself: how long a conversation it was made for, whether it uses tools, sees pictures and thinks, and the settings its maker chose. Older, smaller and larger models are treated the same way.
- **Optimise** goes further, for one model or for all. It tries a few settings on this PC and keeps those that are clearly faster, then gives the model small tasks with one right answer: a short talk, an invoice, a tool, a query, a mistake in a program, a whole page, a long report, a picture. The bars show how well it did. The best model for each kind of work then does it. A picture or video model is tried at its usual size, and smaller when the graphics card cannot hold that. It takes a few minutes for each model, longer from a slow drive, and stops by itself when you ask something. The results are in `%LOCALAPPDATA%\VOID\personal\measured.json` and count only for this PC and this file.
- **Who does what:** choose a model for a kind of work and it stays, whatever Optimise says. Your choices are in `choices.json` in the same folder, not in the program.
- **"Runs partly in memory, so slower":** it is larger than the graphics card. Models of the kind that use only a part of themselves for each word still run well that way; others are slow. "Too large for this PC" means it would not fit into card and memory together.
- **Where models live:** "Where V.O.I.D. looks" at the end of the page. `OLLAMA_MODELS` for Ollama's, `image` and `video` beside it for the others. V.O.I.D. also finds models in ComfyUI's folders and in a folder `ollama-models` on the drives C to G; `VOID_MODEL_DRIVES` names other drives to look on (`DE`, empty for none).

### Quick answers first

One model works at a time, and the graphics card is only cleared for another one when that is worth it.

- **A large model on a slow drive** takes minutes to load. If a smaller one is here that is ready in half the time or less, that one answers first. A line at the top says so, and when the better one takes over. The change happens between two answers, never in the middle of one. For a slow drive, Settings advises such a small model.
- **While it is on its way** the large model is read into the memory that Windows does not need at the moment. That uses neither the graphics card nor the processor, and pauses during a game.
- **Pages, code and documents:** when Optimise found a model that is clearly better at this work, it is taken if it can be there within about 25 seconds. If it is further away, the loaded one does the work now, and the better one is brought near for the next time. A line says when it is ready.
- **A model that is larger than the graphics card** is shared between the card and the processor. The driver tells Ollama how much a program may take, not how much is free, so Ollama fills the card over the brim, and Windows then moves pieces to and fro. V.O.I.D. says itself how many layers go on the card and leaves room for the desktop. Qwen 4 on a 16 GB card writes about 20 tokens a second that way instead of 3. Models that fit are left as they are, and so are PCs with several cards.
- **Models with a very large word table**, such as Qwen 4, leave that table on the drive and look up single words in it. From an SSD that is quick. From a turning disc it is about a hundred times slower, so V.O.I.D. keeps the table in free memory; that comes before the first answer. Measured from a USB hard disk: without it the first answer took more than eight minutes. Keep it on an SSD if there is room.
- **A model that needs more than half of the memory** beside the card, such as Kimi Linear with 32 GB, is not copied into memory but used from its file. That works, but every other open program makes it slower. It is a model for a question now and then, not for quick talk. While it is loaded nobody can answer: it needs the whole graphics card, and what does not fit into the memory comes from the drive at that moment. From a USB hard disk that takes about three minutes for Kimi Linear (measured: 183 seconds, after three minutes of reading ahead while another model answers), and much less from an SSD.
- **"Windows has … GB left to give to programs"** means the memory together with the page file, not only the memory itself. A model on the graphics card counts there too. Close programs with many windows, or give the page file more room.
- **While it works** V.O.I.D. keeps the PC from falling asleep by itself: during an answer, a project, a video, a download and Optimise. `powercfg /requests` in an administrator's window shows it.
- **Afterwards** the talking model comes back after two minutes without a wish, so that "make the button red" is still quick.
- **A model that you picked in the chat** is brought at once, in the background. Until it is there another one answers, and a line at the top says who and how long it takes. From then on it answers everything, also what you say aloud, until you pick another one or Auto. If you pick another one meanwhile, the first is not read to its end. Pages, code and documents wait for the picked one.
- **One at a time:** a hard disk that reads two large files at once is many times slower at both. What somebody waits for is read first, and the rest waits: the model for the answer, then speech recognition, then the larger model.
- **Ollama gives up** on a model that takes more than five minutes to load. V.O.I.D. therefore reads it into memory first, and gives Ollama 20 minutes when it is V.O.I.D. that starts it; set `OLLAMA_LOAD_TIMEOUT` yourself otherwise. Two programs that read from the same hard disk at once make both several times slower.

## Pictures and videos

**Picture** and **Video** are two buttons under the message box. With one of them on, the text describes what to make, and a line above it holds the format, the quality, and for a video the length. The list of models beside them shows the ones for pictures and videos as well: picking one there turns the button on. The settings stay until you change them; the cross, or the button again, goes back to the chat. "Auto" and "Any length" leave it to your description.

Or ask in the chat or by voice, without a button: "draw a dragon over a neon city", "a logo for my shop called …", "a wallpaper with rain on glass". Then "another one", "make it wider", "make it darker", "as an oil painting". A wallpaper gets the shape of your screen. Pictures are saved in `images` in the workspace.

"Make a video of waves on a rocky coast, 8 seconds" makes a short film with its own sound; "make it move" lets the last picture move. Videos are MP4 files in `videos`, up to 10 seconds long, and carry the note that AI made them.

- **Before the first one:** V.O.I.D. needs a small engine (24 MB) and a model. It asks before it fetches them. If a model is already on the PC, for example in ComfyUI's folder, only the engine is fetched. Settings → Models shows what is there, what each model is good at, and its licence.
- **Which model:** the best one that is here, or the one you pick. For changing a picture and keeping the rest of it, FLUX.2 klein is used when it is installed; without it the picture is painted again from the changed description.
- **Which drive:** keep the models on a fast drive. From a USB hard drive every picture takes minutes to start, because the model is read again each time. "Copy it to the fast drive" in Settings keeps a second copy there and uses that one.
- **Moving a model:** Settings → Models → Move it. From then on V.O.I.D. no longer needs the program it came from, and that program no longer finds the files. On the same drive this takes a second; on another one each copy is checked before the original goes.
- **MiniMax H3** may not be used in the European Union, the United Kingdom, South Korea and the United States. V.O.I.D. does not offer it when Windows is set to one of these regions.
- **While it paints** the chat model leaves the graphics card and comes back afterwards, so the next answer can take a few seconds longer.
- **It did not work out:** the reply says why. More is in `%LOCALAPPDATA%\VOID\logs\pictures.log`.

## Code

Chat and Code are two tabs at the top of Home. Open a folder, an artifact or start something new; the tree shows only that folder. V.O.I.D. answers about the open file, and "Review" under a block shows its change beside the old text: take it or leave it. **Ctrl+K** changes the selected lines. The terminal below is a real one. Tree, terminal and chat can be hidden with the buttons or under View.

## Tasks

Say or type "schedule a task" and answer the questions one at a time, or fill in the form on the Tasks tab. "Activate and run" does it now and stops when it is done; "Run again" repeats it. With a weekly schedule it runs at its time, and the checkbox under the task turns that off. A task you start yourself does not ask for approval again. Files are saved in the workspace under `projects\`, named after the task. Closing V.O.I.D. does not cancel a run: it goes on at the next start.

## Backups

`powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts\backup-db.ps1` writes a dump to `%LOCALAPPDATA%\VOID\backups` and removes those older than 14 days. An update does this by itself; otherwise it is not automatic. It holds chats, memories, tasks and permissions, and not the files V.O.I.D. made, nor its settings.

**Bringing one back.** Close V.O.I.D. and leave Docker Desktop running. The present chats are kept under another name, so nothing is lost when it was the wrong file:

```powershell
$file = "$env:LOCALAPPDATA\VOID\backups\void-20270102-190429.sql"   # the one you want
docker cp $file void-postgres-1:/tmp/void.sql
docker exec void-postgres-1 psql -q -U void -d postgres -c "CREATE DATABASE void_restored"
docker exec void-postgres-1 psql -q -v ON_ERROR_STOP=1 -U void -d void_restored -o /dev/null -f /tmp/void.sql
docker exec void-postgres-1 psql -q -U void -d postgres -c "ALTER DATABASE void RENAME TO void_before" -c "ALTER DATABASE void_restored RENAME TO void"
docker exec void-postgres-1 rm /tmp/void.sql
```

Go on to the last but one step only when the one before it reported no fault. Then start V.O.I.D. Tried on 2 January 2027 with a database of 14 MB in a container of its own: all 19 tables came back with the same content.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Window shows "VOID API is not reachable" | API not running or crashed | Start through `dev.ps1`, not by launching Electron directly; read `%LOCALAPPDATA%\VOID\logs\api.log` |
| Runtime shows degraded right after launch | Gateway still starting (10–20 s) | Wait; if it stays degraded read `openclaw-gateway.log` |
| Gateway exits with code 78 | Invalid OpenClaw config | Check `openclaw-gateway.log`; config is regenerated at each start from `void/runtime/openclaw_config.py` |
| `dev.ps1` says port 8765 or 18789 is in use | Another VOID or OpenClaw instance | Close it; `dev.ps1` only kills processes it recorded |
| Database unreachable | Docker Desktop not running | Start Docker Desktop, rerun `dev.ps1` |
| Database port is taken | Another program uses 25432 | The start script takes the next free port by itself. It was 55432 before; Windows can reserve such high ports at a restart |
| An update did not work | The window says why; the old version is back | Read `%LOCALAPPDATA%\VOID\update\update.log`, then press "Update now" again |
| An app records silence | It listens to another device, often a virtual one | V.O.I.D. names the device and offers to switch. By hand in Audacity: Audio Setup → Recording Device |
| Blank or broken window | Renderer error | Read `%LOCALAPPDATA%\VOID\logs\desktop.log` |
| Model claims abilities it does not have | Persona files replaced by hand | Restart; VOID rewrites them at every start |
| Core area is empty, caption shows "3D view unavailable" | WebGL could not start (driver or remote session) | Status still shows as text; turn 3D off in Settings to hide the message; update the GPU driver |
| Core looks dim | Intensity set low or amber palette on a dim monitor | Settings → Visual intensity |
| UI harness fails while you use the PC | Its windows are visible and real; clicks or covering them change the result | Rerun without touching the windows |

## Logs and runtime data

| Data | Location | In Git |
|---|---|---|
| API log | `%LOCALAPPDATA%\VOID\logs\api.log` | No |
| Gateway log | `%LOCALAPPDATA%\VOID\logs\openclaw-gateway.log` | No |
| Desktop main-process log | `%LOCALAPPDATA%\VOID\logs\desktop.log` | No |
| Updates: what was chosen, the fetched file, the log | `%LOCALAPPDATA%\VOID\update\` | No |
| OpenClaw config, state, persona workspace | `%LOCALAPPDATA%\VOID\openclaw\` | No |
| Picture engine and its log | `%LOCALAPPDATA%\VOID\engines\pictures`, `%LOCALAPPDATA%\VOID\logs\pictures.log` | No |
| Conversations, runs, events, audit | Postgres volume `void-pgdata` | No |
| Secrets | Windows Credential Manager, service `VOID` | No |

## Phase 0 smoke demonstration

From the repository root in PowerShell:

```powershell
powershell -ExecutionPolicy RemoteSigned -File .\scripts\phase0-smoke.ps1
```

`-ExecutionPolicy RemoteSigned` applies to that one process only; it does not change machine policy. The script needs Ollama running with `qwen3:8b` pulled, takes about a minute, starts the pinned OpenClaw gateway with a fresh token, runs both spikes, stops the gateway and deletes the token.

## Starting pieces by hand

- **Ollama:** the Ollama tray app starts the server on `127.0.0.1:11434`. Check with `ollama list`.
- **OpenClaw spike gateway:** use the smoke script; it sets the isolated state dir and embedding environment variables. Do not run `openclaw onboard` or `openclaw gateway install`, which create a scheduled task and a profile under `%USERPROFILE%\.openclaw`.
- **Render bench:** `cd spikes\render-bench; npm install; npm run dev`, then open `http://127.0.0.1:5179/?particles=60000` (add `&fps=30` for low-power mode).

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Chat returns 503 right after gateway start | Model-runtime sidecars still starting | Wait for `session_status` to return 200 |
| Ollama downloads land on `C:` | Server started before `OLLAMA_MODELS` was set | Quit Ollama from the tray and start it again |
| Gateway exits with code 78 | Invalid config | `openclaw config validate` with the same `OPENCLAW_CONFIG_PATH` |
| Empty answers or wrong tool from local model | Model limitation (see acceptance report) | Use VOID-driven runs; try qwen3:14b |

## Data locations

| Data | Location | In Git |
|---|---|---|
| Spike gateway state and transcripts | `spikes\.openclaw-state\` | No |
| Spike results | `spikes\results\*.json` | Yes (synthetic data) |
| Models | `<models folder>` | No |
| Upstream checkouts | `references\` | No |
