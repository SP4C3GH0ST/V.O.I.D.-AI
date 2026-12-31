import type { UsableModel } from "@void/contracts";
import { Clapperboard, Image, X } from "lucide-react";
import type { MakeOptions } from "../../electron/bridge";
import { makerOf } from "../models";
import { changeMaking, lengthsFor, SHAPE_NAMES, shapesFor, stopMaking } from "./making";

export const MAKE_ICONS = { picture: Image, video: Clapperboard } as const;

/** What a picture or a video is to be like: format, length and care. Shown over the message box while one of them is on. */
export function MakeBar({ make, models }: { make: MakeOptions; models: readonly UsableModel[] }) {
  const Icon = MAKE_ICONS[make.kind];
  const model = makerOf(make.kind, make.model, models);
  const word = make.kind === "video" ? "Video" : "Picture";
  return (
    <div className="make-bar" role="group" aria-label={`${word} options`}>
      <div className="make-head">
        <Icon size={14} aria-hidden />
        <strong>{word}</strong>
        {model && (
          <span className="make-model" title={model.about}>
            {model.name}
            {!model.ready && " \u00b7 has to be fetched first, I ask before that"}
            {model.ready && model.heavy && " \u00b7 slow on this graphics card"}
          </span>
        )}
        <button type="button" className="icon-btn" aria-label={`Back to chat, without ${make.kind}s`} title="Back to chat" onClick={stopMaking}>
          <X size={14} aria-hidden />
        </button>
      </div>
      <div className="make-rows">
        <fieldset>
          <legend className="sr-only">Format</legend>
          {shapesFor(make.kind).map((id) => {
            const { name, hint, ratio } = SHAPE_NAMES[id];
            return (
              <label key={id || "auto"} className={id === make.shape ? "make-chip on" : "make-chip"} title={hint}>
                <input type="radio" name="make-shape" className="sr-only" checked={id === make.shape} onChange={() => changeMaking({ shape: id })} />
                {ratio !== null && <i aria-hidden style={{ width: Math.round(11 * Math.sqrt(ratio)), height: Math.round(11 / Math.sqrt(ratio)) }} />}
                {name}
              </label>
            );
          })}
        </fieldset>
        {make.kind === "video" && (
          <fieldset>
            <legend className="sr-only">Length</legend>
            {lengthsFor(model).map((s) => (
              <label key={s} className={s === make.seconds ? "make-chip on" : "make-chip"} title={s === 0 ? "As you describe it, else five seconds" : `${s} seconds`}>
                <input type="radio" name="make-length" className="sr-only" checked={s === make.seconds} onChange={() => changeMaking({ seconds: s })} />
                {s === 0 ? "Any length" : `${s} s`}
              </label>
            ))}
          </fieldset>
        )}
        <fieldset>
          <legend className="sr-only">Quality</legend>
          {[false, true].map((quick) => (
            <label key={String(quick)} className={quick === make.quick ? "make-chip on" : "make-chip"} title={quick ? "Smaller, and done sooner" : "As large and as clear as this PC can"}>
              <input type="radio" name="make-quality" className="sr-only" checked={quick === make.quick} onChange={() => changeMaking({ quick })} />
              {quick ? "Draft" : "Best quality"}
            </label>
          ))}
        </fieldset>
      </div>
    </div>
  );
}
