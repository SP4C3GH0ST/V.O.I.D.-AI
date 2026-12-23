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
