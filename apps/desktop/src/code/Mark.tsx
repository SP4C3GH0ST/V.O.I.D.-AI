import { languageOf } from "./languages";

/** The small coloured sign in front of a file name. */
export function Mark({ path }: { path: string }) {
  const { mark, tint } = languageOf(path);
  return (
    <span className="file-mark" style={{ color: tint }} aria-hidden>
      {mark}
    </span>
  );
}
