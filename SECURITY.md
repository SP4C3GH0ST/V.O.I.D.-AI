# Security

What V.O.I.D. may do on your PC, what holds it back, and what is still a risk.

- [In short](#in-short)
- [Which version is looked after](#which-version-is-looked-after)
- [What you decide](#what-you-decide)
- [What leaves the PC](#what-leaves-the-pc)
- [How an update is checked](#how-an-update-is-checked)
- [Known risks](#known-risks)
- [Closed since the first public version](#closed-since-the-first-public-version)
- [How it is checked](#how-it-is-checked)
- [Report a problem](#report-a-problem)

Every safeguard, with the test that proves it: [`docs/SAFEGUARDS.md`](docs/SAFEGUARDS.md).

## In short

- **It runs on your PC.** Language models, speech recognition, the voice, pictures and videos all work locally. The program answers on `127.0.0.1` only, so no other device can reach it.
- **You allow, it acts.** An app is opened only after you granted it. A write action from the tool list waits for your yes and is bound to exactly what you saw.
- **Private things stay private.** Notifications are read only after a yes, and nothing goes online in a reply that has read one. Passwords and keys are not stored in its memory.
- **It does not pay, sign in to websites, or act on messages.**
- **Updates are signed.** V.O.I.D. takes a new version only when its signature is right, and only after you chose it.
- **It is not a sandbox for your own chat.** In your chat it can run commands with your Windows rights, because that is what you use it for. A web page or a picture on the screen can try to trick a model. Read [Known risks](#known-risks) before you leave it alone with something important.

## Which version is looked after

The newest [release](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/releases/latest). Faults are fixed in a new version, not in older ones.

## What you decide

### Which apps it may open

Nothing is allowed at first. **Permissions** lists the apps on your PC; *Grant* allows one, and the same button takes it back. The three rules at the top keep V.O.I.D. from opening apps without a grant, from jumping in front of your work, and from disturbing a full-screen game or a presentation.

![The Permissions page: three rules at the top, and a list of apps with a Grant button beside each](docs/images/permissions.png)

### Each write action

**Approvals** shows what V.O.I.D. wants to do, word for word. An approval is valid for five minutes and for one use. When anything in the action changes after your yes, the yes is void.

![The Approvals page with two waiting actions, each with its text, risk, expiry time, and buttons to approve or deny](docs/images/approvals.png)

### Each download

V.O.I.D. brings no models. Before it fetches one, or the program that paints, it says what it is, how large it is and where it comes from. What arrives is checked before it is used.

![V.O.I.D. asks in the chat: for the first picture it needs a small engine, 24 MB, from GitHub. Two buttons, Yes and No](docs/images/ask-before-download.png)

### Each update

A line at the top of the window says that there is a new version and what is new. It is installed when you press **Update now** or **When I close V.O.I.D.**, and at no other time. No model can press these buttons.

![Settings with the part about updates, and above it the line about a new version with the buttons Update now, When I close V.O.I.D. and Later](docs/images/update.png)

### What it remembers

**Memory** shows everything it keeps about you: what you asked it to keep and what it learned by itself, which is marked. You can change or forget each entry. *Learn from our conversations* in Settings turns the learning off.

![The Memory page with memories grouped by folder, each with Edit and Forget](docs/images/memory.png)

### Stop

The red **Stop** button, or **Ctrl+Shift+S**, ends every running answer, task and sandboxed tool at once.

## What leaves the PC

| What | When |
|---|---|
| A search text | When you ask for something that needs the web, or V.O.I.D. looks up a fact for an answer |
| The address of a page | When it reads a page for you, or opens one in your browser |
| A download of a model | Only after you pressed *Get it*, typed its name, or said yes in the chat. Models come from Ollama's library, Hugging Face or GitHub |
| A look into the public library of Ollama | When the setup program reaches its page of models, and when you open **Settings → Models**, at most once a day. It asks for the list of newest models and sends nothing about you or the PC |
| The question for the newest version | Once a day, and when you press *Look for updates*. It goes to the page of this project on GitHub and names nothing but "VOID" as the program that asks. The daily question can be switched off under **Settings → Updates** |
| The download of a new version | Only after you chose *Update now* or *When I close V.O.I.D.* |
| What you tell it to send | A command that you asked for can use the internet like any program of yours |

What you say, your chats, files, pictures, memories and voice profile are not uploaded. V.O.I.D. sends no usage data, and its requests carry neither your name nor an account.

Everything personal is kept in two places: the folder `%LOCALAPPDATA%\VOID`, and the database in Docker (volume `void_void-pgdata`). Neither is part of this repository.

**Every install starts empty:** no chats, no memories, no name, no settings of anybody. V.O.I.D. learns only from the person who uses it, on that person's PC. A test makes a new database the way the setup does and counts what is in it: nothing.

## How an update is checked

An updater replaces the program, so it must never act for anybody but you.

1. V.O.I.D. asks one fixed address on GitHub. A download that leads anywhere else is stopped.
2. Each release carries a **signature** (Ed25519) over its version, the SHA-256 of the setup program, and the commit it was built from. V.O.I.D. knows the public key and takes only what fits it. The secret key is on the PC of the owner of this project, and not on GitHub. Whoever gets into the account on GitHub can therefore not send an update to anybody.
3. The SHA-256 is compared when the file arrives, and once more right before it is started.
4. Your chats are saved first. The old version is kept until the new one is ready, and put back after a fault.

**The first download is yours to check,** because there is no V.O.I.D. on the PC yet that could do it. Get the file from the [releases of this repository](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/releases/latest) only, and compare it with the SHA-256 beside it:

```powershell
Get-FileHash .\VOID-Setup-0.8.35.exe
```

Windows says "unknown publisher", because the file has no certificate of the kind Windows knows. Those cost money every year.

## Known risks

Nothing here is hidden, and not everything can be solved by a program that is meant to work on your PC.

| Risk | How serious | What holds it back, and what is left |
|---|---|---|
| Commands from your own chat run with your Windows rights | High | That is how V.O.I.D. works for you. They are refused when they would touch its own database, program or keys, read saved passwords, weaken the protection of Windows, or hide what they do; and they start something by itself only when you asked for that. These rules look for known ways. They are a net, not a wall. Specialist agents and tasks cannot run commands at all |
| Text from others can try to mislead the model: a web page, a picture, something on the screen | Medium | Such text counts as material, not as an order. After reading it, code is started only when your own words ask for that, and nothing is sent out unless you asked for it. After a notification, all online tools are off for that reply. A clever text can still colour an answer, so check what matters |
| Models make mistakes | Medium | The program decides what is allowed, not the model. What a reply says was done is compared with what its tools did. Check numbers, names and sources before you rely on them |
| The setup program has no certificate for Windows | Medium | Take it from this repository only, and compare the SHA-256. Every later update is checked by its signature |
| The program that paints, Ollama, Docker Desktop and the models are made by others | Medium | The painting program and the models V.O.I.D. fetches for it have a fixed version and checksum. Ollama checks what it fetches. They run with your rights |
| Ollama answers every program on your PC | Low | Unless you changed it, it listens on your PC only, but it asks for no password. It knows your models, not your chats |
| A picture of the whole screen shows whatever is open | Medium | It is taken only when you ask for it or a task in an app needs it. It stays on the PC, and a model looks at it there |
| Programs of your own for one app, in your personal folder | Medium | They are checked for the obvious, but not locked in. Keep only those you have read |
| Chats and files lie on your drive as they are | Low | Whoever can use your Windows account can read them. BitLocker protects them when the PC is stolen |
| A notification you asked about in the chat becomes part of that chat | Low | Delete the chat to remove it |
| Somebody with a voice like yours can talk to V.O.I.D. | Low | The voice profile decides whom it listens to. It is not a login |
| OpenClaw, an engine for models from the first versions | Low | Switched off for everybody, and only on with `VOID_RUNTIME=openclaw`. Then it keeps its own record of the chats, and its key counts as yours. Packages in it with known faults are replaced |
| Access from a phone | None yet | It is not built. Nothing listens on the network |

The licences of some models have conditions of their own, for example for business use. Settings shows each one before you fetch it.

## Closed since the first public version

| Was a risk | Now |
|---|---|
| Nothing vouched for an update except the account on GitHub | Releases are signed, see [above](#how-an-update-is-checked) |
| Commands from the chat could read saved passwords, switch off Windows' protection or start hidden code when a model was tricked | Refused, whatever the model was told |
| A website could have changed its address between the check and the visit | The connection goes to the address that was checked |
| A personal script could reach files by a detour, or never end | It runs alone, without secrets and with a time limit |
| A website whose name only ends like a known one passed for it | Names are compared as a whole |
| Experiments and helper scripts from the beginning lay beside the program | Removed. They were not used |
| The checks on GitHub used building blocks that their makers could change at any time | Each is fixed to one exact version |

## How it is checked

Results of 2 January 2027, for version 0.8.35:

| Check | Result |
|---|---|
| Automatic tests | 1,343 unit tests, 93 with the real database, 87 of the interface and 59 in the real window passed. Eleven more, which need the real models or a microphone, were not run again for this version |
| Known faults in packages (`npm audit`, `pip-audit`, Dependabot) | None |
| Code scanning by GitHub (CodeQL) | No open hint. Of the first 19, eight were fixed and eleven read one by one and found harmless |
| Keys in the repository | None found. GitHub refuses a push that contains one |
| Personal data in the repository | None found. Every line ever pushed was compared with the chats, memories and settings on the PC it is made on |
| The setup program | Each of its files is the same as in this repository, compared after a trial installation |

GitHub runs the checks again after every change.

## Report a problem

**A weak spot:** report it in private, with [Report a vulnerability](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/security/advisories/new). Only the owner of the repository sees it.

**Anything else:** open an [issue](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/issues). Say what you did, what happened and what you expected.

Leave out personal data: the logs in `%LOCALAPPDATA%\VOID\logs` can contain names of apps and files.
