import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Button } from "../../../ui/primitives";
import { TREE } from "../copy";
import { Explain } from "../shared/Explain";
import { moveTargets, type LayoutIndex } from "./model";
import type { GroupCreate, GroupPatch, LayoutGroup } from "./types";

/** The words a person can pick for a group's kind. It is only a label; it changes no numbers. */
export const KIND_CHOICES = ["Department", "Team", "Project", "Role", "Client"];

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const first = box.current?.querySelector<HTMLElement>("input, select, button");
    first?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 grid place-items-center overflow-y-auto bg-black/50 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} role="dialog" aria-modal="true" aria-labelledby={id} className="panel w-full max-w-md p-5">
        <h2 id={id} className="break-words text-[17px] font-semibold tracking-tight text-ink">{title}</h2>
        <div className="mt-3 flex flex-col gap-3">{children}</div>
      </div>
    </div>
  );
}

function Buttons({ yes, busy, onCancel, danger, disabled }: { yes: string; busy: boolean; onCancel: () => void; danger?: boolean; disabled?: boolean }) {
  return (
    <div className="mt-1 flex flex-wrap justify-end gap-2">
      <Button variant="ghost" onClick={onCancel}>{TREE.cancel}</Button>
      <Button type="submit" variant={danger ? "danger" : "primary"} disabled={busy || disabled}>{busy ? TREE.saving : yes}</Button>
    </div>
  );
}

const Problem = ({ text }: { text: string | null }) =>
  text ? <p role="alert" className="rounded-[10px] border border-bad/40 px-3 py-2 text-sm text-ink">{TREE.couldNot} {text}</p> : null;

const field = "min-h-11 w-full rounded-[10px] border border-rule-strong bg-surface px-3 text-sm text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent sm:min-h-9";

/** Add a group inside `parent` (null = directly under the company). */
export function AddDialog({ parent, busy, problem, onSubmit, onClose }: { parent: LayoutGroup | null; busy: boolean; problem: string | null; onSubmit: (b: GroupCreate) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) onSubmit({ name: name.trim(), kind: kind || null, parent_id: parent?.group_id ?? null });
  };
  return (
    <Modal title={parent ? TREE.addTitle(parent.name) : TREE.addTitleTop} onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-[13px] font-semibold text-dim">
          {TREE.nameLabel}
          <input className={field} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-[13px] font-semibold text-dim">
          <span className="flex items-center gap-2">{TREE.kindLabel}<Explain id="tree.kind" about={TREE.kindLabel} /></span>
          <select className={field} value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">{TREE.kindNone}</option>
            {KIND_CHOICES.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        </label>
        <Problem text={problem} />
        <Buttons yes={TREE.addYes} busy={busy} onCancel={onClose} disabled={!name.trim()} />
      </form>
    </Modal>
  );
}

export function RenameDialog({ group, busy, problem, onSubmit, onClose }: { group: LayoutGroup; busy: boolean; problem: string | null; onSubmit: (b: GroupPatch) => void; onClose: () => void }) {
  const [name, setName] = useState(group.name);
  const [kind, setKind] = useState(group.kind ?? "");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    const body: GroupPatch = {};
    if (name.trim() !== group.name) body.name = name.trim();
    if (kind !== (group.kind ?? "")) body.kind = kind || null;
    onSubmit(body);
  };
  return (
    <Modal title={TREE.renameTitle(group.name)} onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-[13px] font-semibold text-dim">
          {TREE.nameLabel}
          <input className={field} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-[13px] font-semibold text-dim">
          <span className="flex items-center gap-2">{TREE.kindLabel}<Explain id="tree.kind" about={TREE.kindLabel} /></span>
          <select className={field} value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">{TREE.kindNone}</option>
            {[...new Set([...(group.kind && !KIND_CHOICES.includes(group.kind) ? [group.kind] : []), ...KIND_CHOICES])].map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        </label>
        <Problem text={problem} />
        <Buttons yes={TREE.renameYes} busy={busy} onCancel={onClose} disabled={!name.trim()} />
      </form>
    </Modal>
  );
}

/** Move a group. It warns about the 7-day hold and says that history follows the layout as it is now, before anything changes. */
export function MoveDialog({ group, ix, maxDepth, busy, problem, onSubmit, onClose }: { group: LayoutGroup; ix: LayoutIndex; maxDepth: number; busy: boolean; problem: string | null; onSubmit: (b: GroupPatch) => void; onClose: () => void }) {
  const targets = moveTargets(ix, group.group_id, maxDepth).filter((t) => t.id !== group.parent_id);
  const topOk = !!group.parent_id;
  const options: Array<{ id: string | null; name: string; depth: number }> = [...(topOk ? [{ id: null, name: TREE.moveTop, depth: 0 }] : []), ...targets];
  const [to, setTo] = useState<string>(options[0]?.id ?? "");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (options.length) onSubmit({ parent_id: to === "" ? null : to });
  };
  return (
    <Modal title={TREE.moveTitle(group.name)} onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-3">
        {options.length === 0 ? (
          <p className="text-sm text-dim">{TREE.moveNowhere}</p>
        ) : (
          <label className="flex flex-col gap-1 text-[13px] font-semibold text-dim">
            {TREE.moveTo}
            <select className={field} value={to} onChange={(e) => setTo(e.target.value)}>
              {options.map((o) => <option key={o.id ?? "top"} value={o.id ?? ""}>{`${" ".repeat(Math.max(0, o.depth - 1))}${o.name}`}</option>)}
            </select>
          </label>
        )}
        <div role="note" className="rounded-[12px] border border-warn/40 bg-warn-soft px-3 py-2 text-[13px] text-ink">
          <p className="flex items-start gap-2"><span>{TREE.moveWarnHold}</span><Explain id="tree.hold" about="the 7 day hold" /></p>
          <p className="mt-1">{TREE.moveWarnHistory}</p>
        </div>
        <Problem text={problem} />
        <Buttons yes={TREE.moveYes(group.name)} busy={busy} onCancel={onClose} disabled={options.length === 0} />
      </form>
    </Modal>
  );
}

/** Delete: only offered when nothing is inside. */
export function DeleteDialog({ group, parentName, busy, problem, onSubmit, onClose }: { group: LayoutGroup; parentName: string | null; busy: boolean; problem: string | null; onSubmit: () => void; onClose: () => void }) {
  return (
    <Modal title={TREE.deleteTitle(group.name)} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); onSubmit(); }} className="flex flex-col gap-3">
        <p className="text-sm text-dim">{parentName ? TREE.deleteText(parentName) : TREE.deleteTextTop}</p>
        <Problem text={problem} />
        <Buttons yes={TREE.deleteYes(group.name)} busy={busy} onCancel={onClose} danger />
      </form>
    </Modal>
  );
}
