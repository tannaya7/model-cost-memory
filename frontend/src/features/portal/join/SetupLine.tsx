import { useRef, useState } from "react";
import { Button, Panel, Segmented } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import { JOIN } from "../copy";
import { Explain } from "../shared/Explain";
import { copyText } from "./clipboard";

export type Os = "mac" | "windows" | "linux";

/** The same line for people who work in Python. */
export const pythonLine = (command: string) => command.replace(/^npx tokenheron/, "python -m tokenheron");

/** Pick the computer the person is on, from the browser. Only a starting guess; the toggle changes it. */
export function guessOs(): Os {
  try {
    const p = `${navigator.platform} ${navigator.userAgent}`.toLowerCase();
    if (p.includes("win")) return "windows";
    if (p.includes("mac")) return "mac";
  } catch {
    /* no navigator: use the default */
  }
  return "mac";
}

function selectAll(el: HTMLElement | null) {
  try {
    if (!el) return;
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
  } catch {
    /* selecting is a courtesy; nothing to do if it fails */
  }
}

/** A line of text in a box with a copy button that tells the truth: if the browser refuses, the text is selected
 *  and the person is told to copy it themselves. */
export function CopyBox({ text, label, buttonLabel, hint, okText, testId }: { text: string; label: string; buttonLabel: string; hint: "join.copyLine" | "join.python" | "join.undo" | "join.code"; okText: string; testId?: string }) {
  const toast = useToast();
  const box = useRef<HTMLElement>(null);
  const [state, setState] = useState<"idle" | "ok" | "failed">("idle");
  const copy = async () => {
    const ok = await copyText(text);
    if (ok) {
      setState("ok");
      toast({ message: okText });
    } else {
      setState("failed");
      selectAll(box.current);
    }
  };
  return (
    <div className="min-w-0">
      <pre ref={box as React.RefObject<HTMLPreElement>} tabIndex={0} aria-label={label} data-testid={testId} className="overflow-x-auto whitespace-pre rounded-[10px] border border-rule bg-[#07102b] px-4 py-3 font-mono text-[13px] text-white">{text}</pre>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button variant="primary" onClick={() => void copy()} className="w-full sm:w-auto">{buttonLabel}</Button>
        <Explain id={hint} about={buttonLabel} />
        {state === "ok" && <span role="status" className="text-[13px] text-ok">{okText}</span>}
        {state === "failed" && <span role="alert" className="min-w-0 text-[13px] text-bad">{JOIN.copyFailed}</span>}
      </div>
    </div>
  );
}

/** Show each person the one line to paste: the line, an OS toggle, a plain description of what it does,
 *  how to undo it, and the Python equivalent. `command` is the company's line (it holds no secret). */
export function SetupLine({ command, initialOs }: { command: string; initialOs?: Os }) {
  const [os, setOs] = useState<Os>(initialOs ?? guessOs());
  const toast = useToast();
  const [message, setMessage] = useState<"idle" | "ok" | "failed">("idle");
  const messageText = JOIN.message(command);
  const copyMessage = async () => {
    const ok = await copyText(messageText);
    setMessage(ok ? "ok" : "failed");
    if (ok) toast({ message: JOIN.messageCopied });
  };
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="setup-line-card">
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-0 max-w-full overflow-x-auto">
          <Segmented<Os> label={JOIN.os} value={os} onChange={setOs} options={[{ value: "mac", label: JOIN.mac }, { value: "windows", label: JOIN.windows }, { value: "linux", label: JOIN.linux }]} />
        </div>
        <Explain id="join.os" about={JOIN.os} />
      </div>
      <p className="text-sm text-dim" data-testid="open-terminal">{JOIN.openTerminal[os]}</p>
      <div>
        <div className="mb-1 flex items-center gap-2 text-xs font-semibold text-dim">
          <span>{JOIN.lineLabel}</span>
          <Explain id="join.line" about={JOIN.lineLabel} />
        </div>
        <CopyBox text={command} label={JOIN.lineLabel} buttonLabel={JOIN.copy} hint="join.copyLine" okText={JOIN.copied} testId="setup-line" />
        {command.includes("<code>") && <p className="mt-2 text-[13px] text-dim">{JOIN.placeholderNote}</p>}
      </div>
      <Panel className="p-4">
        <h3 className="text-sm font-semibold text-ink">{JOIN.doesTitle}</h3>
        <ol className="mt-2 list-decimal pl-5 text-sm text-dim">
          {JOIN.does.map((s) => <li key={s} className="mt-1">{s}</li>)}
        </ol>
        <p className="mt-2 text-sm text-dim">{JOIN.doesNot}</p>
      </Panel>
      <Panel className="p-4" aria-label={JOIN.checkTitle}>
        <h3 className="text-sm font-semibold text-ink">{JOIN.checkTitle}</h3>
        <pre className="mt-2 overflow-x-auto rounded-[10px] border border-rule bg-surface-2 px-3 py-2 font-mono text-[13px] text-ink" data-testid="check-line">{JOIN.checkLine}</pre>
      </Panel>
      <Panel className="p-4" aria-label={JOIN.undoTitle}>
        <div className="flex items-center gap-2"><h3 className="text-sm font-semibold text-ink">{JOIN.undoTitle}</h3><Explain id="join.undo" about={JOIN.undoTitle} /></div>
        <p className="mt-1 text-sm text-dim">{JOIN.undoText}</p>
        <pre className="mt-2 overflow-x-auto rounded-[10px] border border-rule bg-surface-2 px-3 py-2 font-mono text-[13px] text-ink" data-testid="undo-line">{JOIN.undoLine}</pre>
      </Panel>
      <Panel className="p-4" aria-label={JOIN.pythonTitle}>
        <div className="flex items-center gap-2"><h3 className="text-sm font-semibold text-ink">{JOIN.pythonTitle}</h3><Explain id="join.python" about={JOIN.pythonTitle} /></div>
        <p className="mt-1 text-sm text-dim">{JOIN.pythonText}</p>
        <pre className="mt-2 overflow-x-auto rounded-[10px] border border-rule bg-surface-2 px-3 py-2 font-mono text-[13px] text-ink" data-testid="python-line">{pythonLine(command)}</pre>
      </Panel>
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => void copyMessage()} className="w-full sm:w-auto">{JOIN.messageButton}</Button>
        <Explain id="join.message" about={JOIN.messageButton} />
        {message === "ok" && <span role="status" className="text-[13px] text-ok">{JOIN.messageCopied}</span>}
        {message === "failed" && <span role="alert" className="min-w-0 text-[13px] text-bad">{JOIN.copyFailed}</span>}
      </div>
      {message === "failed" && <textarea readOnly aria-label={JOIN.messageButton} value={messageText} rows={3} onFocus={(e) => e.currentTarget.select()} className="w-full rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm text-ink" />}
    </div>
  );
}
