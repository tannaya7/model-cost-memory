import { useState } from "react";
import { InlineConfirm } from "../../../ui/InlineConfirm";
import { Button, cx } from "../../../ui/primitives";
import { WIZARD } from "../copy";
import { Explain } from "../shared/Explain";
import { addGroup, ordered, removeGroup, renameGroup, setKind, template, type GroupDraft, type TemplateId } from "./tree";

const S = WIZARD.s2;
const IDS: TemplateId[] = ["startup", "agency", "enterprise", "blank"];

/** A2: pick a starting layout, then preview and edit it as a list of groups. Rename in place, add inside a group, remove with a check. */
export function Step2Layout({ groups, picked, locked, error, onChange }: { groups: GroupDraft[]; picked: TemplateId | null; locked: boolean; error: string | null; onChange: (groups: GroupDraft[], picked: TemplateId | null) => void }) {
  const [removing, setRemoving] = useState<string | null>(null);
  const rows = ordered(groups);
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <p className="text-sm text-dim">{S.intro}</p>
      {locked ? <p role="note" className="rounded-[10px] bg-surface-2 p-3 text-sm text-dim">{S.locked}</p> : (
        <div className="-mx-1 flex max-w-full gap-3 overflow-x-auto px-1 pb-1 md:grid md:grid-cols-4" role="group" aria-label={S.intro}>
          {IDS.map((id) => (
            <div key={id} data-template={id} className={cx("flex w-44 shrink-0 flex-col gap-1 rounded-[12px] border p-3 md:w-auto", picked === id ? "border-accent bg-accent-soft" : "border-rule")}>
              <div className="flex items-center gap-1"><strong>{S.templates[id]}</strong><Explain id="wizard.template" about={S.templates[id]} /></div>
              <p className="text-xs text-dim">{S.templateSub[id]}</p>
              <Button size="sm" variant={picked === id ? "secondary" : "primary"} className="mt-auto" aria-label={`${S.use}: ${S.templates[id]}`} onClick={() => onChange(template(id), id)}>{picked === id ? S.inUse : S.use}</Button>
            </div>
          ))}
        </div>
      )}
      <section aria-label={S.treeLabel} className="min-w-0">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold">{S.previewLabel}</h3>
          <Explain id="wizard.layout" about={S.previewLabel} />
          {!locked && <Button size="sm" onClick={() => onChange(addGroup(groups, null, ""), picked)}>{S.add}</Button>}
        </div>
        {rows.length === 0 && <p className="text-sm text-dim">{S.blankEmpty}</p>}
        <ul className="flex flex-col gap-2" role="tree" aria-label={S.treeLabel}>
          {rows.map((x) => (
            <li key={x.ref} role="treeitem" aria-level={x.depth + 1} aria-selected={false} style={{ marginLeft: `${Math.min(x.depth, 6) * 12}px` }} className="min-w-0 rounded-[10px] border border-rule px-2 py-2">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <input aria-label={S.renameGroup(x.name || S.newName)} value={x.name} disabled={locked} placeholder={S.newName} maxLength={60} onChange={(e) => onChange(renameGroup(groups, x.ref, e.target.value), picked)} className="min-w-0 flex-1 rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm" />
                <select aria-label={`${S.kindLabel}: ${x.name}`} disabled={locked} value={x.kind ?? ""} onChange={(e) => onChange(setKind(groups, x.ref, e.target.value || null), picked)} className="rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm">
                  <option value="">{S.noKind}</option>
                  {S.kinds.map((k) => <option key={k} value={k}>{k}</option>)}
                </select>
                <Explain id="wizard.kind" about={`${S.kindLabel}: ${x.name}`} />
                {!locked && <Button size="sm" variant="ghost" aria-label={S.addInside(x.name || S.newName)} onClick={() => onChange(addGroup(groups, x.ref, ""), picked)}>+</Button>}
                {!locked && <Button size="sm" variant="ghost" aria-label={S.remove(x.name || S.newName)} onClick={() => setRemoving(x.ref)}>x</Button>}
              </div>
              {removing === x.ref && (
                <InlineConfirm danger label={S.remove(x.name)} confirmLabel={S.remove(x.name || S.newName)} cancelLabel={WIZARD.back} onConfirm={() => { onChange(removeGroup(groups, x.ref), picked); setRemoving(null); }} onCancel={() => setRemoving(null)}>{S.removeNote}</InlineConfirm>
              )}
            </li>
          ))}
        </ul>
        <p className="mt-2 text-[13px] text-dim">{S.definition}</p>
        {error && <p role="alert" className="mt-2 text-sm text-bad">{error}</p>}
      </section>
      <p className="text-sm text-dim">{S.privacyNote}</p>
    </div>
  );
}
