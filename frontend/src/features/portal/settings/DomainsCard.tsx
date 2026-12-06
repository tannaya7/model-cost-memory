import { useState } from "react";
import { ApiError } from "../../../shared/api/apiFetch";
import { Panel, Pill, Skeleton } from "../../../ui/primitives";
import { SETTINGS } from "../copy";
import { useDemoGuard } from "../demo/demoGuard";
import { Explain } from "../shared/Explain";
import { useDomainActions, useDomains, type CompanyDomain } from "./api";

const words = (e: unknown) => (e instanceof ApiError && e.message ? e.message : SETTINGS.domainsFailed);

/** Join by company address: prove a web address with a DNS line, then switch on joining for verified work addresses. Nothing is emailed. */
export function DomainsCard({ orgId }: { orgId: string }) {
  const q = useDomains(orgId);
  const act = useDomainActions(orgId);
  const guard = useDemoGuard();
  const [typed, setTyped] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const run = <T,>(m: { mutate: (v: T, o: { onSuccess?: (d: unknown) => void; onError?: (e: unknown) => void }) => void }, v: T, ok?: (d: unknown) => void) => {
    if (guard()) return;
    setMsg(null);
    m.mutate(v, { onSuccess: ok, onError: (e) => setMsg(words(e)) });
  };
  const copy = async (d: CompanyDomain) => {
    try { await navigator.clipboard.writeText(d.txt_line); setCopied(d.domain_id); } catch { setMsg(SETTINGS.domainsFailed); }
  };
  return (
    <Panel className="p-4" aria-label={SETTINGS.domainsTitle} data-testid="domains-card">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{SETTINGS.domainsTitle}<Explain id="settings.domains" about={SETTINGS.domainsTitle} /></h2>
      <p className="mt-1 text-sm text-dim">{SETTINGS.domainsNote}</p>
      <ol className="mt-2 list-decimal pl-5 text-sm text-dim">{SETTINGS.domainsSteps.map((s) => <li key={s}>{s}</li>)}</ol>
      {q.data && <p className="mt-2 text-sm text-dim">{q.data.free_mail_note} {q.data.joins_as}</p>}
      {q.isPending && <Skeleton className="mt-3 h-24 w-full" />}
      {q.isError && <p role="alert" className="mt-2 text-sm text-bad">We could not load this. Nothing was lost.</p>}
      <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); run(act.add, typed.trim(), () => setTyped("")); }}>
        <label className="flex flex-col gap-1 text-sm font-semibold text-ink">
          {SETTINGS.domainsAddLabel}
          <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="example.com" className="rounded-[10px] border border-rule-strong bg-surface px-3 py-1.5 text-sm font-normal" />
        </label>
        <button type="submit" disabled={!typed.trim() || act.add.isPending} className="rounded-full border border-accent bg-accent px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50">{SETTINGS.domainsAdd}</button>
      </form>
      {q.data && q.data.domains.length === 0 && <p className="mt-3 text-sm text-dim">{SETTINGS.domainsEmpty}</p>}
      <ul className="mt-3 flex flex-col gap-3">
        {q.data?.domains.map((d) => (
          <li key={d.domain_id} className="rounded-[12px] border border-rule p-3" data-testid={`domain-${d.domain}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-semibold text-ink">{d.domain}</span>
              <Pill tone={d.verified ? "good" : "info"}>{d.verified ? SETTINGS.domainsProven : SETTINGS.domainsNotProven}</Pill>
              {d.verified && <Pill tone={d.auto_join_enabled ? "good" : "info"}>{d.auto_join_enabled ? SETTINGS.domainsJoinOn : SETTINGS.domainsJoinOff}</Pill>}
            </div>
            {!d.verified && (
              <div className="mt-2">
                <code className="block break-all rounded-[8px] bg-surface-3 px-2 py-1 text-[13px] text-ink">{d.txt_line}</code>
                <div className="mt-2 flex gap-2">
                  <button type="button" onClick={() => void copy(d)} className="rounded-full border border-rule-strong px-3 py-1.5 text-sm font-semibold text-ink">{SETTINGS.domainsCopy}</button>
                  <button type="button" disabled={act.check.isPending} onClick={() => run(act.check, d.domain_id)} className="rounded-full border border-accent bg-accent px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50">{SETTINGS.domainsCheck}</button>
                </div>
                {copied === d.domain_id && <p role="status" className="mt-1 text-sm text-ok">{SETTINGS.domainsCopied}</p>}
                {d.note && <p className="mt-1 text-sm text-dim">{d.note}</p>}
              </div>
            )}
            {d.verified && (
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-2 text-sm text-ink">
                  {SETTINGS.domainsLanding}
                  <select
                    value={d.landing_group_id ?? ""}
                    disabled={act.setJoin.isPending}
                    onChange={(e) => run(act.setJoin, { id: d.domain_id, enabled: d.auto_join_enabled, group: e.target.value || null })}
                    className="rounded-[10px] border border-rule-strong bg-surface px-2 py-1 text-sm"
                  >
                    <option value="">{SETTINGS.domainsUnassigned}</option>
                    {q.data?.groups.map((g) => <option key={g.group_id} value={g.group_id}>{g.name}</option>)}
                  </select>
                </label>
                <button type="button" disabled={act.setJoin.isPending} onClick={() => run(act.setJoin, { id: d.domain_id, enabled: !d.auto_join_enabled, group: d.landing_group_id })}
                  className="rounded-full border border-accent px-3 py-1.5 text-sm font-semibold text-accent disabled:opacity-50">{d.auto_join_enabled ? SETTINGS.domainsSwitchOff : SETTINGS.domainsSwitchOn}</button>
              </div>
            )}
            <button type="button" onClick={() => run(act.remove, d.domain_id)} className="mt-2 text-sm font-semibold text-bad hover:underline">{SETTINGS.domainsRemove}</button>
          </li>
        ))}
      </ul>
      {msg && <p role="alert" className="mt-2 text-sm text-bad">{msg}</p>}
    </Panel>
  );
}
