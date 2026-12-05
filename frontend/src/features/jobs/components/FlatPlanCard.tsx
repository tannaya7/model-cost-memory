/** "Connect a flat-plan tool": for people who pay a monthly plan (subscription or both) and use a coding tool in the terminal.
 *  ONE line to paste, with the address and the key already in it. Says where to type it, what to expect, how to take it away again,
 *  and plainly what this can and cannot show. */
import type { components } from "../../../shared/api/generated";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";
import { useState } from "react";
import { timeAgo } from "../../../ui/format";
import { Button, Segmented } from "../../../ui/primitives";

// The shape of GET /v1/otlp/status (generated: components["schemas"]["OtlpStatus"]).
export type OtlpStatus = components["schemas"]["OtlpStatus"];

export const FLAT_PLAN_COMMAND = "python -m tokenheron connect claude-code";
export const FLAT_PLAN_COMMAND_NODE = "npx tokenheron connect claude-code";

export const GEMINI_COMMAND = "python -m tokenheron connect gemini-cli";
export const GEMINI_COMMAND_NODE = "npx tokenheron connect gemini-cli";
const GEMINI_NOTE = "This switches Gemini CLI's prompt logging off and does not keep your email. Gemini CLI's telemetry has not been tried on a real install yet.";
type Tool = "claude-code" | "gemini-cli";
const TOOLS: Record<Tool, { name: string; cmd: string; node: string; arg: string }> = {
  "claude-code": { name: "Claude Code", cmd: FLAT_PLAN_COMMAND, node: FLAT_PLAN_COMMAND_NODE, arg: "claude-code" },
  "gemini-cli": { name: "Gemini CLI", cmd: GEMINI_COMMAND, node: GEMINI_COMMAND_NODE, arg: "gemini-cli" },
};

export function useOtlpStatus(enabled: boolean) {
  return useQuery({
    queryKey: ["otlp", "status"],
    queryFn: () => apiFetch<OtlpStatus>("/v1/otlp/status"),
    enabled,
    refetchInterval: 5_000,
  });
}

const GIVES = ["Tokens, the model, cache use and timing of every request", "A list-price estimate of what the same use would cost on pay-per-use", "Which of your agents and tools used the most, and a warning before you use up your plan's weekly allowance"];
const NOT = ["Real dollars: enter your plan fee in Settings and the cost is shared across your tasks from it", "Trials of other models", "Whether an answer was correct"];

/** The key hidden behind dots until the person chooses to show it. */
function mask(key: string): string {
  return key.replace(/^(th_live_).+$/, "$1••••••••••••");
}

/** The line to paste. With a key it is the real one; without, a clear placeholder that says where to find it. */
export function connectLine(base: string, o: { url?: string; key?: string }): string {
  return `${base} --api-url ${o.url || "YOUR_DASHBOARD_ADDRESS"} --api-key ${o.key || "YOUR_PROJECT_KEY"}`;
}

