import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { cx } from "../../../ui/primitives";
import { TREE } from "../copy";
import { isLocked, typeAhead, type Row } from "./model";

function Lock() {
  return (
    <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <rect x="4.5" y="9" width="11" height="8" rx="2" />
      <path d="M7 9V6.5a3 3 0 0 1 6 0V9" />
    </svg>
  );
}

function Arrow({ open }: { open: boolean }) {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden className={cx("transition-transform motion-reduce:transition-none", open && "rotate-90")}>
      <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/**
 * The company layout as a tree. One tab stop; arrows move, Right and Left open and close, Enter or Space picks,
 * Home and End jump, and typing the start of a name jumps to it. A lock plus the words "hidden for privacy"
 * (for a screen reader) marks a small group, never colour alone.
 */
export function TreeView({
  rows,
  selectedId,
  open,
  onSelect,
  onToggle,
  label = TREE.treeLabel,
}: {
  rows: Row[];
  selectedId: string;
  open: Set<string>;
  onSelect: (id: string) => void;
  onToggle: (id: string, next: boolean) => void;
  label?: string;
}) {
  const [focusId, setFocusId] = useState(selectedId);
  const refs = useRef(new Map<string, HTMLDivElement>());
  const typed = useRef({ text: "", at: 0 });
  const index = useMemo(() => new Map(rows.map((r, i) => [r.id, i])), [rows]);
  const current = index.has(focusId) ? focusId : index.has(selectedId) ? selectedId : rows[0]?.id;

  // Follow the picked group only when the pick changes. Depending on the rows too would snap the keyboard
  // position back to the picked group every time a group is opened or closed.
  useEffect(() => {
    setFocusId(selectedId);
  }, [selectedId]);

  const focusRow = (id: string | undefined) => {
    if (!id) return;
    setFocusId(id);
    refs.current.get(id)?.focus();
  };

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const at = current ? index.get(current) ?? 0 : 0;
    const row = rows[at];
    if (!row || e.ctrlKey || e.metaKey || e.altKey) return;
    switch (e.key) {
      case "ArrowDown":
        e.preventDefault();
        focusRow(rows[Math.min(rows.length - 1, at + 1)]?.id);
        return;
      case "ArrowUp":
        e.preventDefault();
        focusRow(rows[Math.max(0, at - 1)]?.id);
        return;
      case "Home":
        e.preventDefault();
        focusRow(rows[0]?.id);
        return;
      case "End":
        e.preventDefault();
        focusRow(rows[rows.length - 1]?.id);
        return;
      case "ArrowRight":
        e.preventDefault();
        if (row.hasChildren && !open.has(row.id)) onToggle(row.id, true);
        else if (row.hasChildren) focusRow(rows[at + 1]?.id);
        return;
      case "ArrowLeft":
        e.preventDefault();
        if (row.hasChildren && open.has(row.id)) onToggle(row.id, false);
        else if (row.parentId && index.has(row.parentId)) focusRow(row.parentId);
        return;
      case "Enter":
      case " ":
        e.preventDefault();
        onSelect(row.id);
        return;
      default:
        if (e.key.length === 1 && /\S/.test(e.key)) {
          const now = Date.now();
          const t = typed.current;
          t.text = now - t.at > 700 ? e.key : t.text + e.key;
          t.at = now;
          const hit = typeAhead(rows, at, t.text);
          if (hit >= 0) focusRow(rows[hit].id);
        }
    }
  };

  return (
    <div role="tree" aria-label={label} onKeyDown={onKey} className="flex flex-col gap-0.5" data-testid="layout-tree">
      {rows.map((r) => {
        const selected = r.id === selectedId;
        const isOpen = open.has(r.id);
        const locked = isLocked(r.status);
        const name = `${r.name}${r.kind && r.kind !== "Company" ? `, ${r.kind}` : ""}${locked ? `, ${TREE.lockWord}` : ""}`;
        return (
          <div
            key={r.id}
            ref={(el) => {
              if (el) refs.current.set(r.id, el);
              else refs.current.delete(r.id);
            }}
            role="treeitem"
            aria-label={name}
            aria-level={r.level}
            aria-setsize={r.setSize}
            aria-posinset={r.position}
            aria-selected={selected}
            aria-expanded={r.hasChildren ? isOpen : undefined}
            tabIndex={r.id === current ? 0 : -1}
            data-tree-id={r.id}
            onClick={() => {
              setFocusId(r.id);
              onSelect(r.id);
            }}
            style={{ paddingLeft: `${(r.level - 1) * 16 + 8}px` }}
            className={cx(
              "flex min-h-11 cursor-pointer items-center gap-2 rounded-[10px] border-l-[3px] pr-2 text-sm outline-none transition-colors focus-visible:ring-2 focus-visible:ring-accent sm:min-h-9",
              selected ? "border-accent bg-accent-soft font-semibold text-ink" : "border-transparent text-dim hover:bg-surface-2 hover:text-ink",
            )}
          >
            {r.hasChildren ? (
              <button
                type="button"
                tabIndex={-1}
                aria-hidden
                onClick={(e) => {
                  e.stopPropagation();
                  onToggle(r.id, !isOpen);
                }}
                className="grid h-6 w-6 shrink-0 place-items-center rounded text-muted hover:text-ink"
              >
                <Arrow open={isOpen} />
              </button>
            ) : (
              <span className="h-6 w-6 shrink-0" aria-hidden />
            )}
            <span className="min-w-0 flex-1 break-words">{r.name}</span>
            {locked && (
              <span className="shrink-0 text-muted" data-lock>
                <Lock />
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}
