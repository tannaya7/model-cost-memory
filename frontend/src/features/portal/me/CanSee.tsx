import { useState } from "react";
import { Button, Panel } from "../../../ui/primitives";
import { ME, JOIN } from "../copy";
import { Explain } from "../shared/Explain";
import { useNotice } from "./api";

/** The three-line version of what the company can and cannot see, with the full notice behind "Read it". */
export function CanSee({ orgId }: { orgId: string }) {
  const [open, setOpen] = useState(false);
  const notice = useNotice(orgId, open);
  return (
    <Panel className="p-4" aria-label={ME.seesTitle} data-testid="can-see">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{ME.seesTitle}<Explain id="me.canSee" about={ME.seesTitle} /></h2>
        <div className="flex items-center gap-2">
          <Button size="sm" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? ME.closeIt : ME.readIt}</Button>
          <Explain id="me.readIt" about={ME.readIt} />
        </div>
      </div>
      <ul className="mt-3 flex flex-col gap-2 text-sm">
        {JOIN.canSee.map((t) => (
          <li key={t} className="flex gap-2"><strong className="w-9 shrink-0 text-ok">{ME.seesYes}</strong><span className="min-w-0 text-ink">{t}</span></li>
        ))}
        {JOIN.cannotSee.map((t) => (
          <li key={t} className="flex gap-2"><strong className="w-9 shrink-0 text-bad">{ME.seesNo}</strong><span className="min-w-0 text-ink">{t}</span></li>
        ))}
      </ul>
      {open && (
        <div className="mt-4 flex flex-col gap-3" data-testid="notice-body">
          {notice.isPending && <p role="status" className="text-sm text-dim">{ME.noticeLoading}</p>}
          {notice.isError && <p role="alert" className="text-sm text-bad">{ME.noticeFailed}</p>}
          {notice.data && Array.isArray(notice.data.sections) && notice.data.sections.map((s) => (
            <section key={s.heading}>
              <h3 className="text-sm font-semibold text-ink">{s.heading}</h3>
              {s.body.map((b) => <p key={b} className="mt-1 text-sm text-dim">{b}</p>)}
            </section>
          ))}
        </div>
      )}
    </Panel>
  );
}
