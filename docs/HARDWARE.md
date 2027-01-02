# Which PC V.O.I.D. needs

V.O.I.D. looks at the PC and picks models that fit it. On a small graphics card it takes a smaller model, and a smaller model makes more mistakes. The minimum below is where V.O.I.D. still does everyday work about as well as on the PC it was built on. It was measured with the tasks further down.

## Minimum and recommended

| | Minimum | Recommended |
|---|---|---|
| **Windows** | Windows 11, 64 bit | the same |
| **Graphics card** | NVIDIA with 8 GB | NVIDIA with 12 GB or more |
| **Memory** | 16 GB | 32 GB |
| **Free room** | 25 GB on a PC that has none of the programs: V.O.I.D. 3, Docker Desktop 8, Ollama 4, hearing and speaking 2.5, the language model 6.6 | 60 GB on an SSD, for larger models and one for pictures |

Below the minimum the setup program says so and asks before it goes on.

## What the models get right

Sixteen everyday requests, sent through the real program: a greeting, 17 percent of a number, when a meeting ends, a question it cannot know the answer to, an explanation and its translation, a spreadsheet, a Word document, slides, a web page with a stopwatch, a search on the web, something to remember, opening an app, adding two numbers from a long text, five word problems, a request it has no tool for, and making an e-mail shorter. Each answer was checked by a program, for example whether the file is there and holds the right numbers.

| Graphics card | Memory | Language model | Right | All sixteen took |
|---|---|---|---|---|
| 24 GB, answers only, see below | 64 GB | Gemma 4 26B | 16 of 16 | not measured |
| 16 GB, the PC it was built on | 32 GB | Gemma 4 12B, gpt-oss 20B for pages | 15 of 16 | about 2½ minutes, models on a slow USB drive |
| 8 GB | 16 GB | Gemma 4 E4B | 16 of 16 | 86 seconds |
| 6 GB | 16 GB | Gemma 4 E2B | 13 of 16 | 105 seconds |

- **With 24 GB** only the answers were tested. The model does not fit in the 16 GB of the test PC, so a part of it ran from normal memory, and the sixteen tasks took almost five minutes there. Expect less on a card that holds it whole.
- **With 16 GB** the miss was an explanation in three sentences instead of two.
- **With 8 GB** three earlier rounds of fifteen requests had one miss each: a right result written out in words, three sentences instead of two, and a question asked back instead of "I do not know". So expect a slip now and then.
- **With 6 GB** the misses were real ones: it did not add two numbers that stood in the text, got three of five word problems wrong, and a Word document of "about one page" had about 80 words. That is why 8 GB is the minimum.
- **A picture with 8 GB:** 1360 by 768 pixels with Z-Image Turbo, good, in two and a half minutes. Much of that was reading 11 GB from a slow USB drive; an SSD needs seconds for it.
- **Without a graphics card** a short answer took about a minute in an earlier test, on a fast processor.

## How it was measured, and what was not

- There was one PC: 16 GB of graphics memory (RTX 5070 Ti) and 32 GB of memory. For the smaller ones, V.O.I.D. was told that it runs on such a PC, and the rest of the graphics memory was blocked for the models.
- **The times are those of a fast card.** A real card with 8 GB has memory that is two to four times slower, so expect answers to take two to four times as long.
- The 16 GB of memory were not cut off, but counted: on such a PC the models, the database and V.O.I.D. itself take about 9 GB at most, without Windows and other programs. Close large programs while V.O.I.D. works.
- Cards by AMD and Intel were not tried. Ollama supports many cards by AMD, so they may work.
- Windows 10 was not tried.

## What V.O.I.D. suggests

The setup program and Settings → Models suggest the same. Only the first model is needed.

| Graphics card | Talking, documents, looking at the screen | Pages and code | Pictures and videos |
|---|---|---|---|
| 8 to 10 GB | Gemma 4 E4B (6.6 GB) | Qwen3 8B, or gpt-oss 20B with 32 GB of memory | Z-Image Turbo for pictures |
| 12 to 16 GB | Gemma 4 12B (8 GB) | gpt-oss 20B (13.8 GB) | also MiniMax H3 for videos |
| 20 GB and more | Gemma 4 26B (16 GB) | gpt-oss 20B (13.8 GB) | the same |

Both also look up what came out since this version and fits the PC, and list it separately: [Newer models](OPERATIONS.md#newer-models). Any other open model that Ollama runs can be added in Settings → Models.
