# Operations

## Machine prerequisites (installed 23 Dec 2026)

| Tool | Version | Notes |
|---|---|---|
| Node.js | 26.15.1 | Required by OpenClaw (>=26.1.0) and Hermes |
| uv | 0.14.0 | Manages pinned Python 3.12 for project environments |
| Git | 2.56.1 | |
| Ollama | 0.40.25 | Models in `E:\ollama-models` (`OLLAMA_MODELS`, user env) |
| Docker Desktop | 29.10.2 | Needs a reboot after WSL install before first start |
| WSL | 3.0.5 | No Linux distribution installed |

System Python 3.14 is untouched; project code uses uv-managed Python.

## Running V.O.I.D. (Phase 1)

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

# Checks: lint, types, unit + integration tests, desktop tests (-Live adds real OpenClaw/Ollama tests)
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\test.ps1 -Live
```

What `dev.ps1` does, in order:

1. Stops processes left by a previous session that died (only PIDs recorded in `%LOCALAPPDATA%\VOID\run\dev.json` that are still VOID's).
2. Starts the Postgres container if it is not healthy.
3. Builds the desktop shell (unless `-NoBuild`).
4. Generates a fresh 256-bit owner token for this launch.
5. Starts the API hidden, waits for `GET /healthz`. The API writes the OpenClaw config and persona files, starts the gateway in a kill-on-close job and waits for its readiness probe in the background; until then the window shows the runtime as starting or degraded.
6. Opens the desktop window with the token in its environment.
7. When the window closes (or Ctrl+C), asks the API to shut down gracefully (20 s), then force-stops it. The gateway exits with the API.

Ollama must already be running (tray app) with `qwen3:8b` pulled.

## Troubleshooting (Phase 1)

| Symptom | Cause | Fix |
|---|---|---|
| Window shows "VOID API is not reachable" | API not running or crashed | Start through `dev.ps1`, not by launching Electron directly; read `%LOCALAPPDATA%\VOID\logs\api.log` |
| Runtime shows degraded right after launch | Gateway still starting (10–20 s) | Wait; if it stays degraded read `openclaw-gateway.log` |
| Gateway exits with code 78 | Invalid OpenClaw config | Check `openclaw-gateway.log`; config is regenerated at each start from `void/runtime/openclaw_config.py` |
| `dev.ps1` says port 8765 or 18789 is in use | Another VOID or OpenClaw instance | Close it; `dev.ps1` only kills processes it recorded |
| Database unreachable | Docker Desktop not running | Start Docker Desktop, rerun `dev.ps1` |
| Blank or broken window | Renderer error | Read `%LOCALAPPDATA%\VOID\logs\desktop.log` |
| Model claims abilities it does not have | Persona files replaced by hand | Restart; VOID rewrites them at every start |

## Logs and runtime data (Phase 1)

| Data | Location | In Git |
|---|---|---|
| API log | `%LOCALAPPDATA%\VOID\logs\api.log` | No |
| Gateway log | `%LOCALAPPDATA%\VOID\logs\openclaw-gateway.log` | No |
| Desktop main-process log | `%LOCALAPPDATA%\VOID\logs\desktop.log` | No |
| OpenClaw config, state, persona workspace | `%LOCALAPPDATA%\VOID\openclaw\` | No |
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
| Models | `E:\ollama-models` | No |
| Upstream checkouts | `references\` | No |
