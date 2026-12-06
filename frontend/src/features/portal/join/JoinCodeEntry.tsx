import { useState } from "react";
import { Button, Panel } from "../../../ui/primitives";
import { JOIN } from "../copy";
import { Explain } from "../shared/Explain";
import { SetupLine } from "./SetupLine";

/** Three groups of four letters or numbers, like ACME-4F7K-92QX. */
export const JOIN_CODE = /^[A-Za-z0-9]{4}-[A-Za-z0-9]{4}-[A-Za-z0-9]{4}$/;
export const looksLikeJoinCode = (s: string) => JOIN_CODE.test(s.trim());
export const lineFor = (code: string) => `npx tokenheron join ${code.trim().toUpperCase()}`;

/** For a person who was given a code: type it, get the exact line to paste. Nothing is sent anywhere. */
export function JoinCodeEntry({ initial = "" }: { initial?: string }) {
  const [text, setText] = useState(initial);
  const [shown, setShown] = useState<string | null>(initial && looksLikeJoinCode(initial) ? initial : null);
  const [bad, setBad] = useState(false);
  const go = () => {
    if (looksLikeJoinCode(text)) {
      setBad(false);
      setShown(text.trim());
    } else {
      setShown(null);
      setBad(true);
    }
  };
  return (
    <Panel className="p-5" aria-label={JOIN.entryHeading} data-testid="join-code-entry">
      <div className="flex items-center gap-2">
        <h2 className="text-lg font-semibold">{JOIN.entryHeading}</h2>
        <Explain id="join.codeEntry" about={JOIN.entryHeading} />
      </div>
      <p className="mt-1 text-sm text-dim">{JOIN.entryText}</p>
      <label htmlFor="join-code-input" className="mt-3 block text-xs font-semibold text-dim">{JOIN.entryLabel}</label>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <input
          id="join-code-input" value={text} autoComplete="off" spellCheck={false} placeholder="ACME-4F7K-92QX" aria-describedby="join-code-eg"
          onChange={(e) => { setText(e.target.value); setBad(false); }}
          onKeyDown={(e) => { if (e.key === "Enter") go(); }}
          className="min-w-0 flex-1 rounded-[10px] border border-rule bg-surface px-3 py-2 font-mono text-sm uppercase text-ink"
        />
        <Button onClick={go}>{JOIN.entryShow}</Button>
      </div>
      <p id="join-code-eg" className="mt-1 text-xs text-muted">{JOIN.entryExample}</p>
      {bad && <p role="alert" className="mt-2 text-sm text-bad">{JOIN.entryBad}</p>}
      {shown && (
        <div className="mt-4">
          <p role="status" className="mb-2 text-sm text-ok">{JOIN.entryReady}</p>
          <SetupLine command={lineFor(shown)} />
        </div>
      )}
    </Panel>
  );
}