export function FlatPlanCard({ level = 3, apiUrl, apiKey }: { level?: 2 | 3; apiUrl?: string; apiKey?: string }) {
  const H = level === 2 ? "h2" : "h3";
  const [tool, setTool] = useState<Tool>("claude-code");
  const [show, setShow] = useState(false);
  const [copied, setCopied] = useState(false);
  const t = TOOLS[tool];
  const status = useOtlpStatus(true);
  const last = status.data?.last_event_at ?? null;
  const url = apiUrl ?? (typeof window !== "undefined" ? window.location.origin : "");
  const real = connectLine(t.node, { url, key: apiKey });
  const shown = apiKey && !show ? connectLine(t.node, { url, key: mask(apiKey) }) : real;
  const python = connectLine(t.cmd, { url, key: apiKey && !show ? mask(apiKey) : apiKey });
  return (
    <section aria-labelledby="flat-h" data-testid="flat-plan-card" className="rounded-[10px] border border-rule p-4">
      <H id="flat-h" className="text-sm font-semibold text-ink">Connect Claude Code or Gemini CLI</H>
      <p className="mt-1 text-sm text-dim">
        For people who pay a monthly plan (for example Claude Pro or Max) and use a coding tool in the terminal. It does not work for the Claude or ChatGPT
        chat websites and apps: they give us nothing to read.
      </p>
      <div className="mt-2">
        <Segmented label="Tool" value={tool} onChange={setTool} options={[{ value: "claude-code", label: "Claude Code" }, { value: "gemini-cli", label: "Gemini CLI" }]} />
      </div>
      <ol className="mt-3 flex list-decimal flex-col gap-3 pl-5 text-sm text-dim">
        <li>
          <span className="font-semibold text-ink">Open a terminal on the computer where you use {t.name}.</span> On a Mac open Terminal. On Windows open PowerShell.
          Any folder is fine. You need Node.js installed (it gives you the command <code className="font-mono text-xs">npx</code>).
        </li>
        <li>
          <span className="font-semibold text-ink">Paste this one line and press Enter.</span>
          <pre tabIndex={0} aria-label="Connect command" className="mt-2 overflow-auto whitespace-pre-wrap break-all rounded-[10px] border border-rule bg-bg p-3 font-mono text-xs text-ink">{shown}</pre>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {apiKey && <Button size="sm" aria-pressed={show} onClick={() => setShow(!show)}>{show ? "Hide key" : "Show key"}</Button>}
            <Button size="sm" onClick={async () => { try { await navigator.clipboard.writeText(real); setCopied(true); window.setTimeout(() => setCopied(false), 2000); } catch { /* the person can select the line by hand */ } }}>
              {copied ? "Copied" : "Copy the line"}
            </Button>
          </div>
          <p className="mt-2 text-xs text-muted">
            {apiKey
              ? "The key is shown only while this page is open. If you leave, make a new key in Settings, API keys (the old one stops working)."
              : "Replace YOUR_PROJECT_KEY with your project key, from Settings, API keys. If you lost it, make a new one there."}{" "}
            It shows you what it will change, asks you to confirm, and saves a backup first. Add <code className="font-mono">--dry-run</code> to only look.
          </p>
        </li>
        <li><span className="font-semibold text-ink">Restart {t.name} and send it one message.</span> Come back here: the line below says Connected when the first request arrives.</li>
      </ol>
      {tool === "gemini-cli" && <p className="mt-2 text-sm text-dim" data-testid="gemini-note">{GEMINI_NOTE}</p>}
      <p role="status" data-testid="flat-plan-status" className="mt-3 text-sm font-semibold text-ink">
        {status.isError ? "Could not check the connection just now." : last ? `Connected, last event ${timeAgo(last)}` : "Waiting for the first event…"}
      </p>
      <details className="mt-3 text-sm text-dim">
        <summary className="cursor-pointer font-semibold text-ink">Use Python instead of Node</summary>
        <p className="mt-1">First run <code className="font-mono text-xs">pip install tokenheron</code>, then paste:</p>
        <pre tabIndex={0} aria-label="Connect command with Python" className="mt-1 overflow-auto whitespace-pre-wrap break-all rounded-[10px] border border-rule bg-bg p-3 font-mono text-xs text-ink">{python}</pre>
      </details>
      <div className="mt-3 rounded-[10px] border border-rule bg-surface-2/50 p-3 text-sm text-dim" data-testid="disconnect">
        <p className="font-semibold text-ink">To disconnect</p>
        <p className="mt-1">Run the same command with <code className="font-mono text-xs">--undo</code> on the same computer, then restart {t.name}:</p>
        <pre tabIndex={0} aria-label="Disconnect command" className="mt-1 overflow-auto rounded-[10px] border border-rule bg-bg p-3 font-mono text-xs text-ink">{`${t.node} --undo`}</pre>
        <p className="mt-1 text-xs text-muted">It puts your {t.name} settings back exactly as they were, and nothing more is sent to us. Your past records stay here until you delete them.</p>
      </div>
      <p className="mt-3 text-xs text-muted">It sends token counts, model, timing and success flags. No prompt or answer text unless you opt in.</p>
      <div className="mt-3 grid gap-3 text-xs text-muted sm:grid-cols-2">
        <div>
          <span className="font-semibold text-dim">What you get</span>
          <ul className="mt-1 list-disc pl-5">{GIVES.map((g) => <li key={g}>{g}</li>)}</ul>
        </div>
        <div>
          <span className="font-semibold text-dim">What you do not get</span>
          <ul className="mt-1 list-disc pl-5">{NOT.map((g) => <li key={g}>{g}</li>)}</ul>
        </div>
      </div>
    </section>
  );
}
