# Progress log

**Current state:** version 0.8.35, the first release. Phases 0 to 7 and the updates H1 to H35 are pushed. Phase 8 is being built. Status and test results per phase: [`ROADMAP.md`](ROADMAP.md).

Older entries name files that are no longer here: the plan of the beginning (`VOID_BUILD_SPEC.md`), the experiments in `spikes/`, and the evidence in `docs/acceptance/`. They are in the history, [as of 2 January 2027](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/tree/2bc58a834ebe84e44b9e5a923c603ac8c7475241).

## H35 First release, version 0.8.35 (2 Jan 2027, Phases 4, 5 and 8)

- **Releases are signed.** V.O.I.D. takes a new version only when it carries the signature of its owner, over its number, its content and the commit it was built from. Before, whoever could publish on the account of this project could have sent a harmful version to everybody. The secret key is not on GitHub.
- **Commands from the chat may do less.** Refused are now those that would read saved passwords or keys, weaken the protection of Windows, or hide what they do. Something that starts by itself from then on is made only when the owner spoke of it. In a reply that has read a web page or the screen, nothing is sent out unless the owner asked. Nineteen everyday commands that look a little like these were tried, and all of them still run.
- **The newest models are looked up.** The list of the setup program now goes from needed over recommended to good to have, each with its size and what it is for. Below it stand models that came out since V.O.I.D. was last tried, looked up at that moment in the library of Ollama, when they fit the PC, can use tools and are used by many. The same is in Settings. They are marked as not tried yet and never ticked: nobody knows how well they do in V.O.I.D. until Optimise has measured them. The look takes 5 to 9 seconds, and without the internet the list of this version stays.
- **A fresh start for everybody:** a new test makes a database the way the setup does and finds no row in it, and no name, habit or choice. Every line ever pushed was compared with the real chats, memories and settings of the PC it is made on. There were no keys, no memories and no private messages. A few sentences once spoken to V.O.I.D., such as "take a screenshot", had become examples in the tests; the recognisable ones are replaced.
- **Unused files are gone:** the experiments of the first phase, helper scripts that nothing calls any more, and the papers about how V.O.I.D. was built. Before each was taken out, the whole repository was searched for uses of it. The script that draws the icons has a name that says so: `scripts/build_icons.py`.
- **The documents are renewed.** The security page is in the main folder, so that its links and pictures work in the Security tab of GitHub too. The README leads to the download first and shows the pages of the setup program. Every link in every document was followed.
- **The checks on GitHub** use building blocks that are fixed to exact commits. They also build the setup program with the Node.js that V.O.I.D. needs.
- **Checked:** 1,343 unit tests, 93 with the real database, 87 of the interface and 59 in the real window passed. Eleven more, which need the real models or a microphone, were not run again for this version. Persona and brain are unchanged.

## H34 Updates, version 0.8.34 (2 Jan 2027, Phase 8)

