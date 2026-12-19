// Stage 7d. Step 1 ("I am a...") and the head of step 2 (the choice and a "Change" link).
// The choice is only a screen choice in React memory. Nothing here talks to the server or to storage (see start.ts).
import { useEffect, useRef } from "react";
import { CHOICES, type Choice } from "./start";
import { t } from "./text";

/** Step 1: three big buttons in a labelled group. Nothing is preselected. Tapping one opens step 2. */
export function ChooseRole({ onChoose, focusHeading }: { onChoose: (choice: Choice) => void; focusHeading: boolean }) {
  const heading = useRef<HTMLHeadingElement>(null);
  // Only after "Change": put the keyboard or screen reader back at the start of this step. A new visitor is not moved.
  useEffect(() => { if (focusHeading) heading.current?.focus(); }, [focusHeading]);
  return (
    <section className="choose" role="group" aria-labelledby="choose-title">
      <h2 id="choose-title" tabIndex={-1} ref={heading}>{t("start.title")}</h2>
      <div className="choices">
        {CHOICES.map(({ choice, title, hint }) => (
          <button key={choice} type="button" className="choice" onClick={() => onChoose(choice)}>
            <strong>{t(title)}</strong>
            <span>{t(hint)}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

/** Step 2 head: what was chosen, and a visible "Change" link back to step 1. Focus starts on the heading. */
export function ChosenHead({ title, onChange }: { title: string; onChange: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  return (
    <div className="chosen-head">
      <h2 id="chosen-title" tabIndex={-1} ref={heading}>{title}</h2>
      <button type="button" className="link change" aria-describedby="chosen-title" onClick={onChange}>{t("start.change")}</button>
    </div>
  );
}
