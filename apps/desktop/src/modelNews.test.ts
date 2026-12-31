import type { ReadyOut } from "@void/contracts";
import { expect, test } from "vitest";
import { about, modelNews } from "./modelNews";
import { isPlace } from "./screens/models/AddModel";

const READY: ReadyOut = { ready: true, chat: true, speech: true, warming: [], detail: "Ready", stand_in: "", coming: null };
const coming = (more: Partial<NonNullable<ReadyOut["coming"]>>) => ({ name: "Gemma 4 12B", work: "chat", seconds: 118, percent: 10, ready: false, picked: false, ...more });

test("the owner is told who answers now and when the better model takes over", () => {
  expect(modelNews(READY)).toBeNull();
  expect(modelNews({ ...READY, stand_in: "Gemma 4 E2B", coming: coming({}) })).toBe(
    "Gemma 4 E2B gives quick answers for now. Gemma 4 12B answers better and takes over in about 2 minutes.",
  );
  expect(modelNews({ ...READY, coming: coming({ ready: true }) })).toBe("Gemma 4 12B is here. Better answers from now on.");
  expect(modelNews({ ...READY, coming: coming({ work: "code", seconds: 31 }) })).toContain("better at pages and code. It is on its way and ready in about 30 seconds.");
  expect(modelNews({ ...READY, coming: coming({ work: "code", ready: true }) })).toContain("Ask again");
  // One that somebody waits for is no news once it is there.
  expect(modelNews({ ...READY, warming: ["gemma4:12b"], coming: coming({ work: "", seconds: 4 }) })).toContain("ready in a few seconds");
  expect(modelNews({ ...READY, coming: coming({ work: "", ready: true }) })).toBeNull();
  expect(modelNews({ ...READY, warming: ["gemma4:12b"] })).toContain("Loading gemma4:12b");
});

test("a model that was picked in the chat is not called better, only expected", () => {
  const kimi = { name: "Kimi Linear 48B", seconds: 240, picked: true };
  expect(modelNews({ ...READY, stand_in: "Gemma 4 12B", coming: coming(kimi) })).toBe("Gemma 4 12B answers until Kimi Linear 48B is here, in about 4 minutes.");
  expect(modelNews({ ...READY, coming: coming({ ...kimi, ready: true }) })).toBe("Kimi Linear 48B is here and answers from now on.");
});

test("times are told roughly", () => {
  expect([3, 12, 50, 58, 95, 400].map(about)).toEqual(["a few seconds", "about 10 seconds", "about 50 seconds", "about 1 minute", "about 2 minutes", "about 7 minutes"]);
});

test("a path is told from the name of a model on the internet", () => {
  for (const place of ["E:\\models\\a.gguf", '"D:/x/y.gguf"', "%USERPROFILE%\\Downloads", "\\\\nas\\models"]) expect(isPlace(place)).toBe(true);
  for (const name of ["qwen3:14b", "hf.co/maker/model-GGUF:Q4_K_M", "gemma4", ""]) expect(isPlace(name)).toBe(false);
});