- **V.O.I.D. looks for new versions** once a day on its page on GitHub, and when the owner asks for it. A line at the top of the window says what is new, with three choices: **Update now**, **When I close V.O.I.D.** and **Later**. The same is in Settings, where the daily look can be turned off.
- **Nothing is installed without a choice,** and no model can make that choice: it exists only as a button. If V.O.I.D. is busy with a task, it says so before it stops that.
- **The file is checked twice** against the SHA-256 that GitHub names, when it arrives and again right before it is used.
- **The chats are saved first, and the old version is kept** until the new one is ready. After a fault it is put back, also when the PC was switched off in the middle. The turning brain is on the screen meanwhile and says what is being done.
- **How it was tried:** the setup program of this version was installed into a scratch folder and updated to one that only carries a higher number. A file that had been changed on the way was refused. A fault in the middle brought the old version back, each file as it was, in 19 seconds. Then the update worked, in 87 seconds. In a second copy, fetched with Git, the whole way was gone through with the real window and the real database: start, close, save, update, open again. From closing to the open window it took 111 seconds. Not tried: switching the PC off in the middle for real, and an update between two versions that differ in more than their number, because this is the first release.
- **A backup keeps all letters, and was brought back for the first time.** The script that saves the database went through a place where Windows changes every letter outside English. It no longer does. A backup of 14 MB was restored into a separate database, and all 19 tables had the same content. How to do it is in [`OPERATIONS.md`](OPERATIONS.md#backups).
- **The version number follows the plan:** 0 until every planned phase has passed, then the phase that is being built, then the number of the update. A test compares all places that name it.
- GitHub tries the same on a clean Windows PC after each change to the setup program: install, compare, build the window, update, uninstall.

## H33 Public release (1 and 2 Jan 2027, Phases 3, 7 and 8)

- **A film of the program at work**, recorded in the real window with the real models: [`docs/video`](video/). Waiting times in it are shortened, and each one says by how much.
- **Three weak spots closed.** A personal script could reach Python's own file functions by a detour; it now runs alone, without V.O.I.D.'s secrets and with a time limit. Text from a web page can no longer get a script started or kept that the owner did not ask for. And a website whose name only looks like a known one no longer passes for it. Details: [`SAFEGUARDS.md`](SAFEGUARDS.md#h33--public-release-1-january-2027).
- Personal scripts can do more than before: lists, loops, functions and the modules they were always meant to have.
- **On a PC without a graphics card** replies start in "Quick" until the owner chooses, because thinking first takes minutes there. Tried with such a PC simulated on this one: no card, 16 GB, one model of 3.3 GB, and the fast processor of this PC. Short answers took 47 and 63 seconds in Quick. In Balanced they took 1¾ and 3¾ minutes, the longer one with about 1½ minutes for loading the model. All of them were right, and the model used its tools.
- **Long work is no longer cut off while it moves on.** A reply ended after 20 minutes in total, and a step of a task after 8 to 40. On a slow drive a video of five seconds takes longer than that, and on a PC without a graphics card a long report can. The limit now counts from the last step that was reached, and the message says so.
- **Videos from a slow drive are made about twice as fast:** five seconds with sound took 11 minutes instead of 23 from a USB hard drive, with the 16 GB card of this PC. The video model is larger than a 16 GB card, so the engine looks into its file again at every step, and Windows had forgotten the beginning by the time it reached the end. V.O.I.D. now holds on to as much of the file as there is room for.
- **Fewer refusals for pictures and videos.** A request with a known person in it was refused, sometimes, and film characters fell under that too. Now only sexual content and minors in such a context are refused. Characters of films, comics and games look as real as the owner asks, and people who really exist are painted. "Make a thumbnail" and "a hyper realistic edit of ..." are understood without the Picture button.
- **A character stays lifelike when the actor is named too.** "Andrew Garfield's Spider-Man against Doctor Doom" came out painted, because the name of the actor made it a picture of a real person. V.O.I.D. now lists who is in the picture and what each one is: invented, a character, or a person who really exists. The character is painted as lifelike as asked, in the costume, without the actor's name. Seven requests, asked twice each with the real chat model, were all sorted correctly.
- **Thumbnails from the owner's own photos.** Attach up to six photos and ask for a thumbnail: the people are cut out on the processor in about a second each and set before a bold background with a title, in the formats for videos, Shorts and squares. Nobody's face is covered by a neighbour. "Another title", "make the background red" and one more photo change only that; a later change used to bring back an earlier title or colour. The photos stay as they are, apart from light and colour. The small model for cutting out (176 MB) is fetched after a yes.
- The window no longer gets a few pixels taller each time a file opens beside the chat (at 125 % and 150 % display size).
- The buttons under the message box stay together. On a window about 1,500 pixels wide, the usual size on a laptop, the arrow for sending stood alone on a second line.
- **As many slides as asked for.** "Five slides" came out as ten: the number only steered the length. Now it is exact, the cover included, and what does not fit, with the sources, is in the notes under the slides.
- **A page with a small tool is made in one go.** A stopwatch was judged like an article, found too short and written anew up to three times. It is now judged by whether it works: 33 seconds instead of 145.
- **No story instead of a deed.** Asked to delete a file, V.O.I.D. answered that it had, and had done nothing, because it has no tool for that. What a reply says was deleted, moved, sent, installed, set or paid for is now checked against what its tools really did, before it is shown. If nothing did it, the reply says so and how to do it by hand.
- **Smaller graphics cards keep the standard.** V.O.I.D. counted a part of the smaller Gemma models as if it had to be on the graphics card, although it never is, and so held most of the model back from an 8 GB card. Fixed: such a card now carries the whole of Gemma 4 E4B, and a greeting takes 1.3 seconds instead of 38. "Translate that" and "shorter" no longer start a search on the web, which had made the small model forget what it was asked. What was measured, and on which PCs: [`HARDWARE.md`](HARDWARE.md).
- **Sums are worked out, not guessed.** The usual model of this PC wrote that 4,120 and 2,880 visitors make 6,990. Now the model only says which calculation answers the question, and V.O.I.D. does it exactly: "17 percent of 2,340", what is left of an income, a price per person, an average over three months.
- **Pages that do not fit are mended on the spot.** Text too faint to read gets the same colour lighter or darker, and what is too wide for a narrow window is made to fit. The model used to write the whole page again for that, up to three times, and could still fail.
- **Larger graphics cards get a better model.** From 20 GB on V.O.I.D. suggests Gemma 4 26B for talking, documents and research. What it suggests for a card with 12 to 16 GB is unchanged.
- **Closing the window ends V.O.I.D. at once.** With the small brain open, an error box appeared on closing, and V.O.I.D. stayed in the background until somebody pressed OK.
- **A Windows setup program.** It looks at the PC and says whether it is strong enough, asks where V.O.I.D., the language models, the models for pictures and videos, the ones for hearing and speaking and the finished files shall go, each on any drive, and suggests models for the graphics card, with size, licence and the room each drive needs. It runs without administrator rights, and uninstalling keeps chats, settings, models and files. Tried by installing, comparing every file, building the window and uninstalling again. Not tried on a PC that has none of the programs. It is not signed.
- **A measured minimum:** an NVIDIA card with 8 GB, and 16 GB of memory. See [`HARDWARE.md`](HARDWARE.md).
- **A new icon and start screen.** The brain in 3D: with a net over gold folds where there is room for it, and with fewer and deeper folds on small icons, each size drawn on its own, so that it is plainly a brain at 16 pixels too. While V.O.I.D. starts, the brain turns, without stopping when the PC is busy. The brain in the window is as it was.
- **Looked through for the public:** every file for keys and personal details, all earlier versions for keys, all packages for known faults, and the places where V.O.I.D. touches the PC, the network and the disk by reading them. Details of the PC it was built on are out of the documents.
- **A licence:** [PolyForm Noncommercial 1.0.0](../LICENSE.md). Anyone may use, change and share V.O.I.D. free of charge, and nobody may sell it or use it in a business without asking its owner. [`CONTRIBUTING.md`](../CONTRIBUTING.md) says what goes for changes by others.
- **Licences of parts made by others** are now in the repository, with a list: [`THIRD_PARTY.md`](THIRD_PARTY.md). The icon in the taskbar came from a stock picture; V.O.I.D. now draws its own.
- GitHub now looks for keys, known faults in packages and weak spots in the code by itself, and takes reports of weak spots in private.

## Hardening: hearing, documents, Code, learning, pictures (30 and 31 Dec 2026)

Not a numbered phase. Follows H14–H18, after the owner had used them.

**Checks on the owner's PC (31 Dec 2026):** 1,052 unit tests passed and 1 was skipped, 89 with a database, 80 for the
interface and 55 in the real desktop window; `ruff`, `mypy` and the TypeScript checks are clean, and the API types are up
to date. With the real models: a conversation by voice from greeting to goodbye, talking over a reply, a story of five
minutes, a spreadsheet and a question about the news all passed. `npm audit` reports nothing. `pip-audit` reports one
known issue in Pillow 13.0.0 (CVE-2026-137940); Pillow 13.1.0 of 2 January 2027 closes it and is used now.

### H19 Hearing and voices (Phase 3)

- Voice registration is new: four short steps in Settings, with a try-out at the end in which V.O.I.D. talks and the
  owner talks over it. It keeps the owner and at least two more people, tells who spoke, and goes on learning how each
  one sounds. The old test refused the owner's voice; one bad moment no longer throws a voice away.
- Any words said over a reply make it fall silent, not only "stop". V.O.I.D. holds its breath for a moment, listens
  without its own voice, and either answers or goes on from the word where it was. This also works before a voice is
  taught.
- What is said during a reply is understood better: with the speaker 12 dB louder than the person, 69% of the words
  are read correctly, against 9% before.
- It answers about 0.7 to 1.0 s after the last word instead of 4 s, and waits longer when a sentence is not finished.
- Speech is one level throughout, as before. It is ready about 15% sooner and takes 5 processor cores instead of 18.
- A long story was once cut short although nobody had spoken. In what is left of an echo the recognizer finds the same
  stock phrases again and again ("Thank you.", "Let's go.", "Stop it."). Such words count only when they were read with
  certainty or when a second voice was noticed too, and a stock phrase alone never ends a reply. Nor does a text that
  nobody could have said in that time: it once read "Wait." 111 times out of 1.6 seconds of echo.
- When the PC is busy for a moment, the step that separates two voices rests until the next conversation, not until
  V.O.I.D. is started again.

Measured with recordings of 26 real people: 1.5 s of someone is recognised in 19 of 20 cases, and a stranger is taken
for them in fewer than 1 of 100.

Measured in four simulated rooms, at a desk, in an echoing room, with a loud speaker and with a very loud one:

| | Before the last changes | Now |
|---|---|---|
| Orders to stop ("Stop!", "VOID, stop.") that end the reply | not measured in this way | 31 of 32, after 1.2 s on average |
| Remarks of one to four words that end the reply, over a loud speaker | 34 of 108 | 48 of 108 |
| Suspicious moments of its own voice taken for a person | 1 of 167 | 0 of 167 |
| Needless pauses of one second in a story of five minutes | 5 | 1 |

**A loud speaker close to the microphone is still the weak case**: a short, quiet remark can go unnoticed there. Turning
the speaker down or using headphones helps.

### H20 Notifications (Phase 3)

- "Who is it from?" and "read it" are understood right after V.O.I.D. told about a message, by voice and in chat, and
  answered without a round of the model. The text is still read only when asked for.
- The bell and the mail box each have a small Clear button. A finished file opens from the mail box beside the chat or
  the tasks.

### H21 Documents and artifacts (Phases 3 and 6)

- Files open in an artifact pane beside the chat and beside the tasks: pages, slides, Word, Excel, PDF, pictures,
  code and text, each as it looks. The window widens to the left when there is no room.
- A document is written in steps: look it up, plan it, write each part from the pages that fit it, and take out
  figures those pages do not give. A report from an empty search says so instead of inventing one.
- Slides, Word files, workbooks, PDFs and web artifacts are designed, with drawings, charts and tables that belong to
  the content, in one look per document. A `.txt` or `.md` file is made only when it is asked for by name.
- "As an artifact", "as a PPT" and so on work in chat, for a follow-up ("make that a Word file") and in a planned task.
- A task that is running is no longer shown under Planned as well.

### H22 Window, menus and pages (Phase 2)

- The top bar moves the window, and each button on it is a separate area. The status bar shows live values that cannot
  be selected; Notifs, Inbox and Chats on it are buttons.
- File, Edit, Selection, View, Go, Run and Terminal do what they say, with themes and other settings under View.
  Right-click copies and pastes everywhere.
- Memory: a category shows its memories below, and no longer hides the others.
- Permissions: a category shows only its apps. Apps that fit nowhere are under "Other apps". "Allow all" is one button
  beside the search field, for what is shown.

### H23 Code (Phase 7)

- A real editor (Monaco) with tabs, folder tree, search across files, change marks, problems and a real terminal. Side
  menu, terminal and chat can each be hidden, and the panes keep a smallest width.
- Opening an artifact opens its folder and the files that belong to it. A folder of the owner's own can be opened too.
- V.O.I.D. answers about the open file and proposes changes, which are shown beside the old text and taken or left.
  Ctrl+K changes the selected lines. Tried with `gemma4:12b`: an inline change took 0.4 s, an answer with a changed
  file 5 to 9 s, and a change inside a file of about 290 lines hit the right place.

### H24 Working in apps (Phase 3)

- "Open Audacity and start recording" opens it once, presses its own record button and says so only when Windows
  reports that the app takes sound from a microphone. "Stop the recording" works at once and needs no model. This is
  one general way for recorders, players and timers, with no script per app.
- When an app records from a device that gives no sound, V.O.I.D. says which one and offers to switch. On the owner's
  PC that was a silent virtual device from Steam.
- Screen work reads the names and places of what can be pressed, so the model picks from a list instead of guessing.
  The same step is not repeated without an effect.
- The open window or tab is used without asking. "Always ask" or "open a new one" changes that, for one time or for good.

### H25 Learning (Phase 4)

- "Remember that …" takes about a second. It took over two minutes, because Ollama reloaded the model for it.
- While it is quiet, V.O.I.D. goes through what the owner said and keeps lasting facts, preferences and corrections. It
  never loads a model for this, stops when it is needed, and leaves out secrets, health and other private things that
  nobody asked to have kept. Such memories are marked "learned" on the Memory page and can be changed or deleted. A
  switch in Settings turns it off.
- The same thing is kept once: a new version replaces the old one, but what was learned never rewrites what the owner
  saved.

### H26 Pictures (Phase 7)

- Pictures are made on this PC, in the chat or by voice: "draw …", then "make it wider", "another one", "as an oil
  painting". The chat model writes the description, the picture model paints it, and the picture
  stands in the reply and opens large beside it. The graphics card is freed before and given back after.
- The model is Krea 2 Turbo, which reads letters well. V.O.I.D. finds a copy that is already on the PC, also in
  ComfyUI's folder, and can move it into its own. Nothing is fetched before the owner says yes, and every file is
  checked against a fixed SHA-256.
- The engine is `stable-diffusion.cpp`, a separate program that runs only while a picture is made, listens on this PC
  only and needs a key. ComfyUI is not needed.
- Not made: sexual pictures and lifelike pictures of real people.
- Tried with the real engine and model: see H28.

### H27 Models (Phase 4)

- Settings shows what this PC can carry, which model does which work, and the open models worth having,
  each with its maker, size and licence. A model is fetched with one click, or by name from Ollama's library or Hugging
  Face. V.O.I.D. ships none.
- Every model is tuned from what it says about itself: the longest conversation it was made for, whether it uses tools,
  sees or thinks, its maker's settings, and whether it fits the graphics card. That holds for older, smaller and larger
  models too, listed or not.
- The best installed model for each kind of work on this PC is taken by itself. A choice of the owner's own stays, and is
  kept in their personal folder, not in the program.
- The installer and the doctor advise models by the hardware they find instead of naming four fixed ones.
- A model that needs longer than five minutes from a slow drive is no longer given up, when V.O.I.D. started Ollama.
- A model that is larger than the graphics card gets as many layers there as really fit beside the desktop. Ollama alone
  overfills the card: Qwen 4 then wrote 3 tokens a second on the owner's PC, now about 20.
- The settings that a maker wrote into the file of a model are used. Ollama does not look there, so models from Hugging
  Face ran with settings of no one in particular.
- Some models never begin a form they are asked to fill in, because Ollama takes their first words for thoughts. Kimi
  Linear is one. V.O.I.D. notices at the first word and describes the form in the question as well; then they keep to
  it. Outlines, plans, notes and files need such forms.

### H28 Pictures and videos (Phase 7)

- Videos with their own sound, from words ("make a video of …") or from the last picture ("make it move"), with
  MiniMax H3. They play in the reply and open beside it. Each file says that AI made it.
- More picture models: Z-Image Turbo, free for every use and also for small cards, and FLUX.2 klein, which changes a
  finished picture and keeps the rest of it. Krea 2 Turbo stays the best for photos and lettering.
- Each model shows its licence and conditions. MiniMax H3 is not offered where its licence does not allow it (EU, UK,
  South Korea, USA).
- A model on a slow drive can get a second copy on a fast one, and V.O.I.D. then uses that. Loading from a slow drive is
  named as such while it lasts.
- The engine is told how much of the graphics card is really free. Before, it also took what Windows needs, and one
  picture took 7:41 minutes; now it takes 24 seconds from a fast drive.
- V.O.I.D. took its own picture engine for a game and would have gone into low power after each picture. No longer.
- The sound of a video is raised to an even level: the model's own is often hardly to be heard.
- From a slow drive the part that reads the words is read ahead in one go. On the owner's PC a video gets to painting
  after 85 instead of 150 s.
- Settings says beforehand when no drive has room for a model. One that is partly here only needs room for the rest.
- "Make it night" and the like keep the picture easy to see: V.O.I.D. tells the model where the light comes from.

### H29 One list of models (Phase 4)

- Settings → Models is one list in place of three sections: every model with its path, size, licence, what it can do and
  what it is used for.
- Adding is one field: drop a file or folder, choose it, type its path or a name. V.O.I.D. says what it is before it
  does anything. A language model on the drive of Ollama's folder is linked in without a second copy.
- "Optimise" measures a model on this PC, keeps settings that are clearly faster, and gives it tasks with one right
  answer for each kind of work. The best one then does that work. What the owner picked still counts more.

### H30 Quick answers first (Phase 4)

- When the talking model needs minutes from a slow drive, a small one answers until it is there. The window says who
  answers and when the better one takes over.
- Models are read into free memory before they are loaded. Ollama gives up after five minutes; now it does not come to
  that.
- After work with another model, after a picture or a video, and after a game the talking model comes back the same way.
- Reading ahead makes way for what is wanted right now, such as hearing or a model for pictures, and a file that two
  parts of V.O.I.D. want is read once.
- A load that Ollama gave up on is noticed and tried once more, with what was read by then. When Windows has too little
  memory left for a model, V.O.I.D. says so and how much is missing, instead of an error number.
- After a picture the model that the owner picked comes back directly. Before, a small one was loaded first for nobody.
- A drive that was read by two programs at once is no longer taken for a slow one for days.
- The large word table of a model such as Qwen 4 stays on the drive. On Windows Ollama would read it into memory. From a
  hard drive it is kept in free memory instead, and memory that a model only passed through is given back.
- A model that needs more than half of the PC's memory beside the graphics card is used straight from its file, for the
  same reason, and the part the processor works on is brought near before the first question.
- When V.O.I.D. closes, its model leaves the graphics card after ten minutes instead of a day.
- The PC no longer falls asleep by itself in the middle of an answer, a video, a download or a measurement. The screen
  still goes dark, and choosing Sleep works as always.

### H31 Fixed versions below OpenClaw (Phase 1)

- GitHub listed 108 known faults in packages that the pinned OpenClaw brings along, most of them in its own copy of npm.
  The affected packages are replaced by fixed versions, and that copy of npm is left out: it only installs plugins, and
  V.O.I.D. allows none. OpenClaw itself is unchanged, and its 19 live tests pass. It is an option and not used by default.
- `npm audit` now reports nothing in every folder with Node packages, not only in the main one.

### H32 Pictures in sight, models by name, calmer loading (Phases 3 and 4)

- "Picture" and "Video" are buttons under the message box, with format, length and quality, and as two of the ideas on
  the start page. Before, only the words "make a picture of …" led there, and nothing said so.
- One list for every model: chat, pictures and videos, each with its name, what it is good at, and whether it is larger
  than the graphics card or has to be fetched first. Models from Hugging Face no longer show their address, here and in
  the status bar, the messages, Settings and Activity.
- "Another one" and "make it darker" keep the model and the quality that were set for the last picture.
- A picked model comes in the background while another one answers. Before, nobody answered until it was loaded, and the
  usual model was read from the same drive at the same time: Kimi Linear took 460 seconds that way.
- One model at a time comes from a drive, what somebody waits for first. What the start script loads is not read a
  second time, and speech recognition waits for the first model when both lie on the same slow drive.
- A large model no longer meets speech recognition or the last model on the graphics card, where it failed to load.
- A moving wallpaper is no longer taken for a game. It had thrown out a model two seconds after it was loaded.
- Models that refuse tools together with a form, such as Kimi Linear, are asked again without the tools. Before, the
  first question after loading ended with an error.
- What a model looks up in its file at every word is read before the first answer instead of during it: the table of
  Qwen 4, and the part of Kimi Linear that Windows throws out of the memory while the rest is loaded. From the hard disk
  the first word took more than eight minutes for the one and three for the other. The model's file says where its
  layers lie.
- While one model leaves the graphics card and the next one comes, the line at the top no longer says that the first
  one answers.
- One load of a model at a time: a question for a model on its way waits for that load and does not start a second one.
- The clock moved from the top of the instructions to their end. A model keeps what it has read up to the first word
  that changed, so it had read all of the instructions again every minute. The first word of the usual model now comes
  after 0.4 seconds instead of 1.7 (eight questions, a minute apart).

### Documents (31 Dec 2026)

- The README is a guide now: what V.O.I.D. does, what it needs, installing it, first steps, each part with a picture,
  models, privacy, updating, removing and what to do when something fails.
- [`SECURITY.md`](../SECURITY.md) begins with what the owner decides and what leaves the PC. The safeguards of H6 to H18
  and H32 are added, and the checks made before a push.
- The pictures in `docs/images` were taken with the real models in a test profile, with made-up data.
- Seen while taking them: a length written as a word ("five slides") is not noticed, and the presentation had 16. A
  figure ("5 slides") only sets roughly how long it gets. Not fixed yet.

**Added third-party parts:** DTLN-aec echo model (MIT, `void/voice/models/LICENSE.txt`), Monaco editor, xterm.js and
node-pty (MIT), DOMPurify (MPL-2.0 or Apache-2.0), python-pptx (MIT), pypdfium2 (BSD-3-Clause or Apache-2.0), Pygments
(BSD-2-Clause). Fetched only on request and not part of the repository: stable-diffusion.cpp (MIT), Z-Image Turbo and
FLUX.2 klein (Apache-2.0), Krea 2 Turbo (Krea 2 Community License) and MiniMax H3 (MiniMax community licence). The last
two have conditions for commercial use that must be read before V.O.I.D. is sold with them.

## Hardening: conversation, tasks, PC control, layout, install (30 Dec 2026)

Not a numbered phase. Follows H11–H13.

**Checks on the owner's PC:** 586 unit tests passed, 1 skipped; 68 database tests passed; 55 desktop unit tests passed;
33 Playwright app tests passed, with every tab at three window sizes. `ruff`, `mypy` and `tsc` are clean. Three spoken
conversations passed with real speech recognition, two of them with the real model. A clean copy without personal data
installs, builds and passes the unit tests. The live tests that open Notepad or Excel, or look at the screen, were not
run.

### H14 Conversation (Phases 1 and 3)

- Chat shows the work as it happens: reasoning, each tool with what it works on, what was said in between, and what
  came back. When the reply is done this folds into one line, which opens again on a click.
- An answer appears evenly while it is written, and half-written marks no longer flash as text.
- V.O.I.D. can answer with a question, and offers quick answers as buttons. "That will be all", "stop" or a goodbye
  ends the subject with a short word, and it goes back to listening.
- A new chat and a new voice conversation open with a short greeting that fits the time of day and uses the name the
  owner taught. "Call me …" is remembered, and "forget that …" removes exactly one memory.
- "Latest" sits above the message box. In a new chat the heading and message box stay in place, and only the ideas
  below scroll.

### H15 Tasks (Phase 6)

- "Schedule a task" by voice or in chat asks for the same things as the form, one question at a time. The name may be
  left out.
- A task the owner starts runs through to the end without a second approval. It used to be offered again as ready to
  run. One with a schedule waits for its time.
- The Tasks tab is split into Live now, Planned and Finished, with one button for the next thing to do.
- Files are named after the task. Each used to be written three times with the same text; now it is written once.

### H16 PC control (Phase 3)

- V.O.I.D. searches inside apps: it finds the app's own search box, types, reads the results and opens one. It checks
  that the app is in front before it types.
- If the app, or the website, is already open, it asks whether to use that or a new one, and learns the usual answer.
- Looking at the screen also gives a numbered list of buttons, fields and text, so it presses a named thing instead
  of guessing pixels. It can scroll. Apps that name nothing are read by text recognition.
- It keeps short notes of what worked for a task. A personal script is offered only for a task that keeps coming back.

### H17 Voice and desktop (Phases 2 and 3)

- Speech has one level. Sentences differed by up to 5 dB, and the voice dropped when it thought someone was talking.
- Talking over a reply is noticed by adding up several looks instead of three strong ones in a row. In 134 simulated
  rooms it noticed 49 of 72 interruptions, against 35 before, about 1.4 s after the first word. V.O.I.D. never
  stopped for its own voice (32 cases). Someone else talking stopped it in 10 of 32, against 9. Beside a speaker 11 dB
  louder than the owner, about half still goes unnoticed; "stop" is a separate check and was not changed.
- The first words said over a reply are kept, and so is a quick answer given right after one. Both could be lost.
- "Turn it on.", "Log in." and other sentences that end in a small word are answered at once. They used to be taken
  for unfinished, which could cost 25 s.
- A reply that is cut short stops at once in the model too. It could go on writing unseen for a minute.
- "No thanks" is no longer heard as "Thank you", and "avoid" stays "avoid" unless V.O.I.D. is addressed.
- Every tab is checked at three window sizes for parts that are cut off or overlap. Smaller windows are possible, from
  1000 by 600.
- Form fields, lists and buttons are aligned the same way on every tab, and keyboard focus is visible on them.

### H18 Install and privacy (Phase 8, first part)

- `Install VOID.cmd` installs V.O.I.D. on another PC. The speech-recognition models are now fetched at setup; one of
  them was never downloaded on a new PC.
- Page lookups no longer send a link to the owner's GitHub account.
- More kinds of keys are recognised as secrets, so they are not stored or shown. A password field is never taken for
  a search box.

**Not tried:** the installer on a PC that has nothing installed; a search in the real Microsoft Store; a conversation
with a real microphone. Conversations were tried with recorded speech in a simulated room: greeting to goodbye, talking
over a reply, and a long story.

**Dependency audit:** npm, none. Python, one: CVE-2026-137940 in Pillow 13.0.0 (`ImageMath` can crash on a crafted
TIFF), as before. VOID does not use `ImageMath`, and no fixed version exists yet.

## Hardening: report pages, app checks, code checks (29 Dec 2026)

**Status:** pushed. Not a numbered phase. Follows H8–H10 and closes the failures listed there.

**Checks on the owner's PC:** 330 unit tests passed, 1 skipped; 61 database tests passed; 42 desktop unit tests
passed; 26 Playwright app tests passed, with accessibility checks on every screen. `ruff`, `mypy` and `tsc` are clean.
Tests that need a real model or a real microphone (`live`) were not run.

### H11 Projects (Phase 6)

- An Artifact is now a self-contained web page with contents, tables and sources, built only from the reviewed text.
  It was a plain `.md` file.
- Full report offers all five save formats: Artifact, Notepad, DOCX, spreadsheet and PPT.

### H12 Desktop (Phase 2)

- A preview opened while a task is running stays open when the task finishes, and a report fills the panel.
- The select arrows and brain labels follow the accent colour in every palette.
- The dimmest grey text is lighter, so it meets the contrast rule. Tabs are announced as tabs.
- The unused Agents, Tools and Workflows screens are removed. Their work is done from chat and Tasks.
- App tests use their own personal folder, workspace and an emptied test database, never the owner's.

### H13 PC control and code checks (Phase 3)

- The last names of one PC's apps left the product code. They are read from the personal profile (`tile_app`).
- The Steam price region comes from Windows instead of being fixed.
- A webpage ask always saves a webpage. A blocked tool says why it is blocked for that turn.
- Two faults found by the type checker are fixed: starting a new Audacity project called a function that did not
  exist, and a bad model-folder request crashed instead of returning an error. The Audacity fix has not been tried
  against the real app.

**Dependency audit:** npm, none. Python, one: CVE-2026-137940 in Pillow 13.0.0 (`ImageMath` can crash on a crafted
TIFF). VOID does not use `ImageMath`, and no fixed version exists yet.

## Hardening: personal split, PC peripherals, tasks (29 Dec 2026)

**Status:** pushed. Not a numbered phase. Follows H1–H7.

**Checks:** 323 unit tests passed, 3 failed, 1 skipped; 42 desktop tests passed. The failures are in
`test_apps.py`, `test_companion.py` and `test_toolbox.py`. `tsc` reports two errors in `synth.ts`, and `ruff`
still reports lint findings, so CI is red. Database and live tests were not run for this push. Fixed in H11–H13.

### H8 Personal split and PC control (Phase 3)

- Chat can read and change monitor brightness, speaker volume, and the microphone, and can revert the last of those changes.
- A brightness or sound ask is done on this PC. It is not turned into a cited-report project.
- Before a project runs, chat says in plain words what the project can access and what it can change.
- Chat commands cannot delete or rewrite VOID's own database or program files.
- Before calling a move safe, VOID inspects the real path and reports risk, in-use state, and whether
  the path is critical to Windows, an app, or VOID. The same check works on another PC.
- A correction of what VOID said or saw is not saved as a speech correction.
- Product VOID is generic. This PC's persona, lighting app, music app, monitor names, speech hints,
  keep-open windows, and model folders live in the local personal folder, not in a push.
- Memories are classified into folders and all standing memories are given to chat.
- VOID can save a personal task script only inside that folder, with no file, network, or system access.
- Driving a particular lighting app lives in this PC's personal adapter folder. The product loads whichever lighting adapter this PC has.
- Settings can browse or search model folders for Ollama, Whisper, Kokoro, speaker, and a later image model.

### H9 Projects (Phase 6)

- Task runs carry a depth, a multi-day schedule, and chosen save formats.

### H10 Desktop (Phase 2)

- Tasks page with a New Task form (online or offline, depth, schedule, save formats, Activate, Activate and run).
- Inbox, a status bar with counts, project runs shown in chat, resizable panes, and double-click rename.

## Hardening: model load, model choice, and public fetch pin (28 Dec 2026)

**Status:** implemented for push. Not a numbered phase. Follows H1–H5.

### H6 Model (Phase 3)

- A picked model stays picked. Auto still uses the coder for a webpage or code ask.
- The chosen model is loaded before the answer starts, and the worker log shows that load.
- A cold load may take up to 1200 s. Only the run deadline is reported as `run exceeded`.
- Speech recognition leaves the GPU while `gpt-oss:20b` is answering, so the model can stay in VRAM.

### H7 Public fetch (Phase 5)

- The page reader and downloads connect to the public address checked for that hop. TLS still uses the original host name.

## Hardening: PC hands, general work tools, desktop, security (28 Dec 2026)

**Status:** implemented and pushed. Not a numbered phase. Evidence: [`acceptance/hardening-2026-12-28.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/hardening-2026-12-28.md).

### H1 Voice (Phase 3)

- Stop-word spotting while VOID is speaking (`void/voice/spotter.py`).

### H2 Desktop (Phase 2)

- Permissions screen and app grants (`/v1/access/*`), IDE screen, app menu.
- Maximized Brain and Persona zoom set to 1.0; the compact window stays fitted.

### H3 PC hands (Phase 3)

- Screen look and click, Chrome UI Automation, lighting, volume, Steam, Edge, inventory, and window tidy after a task (the owner's keep-open apps stay open).

### H4 General work (Phase 3)

- Chat tools `run_python`, `run_shell`, `download_file`, `view_image`. No per-app scripts.
- After app-changing work, a screenshot must show the request done before VOID may claim success.

### H5 Security (Phase 5)

- Specialists cannot receive shell, download, image, screen, lighting, or close tools.
- Downloads are public HTTPS only. Images must stay inside the workspace. Child processes do not inherit `VOID_*` secrets.

## Hardening: voice, browser control, research, desktop identity (25 Dec 2026)

**Status:** implemented and pushed. Extends Phase 3 (voice/PC), Phase 4–6 chat control plane, and Phase 7 honesty — not a new numbered phase. Evidence notes: [`acceptance/hardening-2026-12-25.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/hardening-2026-12-25.md).

### Voice (owner only; no self-hearing)

- **Enrollment:** longer read (~28 s) with pitch + volume notes stored in the voice profile; wipe-and-relearn from Settings; live `OwnMap` of VOID’s room echo while speaking.
- **ASR clean:** owner-only spans; never fall back to raw mic echo (that was producing fake “sorry” / “yeah” turns). Mid-sentence silence waits lengthened (`END_SILENCE_S`, unfinished waits).
- **Barge-in:** cuts only with AEC residual + strong owner voiceprint (or stop-word); silent research no longer speaks “One moment…” mid-lookup (that cancelled Deep turns as `Reading a page: stopped`).
- **Speech lexicon / repair:** corrections, phrase snap, echo strip; migration `20261225_a8b9c0d1e2f3`.

### Browser and apps (do what was asked)

- **`open_website`:** keeps full YouTube/Google/Music search and watch URLs when the owner asked to search or play (previously stripped every URL to the site homepage).
- **Chrome:** opens via Chrome when named; for YouTube/Google tasks Chrome may open without saying “Chrome”; otherwise default browser. Model instructed to prefer `open_website` over looping `open_app`.
- **Honesty:** persona + runtime rules — never claim opened/played/created unless the tool verified it.

### Research and spoken Deep

- Deep research stays on when spoken; same-model lookup to avoid VRAM thrash on 16 GB; context **12k**; research text capped so answers still fit; spoken briefings prefer full conversation length.
- Web search retries across providers with a longer timeout.

### Desktop

- Mesh / taskbar icons: full-brain fit (contain, not crop); VOID.exe + AUMID shortcut so pins relaunch VOID not bare Electron; ambient orb with persona + Initiate link; notices bell; Database / Memory tags; artifact rail and chat approvals.

### Tests touched

`tests/test_apps.py`, `test_voice_duck.py`, `test_voiceprint.py`, `test_asr_clean.py`, `test_voice_turns.py`, `test_intent.py`, `test_speech_lexicon.py`, and related unit suites.

**NOT RUN as a full gate:** owner microphone voice setup end-to-end after this push; live YouTube watch-click inside the player (URL open is verified; in-page click is still out of scope).

## Phase 7: tool factory, sandbox, skills, evaluator (25 Dec 2026)

**Status:** implemented and gated; owner review pending. Evidence: [`acceptance/phase7.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase7.md).

- **Factory (`void/tools/factory.py`):** validated proposals only (`csv.summarize` template in Phase 7). Rejects secrets, path escapes, network capabilities, unknown templates. Missing-capability stub when the toolbox is asked for an unavailable tool (never auto-executes).
- **Docker sandbox (`void/tools/sandbox.py`):** `--network=none`, memory/CPU/time limits, non-root, static scan, disposable `%LOCALAPPDATA%\VOID\sandbox\<run_id>\`. Fail closed if Docker is down. Adversarial probes block host path, credential env, outbound network.
- **Service + API:** propose → sandbox test → draft; activate/pause/retire/rollback; execute active hashed versions only. Stop-all kills sandbox containers. Skills drafted after successful runs; owner activates.
- **Evaluator (`void/tools/evaluate.py`):** deterministic gates; optional model notes cannot override failures.
- **Desktop Tools screen:** factory catalog, propose, test report, Activate/Rollback, run active tool.
- **Persistence (migration `f7a8b9c0d1e2`):** `tool_definitions`, `tool_test_reports`, `skill_definitions`.

## Only the owner is heard; low power; private notifications (24 Dec 2026)

**Status:** implemented and gated. Also opens named Start-menu apps and HTTPS sites (`open_app` / `open_website`). **NOT RUN:** voice setup on the owner's own microphone and speaker, a real game, and a real incoming WhatsApp message.

**Correction:** the echo removal below did not work in the owner's room. V.O.I.D. went on answering itself. The simulated room used to test it was too kind: it did not reproduce a distorting speaker right beside the microphone. All five "interruptions" in the event log were V.O.I.D.'s own garbled voice, which passed the comparison of words. The promised log line never appeared either, because it was written only when a reply finished.

- **Listening:** the microphone is ignored while V.O.I.D. speaks, unless the voice setup has been done. With it, only allowed voices (owner plus any added people) reach recognition; noise is filtered first. See "Whose voice is it" in [`ARCHITECTURE.md`](ARCHITECTURE.md).
- **Spoken replies use the default model.** The owner's slow conversation (105 s for the first answer) ran on `qwen3:14b`, chosen as Deep, and was read from a USB hard drive.
- **Low power:** `qwen3:8b` answers while a game or editor needs the GPU. The Qwen models had not been removed.
- **Notifications:** only the app is named until the owner says yes.
- **Running programs:** V.O.I.D. can list them and say what uses the GPU.
- **Phase 6 faults fixed:** see [`acceptance/phase6.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase6.md).
- **Documentation:** README, roadmap with every acceptance test, security up to Phase 6 and beyond, API, operations, architecture, ADR-002. The Phase 5 and 6 evidence pages had wrong test numbers, now corrected or marked.
- **Gate:** ruff, mypy, pytest 216 passed / 1 skipped, build, TypeScript, vitest 40, UI harness 26 passed. Live, with a much more distorted echo than before: tasks and web 3/3; talking over a reply with a voice profile; a spoken request; a story told aloud for about six minutes without V.O.I.D. answering itself. The live tests ran before the Phase 6 fixes, which do not touch voice or chat.
- **Low-power switch on the real GPU:** 10.4 GB in use before, 0.9 GB after; the small model answered; the main model came back.

## Hearing, answers and a new default model (24 Dec 2026)

**Status:** implemented and gated. **NOT RUN:** the owner's own microphone and Bluetooth speaker. All echo figures below come from a simulated room.

Faults found in the owner's real chats: V.O.I.D.'s own sentences and invented "Thank you." turns were sent as the owner's words, titles were misheard, summaries came back vague because every spoken reply was limited to three sentences, and facts were answered from memory.

- **Echo removal (`void/voice/echo.py`):** WebRTC's echo canceller, fed with exactly what is being played. The delay of the speaker is measured from the sound itself, up to 1.2 s; the canceller alone failed at 0.5 s. What is left of an echo is silenced. Each reply logs how much was removed (levels only).
- **Second line (`void/voice/barge.py`, `asr.believable`):** a turn that repeats the end of a reply is dropped, and so is a short phrase the recognizer itself does not believe ("Thank" at 3%, against 85% when really said).
- **Talking over a reply:** the voice is lowered as soon as another voice is heard, then the reply stops. A sentence that breaks off in the middle gets 1.6 s to go on.
- **Recognition:** `large-v3-turbo` replaces `small.en`. 28 noisy synthesized sentences with film and product names: 1.6 to 2.9% wrong words against 2.9 to 3.2%, most of what is left being spelling ("season 2"); about 115 ms each; about 130 MB more memory.
- **Research before answering (`void/runtime/research.py`):** a short first step states what is asked and how long the answer should be, then V.O.I.D. reads the articles, searches and news itself. Costs about 1 s without lookups and 2 to 9 s with them; V.O.I.D. says that it is looking.
- **Search:** Bing and Google no longer exist in the search library and were silently replaced by others. Yahoo was the only engine that answered when measured; Wikipedia is read directly (`read_article`).
- **Model:** `gemma4:12b` is the default for Quick and Balanced; Deep stays `qwen3:14b`.
- **Gate:** ruff, mypy, pytest 191 passed / 1 skipped, build, TypeScript, vitest 40, UI harness 24 passed with one outdated label, corrected and rerun (6/6). Live: tasks and web 3/3; talking over a reply 3/3; a story told aloud for about five minutes with a loud echo produced no turn of its own, and a real "Thank you" after it was heard.

Not done: replies are still those of a 12-billion-parameter local model, which makes mistakes a large cloud model would not. Web search depends on one engine.

### Correction to Phase 6

The full gate had not completed when Phase 6 was committed: only its own UI test had run after the Projects screen went live. The whole harness has now passed with it. Gaps found since: a graceful shutdown marks running projects cancelled instead of resumable, runs are reclaimed only at startup, and a lease is not renewed while a step runs.

## Phase 6: process factory and durable background projects (24 Dec 2026)

**Status:** implemented and verified; owner review pending. Evidence: [`acceptance/phase6.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase6.md).

- **Validated DAG plans (`void/projects/dag.py`):** project plans are validated acyclic graphs (`agent`, `approval`, `artifact`, `notify` nodes). Cycles, self-loops, unknown edges, excessive retries, and secret-bearing prompts are rejected before storage. Includes `demo_report_plan(topic)` (Research -> Review -> Owner Approval -> Workspace Artifact -> Notify) and DST-safe weekly schedule math (`next_weekly_run`).
- **Durable persistence (migration `e6c2d9f5b318`):** `project_plans`, `project_runs` (with PostgreSQL worker leases `lease_owner`/`lease_expires_at`), `project_checkpoints` (per-node durable state), `effect_ledger` (unique idempotency keys), and `project_schedules`.
- **Worker & single durable scheduler (`services/api/project_service.py`):** acquires/renews PostgreSQL leases, skips confirmed `SUCCEEDED` checkpoints on crash/restart recovery (`reclaim_on_startup()`), pauses at `APPROVAL` interrupts until owner decision, writes real workspace artifacts, and guards side effects with the effect ledger (`CONFIRMED` is idempotent; `UNCERTAIN` fails closed and never auto-retries). Scheduler checks active runs to prevent overlapping executions.
- **Desktop Projects screen (`apps/desktop/src/screens/Projects.tsx`):** Process factory one-click cited report creation, Activate/Pause/Archive, Run now, Weekly schedule opt-in, live checkpoint progress with inline Approve/Deny for interrupts, artifacts, and effect ledger status.
- **Verification:** ruff lint/format clean, mypy strict clean (80 files), pytest 181 passed / 1 skipped, desktop build/typecheck clean, vitest 40/40, Playwright `e2e/projects.spec.ts` passed with axe checks. Local Postgres DB password also rotated in Postgres and Windows Credential Manager.

## Phase 5: dynamic agent factory (24 Dec 2026)

**Status:** implemented and gated; owner review pending. Evidence: [`acceptance/phase5.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase5.md).

- **Factory (`void/agents/factory.py`):** proposals are plain validated data. Unknown tools, wildcard memory scopes, unbounded budgets, fanout over 3, timeouts over 600 s, steps over 12, and secret-bearing instructions are rejected before storage. `propose_trio(topic)` designs a read-only Researcher, a Writer, and a Reviewer as drafts; researchers and reviewers can only read public sources.
- **Persistence (migration `d5b1c8e4a207`):** versioned `agent_definitions` and bounded `agent_runs`. Definitions are immutable once created; the owner moves them draft -> active/paused/retired, and changes are new versions.
- **Execution (`services/api/agent_service.py`):** VOID starts runs itself — the model cannot self-provision. Each run gets only its definition's tool allowlist, memory scopes (injected as labelled quoted data, capped), step cap and timeout, routed through the Phase 4 model router so `local_only` refuses cloud models with no fallback. Child runs inherit only the intersection of parent and child permissions, depth at most 2, fanout at most the parent's `max_children`. Runs are single-attempt, cancellable, audited, and failed honestly if the API restarts mid-run. Stop-all now cancels agent runs too.
- **Runtime restrictions:** `stream()` accepts `allowed_tools`, `extra_instruction` and `max_steps`; the toolbox enforces the allowlist even if the model asks for a disallowed tool. The OpenClaw runtime refuses restricted runs (fail closed).
- **Desktop Agents screen:** factory form (tools, scopes, lifecycle, limits), one-click trio creation, Activate/Pause/Retire, a run panel for active specialists, and an agent-runs table with status, depth, usage, errors and expandable output. It refreshes live on `agent.*` events. The active chat-runs list stays at the bottom.
- **Gate `scripts\test.ps1 -Ui`:** all green — ruff, mypy strict (74 files), pytest 173 passed / 1 skipped, UI harness 24 passed / 9 skipped (including the new Agents flow and axe checks), TypeScript clean, vitest 40. Live assistant tests 3/3 against real Ollama. Live voice NOT RUN this phase (voice code unchanged).

Honest limits: child runs are started from the API/UI linked to a parent run, not spawned by the model mid-run; agent runs do not orbit the brain (`events.run_id` belongs to chat runs) — they show live on the Agents screen instead; citation quality of the researcher with a real model was not measured this phase, only the mechanism and the labelled fixture output.

## Phase 4: memory and model routing (24 Dec 2026)

**Status:** implemented and gated at commit `d007362`; recorded here retrospectively. Evidence: [`acceptance/phase4.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase4.md).

- **Memory:** canonical PostgreSQL + pgvector store (`memories`, `memory_grants`) with scopes, sharing grants, edit and forget; secret-looking content is rejected; embeddings are local and deterministic. The Memory screen manages it.
- **Model router:** privacy-aware routing with VRAM and cost constraints; in `local_only` cloud models are blocked with no fallback. Catalog at `GET /v1/models`.
- **Ollama auto-start:** after a reboot the API degraded because Ollama was never started or waited for. `scripts/lib.ps1` now starts it if needed and waits, and the launcher splash shows "Starting Ollama..." before the API starts.
- **Backups:** `scripts/backup-db.ps1` dumps the database to `%LOCALAPPDATA%\VOID\backups`, pruning entries older than 14 days.
- **Gate at `d007362`:** pytest 142 passed / 1 skipped, UI harness 23 passed / 9 skipped, vitest 40. Live voice/chat NOT RUN for this phase.

## Conversation mode and the person (24 Dec 2026)

**Status:** implemented and gated; owner review pending.

- **Layout:** the right half of Home is the 3D view, switchable between the brain (unchanged) and a person; the left half is the chat list and chat.
- **Conversation mode (`useTalk.ts`, `TalkPanel.tsx`, `voice_service.py`, `void/voice/barge.py`):** one button starts it. V.O.I.D. listens, answers aloud when the owner pauses, and listens again. The microphone stays open, so talking over a reply stops it and becomes the next message. Everything is stored in the open chat. It ends on "goodbye", End, mute, Stop, or three minutes of silence; if the window disappears between turns the microphone closes after 10 s.
- **Telling the owner from the echo:** what the microphone hears is compared with what is being said. With simulated echo at three volumes: 0 false stops in 9 replies, 44 of 45 interruptions noticed, typically 0.6 to 2 s after the owner starts. Not measured with a real microphone and loudspeakers.
- **Microphone button in the chat:** one click; the message is sent at the pause and answered aloud.
- **Person (`person.ts`, `PersonCore.tsx`, `head.bin`):** built from the scanned anatomy of ICT-FaceKit (MIT) as an invented man, with generated hair, brows, lashes and clothes. Lips also close for m, b and p and touch the teeth for f and v, from an alignment of the spoken sounds with the audio. Eyes and head follow the pointer on every monitor.
- **Voice:** a blend of two British male Kokoro voices with a butler's manner. It is not a copy of the film character's voice, which belongs to an actor.
- **Fixed:** the time was added to every message, so the model kept announcing it. It is now given only when a message is about time.
- **Gate `scripts\test.ps1 -Ui`:** all green: pytest 137 passed / 1 skipped, UI harness 23 passed / 9 skipped, vitest 40. Live chat 3/3 and live voice 2/2, including an interrupted conversation with recorded speech; the live tests ran before the last test-only and style changes.

Not done: lip movement with the Windows fallback voice, a voice picker, and a neck that turns separately from the shoulders.

## Real-time voice and the face (24 Dec 2026)

**Status:** implemented and gated; owner review pending. The face is part of Phase 9, moved up at the owner's request.

- **Speech while writing:** replies are spoken sentence by sentence as the model writes them. Recognition moved to the GPU, the end-of-speech pause went from 1.1 s to 0.7 s, spoken turns skip reasoning, and the models load when the API starts.
- **Measured delay**, end of speech to first sound: 1.1 to 1.9 s over 8 short questions with no tools (0.7 s of it is the pause). Added up from separately timed stages with real models and synthesized questions, not measured at the loudspeaker; tool use adds its own time.
- **Face (`apps/desktop/src/core/{face.ts,FaceCore.tsx,mouth.ts}`):** an original procedural head, optional beside the brain, which stays the default. Mouth opening and width come from the audio being played; eyelids, brows and gaze follow V.O.I.D.'s real state; reduced motion holds it still.
- **Gate `scripts\test.ps1 -Ui`:** all green: pytest 133 passed / 1 skipped, UI harness 23 passed / 8 skipped, vitest 40. Live chat 3/3 and live voice 1/1; the live chat tests ran before the last speech-recognition threading fix.

Not done: interrupting by voice (needs echo cancellation), lip movement with the Windows fallback voice, face frame rate during model use, and loading a custom avatar file.

## Phase 3: voice, vision and safe PC control (24 Dec 2026)

**Status:** implemented; gate evidence ready 24 Dec 2026, owner approved 24 Dec 2026; committed and pushed. Evidence: [`acceptance/phase3.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase3.md).

### Done

- **Assistant runtime (`void/runtime/assistant.py`) & chat toolbox (`void/runtime/toolbox.py`):** direct Ollama tool loop (default runtime) with per-turn safety rules — create-only files (never overwrites), screenshot gated to the owner's own words, `read_page` allowlisted to owner URLs and current-turn search results, safe spreadsheet formula allowlist and currency/number typing, and empty total/leftover row rejection.
- **Live web & news search (`void/control/search.py`):** `web_search` and `news_search` with real sources linked inline in chat.
- **Documents & auto-open (`void/control/documents.py`):** Excel (`.xlsx`), Word (`.docx`), and Notepad (`.txt`) creation in `%LOCALAPPDATA%\VOID\workspace`, auto-opened directly via installed Office App Paths / Notepad, with inline file cards, file location, Open button, and inline screenshots (`/v1/files/open`, `/v1/files/image`).
- **Hands-free voice & natural speech (`void/voice/`, `services/api/voice_service.py`, `useTalk.ts`, `TalkBar.tsx`):** Kokoro local TTS (`bm_george`, fallback to Windows SAPI), faster-whisper `small.en` local ASR, automatic end-of-speech VAD (`POST /v1/voice/turn`), auto-send, spoken reply, listen again, visible phase indicator, mute, interrupt/barge-in, and Stop-all cancellation.
- **Desktop launcher & animated brain icon (`scripts/make_icons.py`, `scripts/launch.ps1`, `scripts/make-shortcut.ps1`, `electron/icon.ts`):** procedural gold/cyan brain `.ico`, animated taskbar/tray icon and splash screen, plus Desktop and Start Menu shortcuts.
- **Approvals & manual tools:** preview → hash-bound owner approval (SHA-256, single-use, 5-minute TTL) → execute for explicit path writes/overwrites; Tools screen upgraded with one-click chat starters and collapsible manual tools.
- **Gate `scripts\test.ps1 -Ui` all green:** ruff lint/format, mypy strict (61 files), pytest 130 passed / 1 skipped, desktop build, UI harness 22 passed, TypeScript, vitest 38 passed; live chat (`assistant.live.spec.ts`, 3/3) and live voice (`voice.live.spec.ts`, 1/1) verified with real Ollama, Office, Notepad, and Kokoro/Whisper.

### Carried forward / known limits

- UFO remains disabled (labelled in capabilities): the separate standard test account could not be created by the agent because the owner account is not an administrator. It was never needed: V.O.I.D. got its own steps for working in apps (H3, H16, H24), and the script for that account is gone since H35.
- Playwright-in-separate-profile browsing deferred: no browser binaries are installed. `web.read_public_page` covers public-page reading inside the SSRF guard.
- Editing or deleting existing user files is deliberately not a tool; the registry only writes inside the VOID workspace.
- A website could change its address between the check and the visit. Closed with H7.

### Next: Phase 4, memory and model routing (after owner approval of Phase 3)

## Phase 2: 3D identity and primary screens (24 Dec 2026)

**Status:** gate passed 24 Dec 2026; owner reviewed the brain tile and approved moving to Phase 3. Evidence: [`acceptance/phase2.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase2.md).

### Done

- API: `GET /v1/runs` (active runs), `POST /v1/runs/stop-all` (audited, emits `system.stopped`), `GET /v1/audit` (new `audit:read` grant); contracts regenerated.
- Core state model driven only by the event stream, with status priority, short STOPPED/ERROR holds, DISCONNECTED override and run reseeding after reconnect.
- Original React Three Fiber neural core: particles, node network, shell, one satellite per active run; state-specific animation; 30/60 fps cap, pause when hidden, reduced motion, low-power mode during runs, adaptive quality, frame statistics logged.
- Screens: Home, Agents (active runs), Activity (events and audit), Settings (appearance, models, diagnostics); Projects, Tools, Workflows, Memory, Approvals labelled with their phase.
- Global Stop (button, Ctrl+Shift+S, tray), tray icon, opt-in ambient orb window.
- Playwright Electron harness (`scripts\test.ps1 -Ui`): T02, screenshots at 1080p, 150% and native resolution, axe checks. Opt-in live T22 measurement.
- Gate: T02 pass; T22 preliminary pass; visual review screenshots recorded.
- After review: repeated and canned replies fixed (reasoning by default, per-turn prompt), independent scrolling per chat, full history for long chats, redesigned chat with titles, search, pin, rename, delete, modes and formatted replies. Measurements in the acceptance document.
- After review: the abstract core is replaced by an interactive brain in a top-right tile, with real parts as regions and event-driven pulses along the routes between them.

### Carried forward

- Approval, listening and speaking core states: done in Phase 3. Worker-team satellites: Phase 5.
- Harness-created test conversations in the owner's database can be deleted from the chat list.
- Deleting a chat leaves OpenClaw's local session file: Phase 4.

### Next: Phase 3, voice, vision and safe PC control

## Phase 1: runnable foundation (24 Dec 2026)

**Status:** gate passed 24 Dec 2026; owner approved moving to Phase 2. Evidence: [`acceptance/phase1.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase1.md).

### Done

- Monorepo: uv project (Python 3.12, frozen lock), npm workspaces (`packages/contracts`, `apps/desktop`), Postgres 17 + pgvector in Docker on loopback, Alembic migrations.
- Core: settings with local-only validators, Windows Credential Manager secrets, workspace path resolver, default-deny policy broker, audit.
- Runtime: `AgentRuntime` interface; OpenClaw HTTP adapter (streaming, bounded retries, cancel, per-conversation sessions); labelled fixture runtime; generated hardened OpenClaw config; gateway supervisor with a kill-on-close job; VOID-owned persona files.
- API: authenticated loopback FastAPI with health, capabilities, conversations, messages, runs, cancel, sequenced event replay and WebSocket, graceful shutdown ([`API.md`](API.md)).
- Desktop: Electron with sandboxed renderer, typed preload bridge, chat with streaming and Stop, health pills, capabilities panel, fixture banner.
- Scripts: `setup.ps1`, `doctor.ps1`, `dev.ps1`, `test.ps1` ([`OPERATIONS.md`](OPERATIONS.md)); CI workflow.
- Gate: T01, T05 (basic), T12 (local-only part) and T25 pass; live gateway tests 15/15.

### Carried forward

- T12 blocked-provider prompt and cost cap: Phase 4 (model routing).
- T05 artifact creation: Phase 3 (first file tool).
- Before Phase 3: create the standard local test account.

### Next: Phase 2, cinematic 3D identity and primary screens

Original Three.js / React Three Fiber neural core driven by the real event stream, orbiting agent satellites, Home / Projects / Agents / Tools / Workflows / Memory / Activity / Approvals / Settings screens (unbuilt functions labelled unavailable), visible stop control, tray/orb mode, reduced-motion and low-power modes. Gate: T02, preliminary T22, visual review at native resolution and DPI scaling.

## Phase 0: research, architecture and spike (23 Dec 2026)

**Status:** gate passed 23 Dec 2026. No production features were built.

**Owner decisions at the gate:** ADR-001 approved; Phase 0 committed; desktop-control testing will use a separate standard (non-admin) local Windows account, created before Phase 3; Phase 1 starts after the pending reboot.

### Done

- Renamed the project from NEXUS to **V.O.I.D.** (Virtual Orchestration Intelligence Daemon); spec saved as `VOID_BUILD_SPEC.md`.
- Installed prerequisites with owner approval (Git, uv, Ollama, Node 26.15.1, Docker Desktop, WSL).
- Cloned and pinned five upstreams (`upstreams.lock.json`); OpenClaw pinned to release `v2026.12.17`.
- Audited licenses, install paths, APIs and security models ([`UPSTREAM_AUDIT.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/UPSTREAM_AUDIT.md)).
- Ran the compatibility spike ([`acceptance/phase0-spike.md`](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/acceptance/phase0-spike.md)):
  - OpenClaw + Ollama chat, streaming, sessions, cancellation, auth and tool denial: **pass**.
  - Ollama tool calling on qwen3:8b and qwen3:14b with VRAM measurements: **pass**.
  - 3D render benchmark during inference, including 30 fps mode: **pass (preliminary, browser)**.
  - Model-driven subagent spawn: **fail** with local models → VOID will create worker runs itself.
  - UFO desktop test: **blocked** (no isolated account/VM).
  - Hermes / Agent Zero benchmark: **not run** (not needed).
- Wrote [ADR-001](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/blob/2bc58a834ebe84e44b9e5a923c603ac8c7475241/docs/adr/ADR-001-runtime.md) and the architecture, requirements, roadmap, security, API and operations docs.
- `scripts/phase0-smoke.ps1` reproduced the core spike in about one minute.

### Open items before Phase 1

1. Reboot Windows so WSL2 and Docker Desktop can start.
2. Before Phase 3: create the standard local test account (owner chooses its password).
