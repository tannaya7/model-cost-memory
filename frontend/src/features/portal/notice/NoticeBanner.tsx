import { useState } from "react";
import { Button } from "../../../ui/primitives";
import { NOTICE } from "../copy";
import { useDemoGuard } from "../demo/demoGuard";
import { Explain } from "../shared/Explain";
import { usePortal } from "../shell/context";
import { useAcceptNotice, useAckStatus, useNoticeToAccept } from "./api";

/** Shown to a member whose company asked to change its privacy rules and who has not accepted the new notice yet.
 *  It stays out of the way (renders nothing) when nothing is asked of the person or the server cannot say. */
export function NoticeBanner() {
  const { orgId } = usePortal();
  const status = useAckStatus(orgId);
  const guard = useDemoGuard();
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const notice = useNoticeToAccept(orgId, open);
  const accept = useAcceptNotice(orgId);
  if (!status.data?.must_accept) return null;
  const version = notice.data?.version ?? status.data.notice_version;
  const go = () => {
    if (guard()) return;
    setFailed(false);
    accept.mutate(version, { onSuccess: () => setOpen(false), onError: () => setFailed(true) });
  };
  return (
    <section role="region" aria-label={NOTICE.title} data-testid="notice-banner" className="mb-4 rounded-[12px] border border-warn bg-surface-2 p-4">
      <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">{NOTICE.banner}<Explain id="notice.banner" about={NOTICE.title} /></p>
      {status.data.message && <p className="mt-1 text-sm text-dim">{status.data.message}</p>}
      {!open && <Button className="mt-3" variant="primary" onClick={() => setOpen(true)}>{NOTICE.open}</Button>}
      {open && (
        <div className="mt-3 flex flex-col gap-3" data-testid="notice-to-accept">
          {notice.isPending && <p role="status" className="text-sm text-dim">{NOTICE.loading}</p>}
          {notice.isError && <p role="alert" className="text-sm text-bad">{NOTICE.failed}</p>}
          {notice.data && Array.isArray(notice.data.sections) && notice.data.sections.map((s) => (
            <section key={s.heading}>
              <h3 className="text-sm font-semibold text-ink">{s.heading}</h3>
              {s.body.map((b) => <p key={b} className="mt-1 text-sm text-dim">{b}</p>)}
            </section>
          ))}
          {failed && <p role="alert" className="text-sm text-bad">{NOTICE.acceptFailed}</p>}
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary" disabled={accept.isPending || notice.isPending} onClick={go}>{NOTICE.accept}</Button>
            <Explain id="notice.accept" about={NOTICE.accept} />
            <Button variant="ghost" onClick={() => setOpen(false)}>{NOTICE.close}</Button>
          </div>
        </div>
      )}
    </section>
  );
}
