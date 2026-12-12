import { useState } from "react";
import { ApiError } from "../../../shared/api/apiFetch";
import { Pill, Skeleton } from "../../../ui/primitives";
import { SETTINGS } from "../copy";
import { useDemoGuard } from "../demo/demoGuard";
import { Explain } from "../shared/Explain";
import { useChat, useChatActions } from "./api";

const words = (e: unknown, fallback: string) => (e instanceof ApiError && e.message ? e.message : fallback);

/** Send heads-ups to Slack or Teams: paste an incoming-webhook address, send a test, disconnect. The address is a secret: it is never shown again. */
export function ChatSection({ orgId }: { orgId: string }) {
  const q = useChat(orgId, true);
  const act = useChatActions(orgId);
  const guard = useDemoGuard();
  const [typed, setTyped] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (q.isPending) return <Skeleton className="mt-4 h-16 w-full" />;
  if (!q.data) return null; // an older server without this feature: the card shows nothing extra
  const c = q.data;
  const connect = () => {
    if (guard()) return;
    setMsg(null);
    act.connect.mutate(typed.trim(), { onSuccess: () => setTyped(""), onError: (e) => setMsg({ ok: false, text: words(e, SETTINGS.chatBadAddress) }) });
  };
  const test = () => {
    if (guard()) return;
    setMsg(null);
    act.test.mutate(undefined, { onSuccess: (d) => setMsg({ ok: d.ok, text: d.message }), onError: (e) => setMsg({ ok: false, text: words(e, SETTINGS.chatFailed) }) });
  };
  const disconnect = () => {
    if (guard()) return;
    act.disconnect.mutate(undefined, { onSuccess: () => setMsg({ ok: true, text: SETTINGS.chatDisconnected }), onError: () => setMsg({ ok: false, text: SETTINGS.chatFailed }) });
  };
  const busy = act.connect.isPending || act.test.isPending || act.disconnect.isPending;
  return (
    <section className="mt-4" aria-label={SETTINGS.chatTitle} data-testid="chat-section">
      <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">{SETTINGS.chatTitle}<Explain id="settings.chat" about={SETTINGS.chatTitle} /></h3>
      <p className="mt-1 text-sm text-dim">{SETTINGS.chatNote}</p>
      {c.connected ? (
        <div className="mt-2 flex flex-col gap-2" data-testid="chat-connected">
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone="good">Connected</Pill>
            <span className="text-sm text-ink">{SETTINGS.chatConnected.replace("{service}", c.service_name ?? "").replace("{ending}", c.address_ending ?? "")}</span>
          </div>
          {c.last_post_failed && (
            <p role="alert" className="text-sm text-bad" data-testid="chat-failed">
              {SETTINGS.chatFailedPrefix}{c.last_post_failed} {SETTINGS.chatFailedCount.replace("{n}", String(c.failed_in_a_row))}
            </p>
          )}
          {!c.last_post_failed && c.last_ok_at && <p className="text-sm text-dim">{SETTINGS.chatWorks.replace("{when}", new Date(c.last_ok_at).toLocaleString())}</p>}
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={busy} onClick={test} className="rounded-full border border-rule-strong px-3 py-1.5 text-sm font-semibold text-ink disabled:opacity-50">{SETTINGS.chatSendTest}</button>
            <button type="button" disabled={busy} onClick={disconnect} className="rounded-full border border-rule-strong px-3 py-1.5 text-sm font-semibold text-ink disabled:opacity-50">{SETTINGS.chatDisconnect}</button>
          </div>
        </div>
      ) : (
        <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); connect(); }}>
          <label className="flex min-w-[16rem] flex-1 flex-col gap-1 text-sm text-ink">
            {SETTINGS.chatBox}
            <input type="password" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={SETTINGS.chatPlaceholder}
              className="rounded-[10px] border border-rule-strong bg-surface-2 px-3 py-2 text-sm text-ink" />
          </label>
          <button type="submit" disabled={busy || !typed.trim()} className="rounded-full border border-accent bg-accent px-3 py-2 text-sm font-semibold text-white disabled:opacity-50">{SETTINGS.chatConnect}</button>
        </form>
      )}
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "mt-2 text-sm text-ok" : "mt-2 text-sm text-bad"}>{msg.text}</p>}
    </section>
  );
}
