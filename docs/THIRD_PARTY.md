# Parts made by others

What is in this repository and was not made for V.O.I.D. Packages that are fetched when it is installed (see `uv.lock` and the `package-lock.json` files) come with their own licence and are not listed one by one.

## In the repository

| Part | Where | By | Licence |
|---|---|---|---|
| Oxanium, a font | `apps/desktop/src/fonts/oxanium-*.woff2` | The Oxanium Project Authors | SIL Open Font License 1.1, [`OFL-Oxanium.txt`](../apps/desktop/src/fonts/OFL-Oxanium.txt) |
| Share Tech Mono, a font | `apps/desktop/src/fonts/share-tech-mono-400.woff2` | Carrois Type Design, Ralph du Carrois | SIL Open Font License 1.1, [`OFL-ShareTechMono.txt`](../apps/desktop/src/fonts/OFL-ShareTechMono.txt) |
| The shape of the face | `apps/desktop/src/core/head.bin` | ICT-FaceKit, USC Institute for Creative Technologies | MIT, [`head.LICENSE.txt`](../apps/desktop/src/core/head.LICENSE.txt) |
| The model that takes echo out of the microphone sound | `void/voice/models/echo.onnx` | DTLN-aec, Nils L. Westhausen and Bernd T. Meyer | MIT, [`LICENSE.txt`](../void/voice/models/LICENSE.txt) |
| The picture in the taskbar and tray icon | `void.ico`, `tray.png`, `icon-taskbar.png` in `apps/desktop/assets` | A stock picture from Pngtree, changed | Pngtree's terms, not those of this repository. The picture itself is not included. Whoever passes V.O.I.D. on should use an icon of their own |

The yellow brain in the window (`apps/desktop/assets/icon.png`) was made with an image generator from a description. The 3D brain is drawn by the program from formulas, and the animated icon and the start screen come from it.

## Fetched on the owner's PC, and not part of the repository

| Part | Licence |
|---|---|
| Ollama, and every language model | Each its own, shown in Settings → Models |
| faster-whisper (speech recognition) and its models | MIT |
| Kokoro (the voice) | Apache-2.0 |
| CAM++ from 3D-Speaker (who is speaking) | Apache-2.0 |
| stable-diffusion.cpp (the program that paints) | MIT |
| Z-Image Turbo, FLUX.2 klein (pictures) | Apache-2.0 |
| Krea 2 Turbo (pictures) | Krea 2 Community License: business use only below 1 million US dollars of yearly revenue |
| MiniMax H3 (videos) | MiniMax community licence: not for use in the EU, the UK, South Korea and the USA |
| ISNet, packed by IMG.LY (cuts people out of photos for thumbnails) | MIT |
| OpenClaw (optional) | MIT |

Programs that were studied before the work began, with their exact versions: [`UPSTREAM_AUDIT.md`](UPSTREAM_AUDIT.md).
