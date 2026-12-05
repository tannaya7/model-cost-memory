import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError } from "../../../shared/api/apiFetch";
import { Button, Panel } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import { NAV_LABELS, TREE, type SubtitleKey } from "../copy";
import { Explain } from "../shared/Explain";
import { PeriodPicker, usePeriod } from "../shared/PeriodPicker";
import { ScreenHeader } from "../shared/ScreenHeader";
import { EmptyPanel, ErrorPanel, LoadingPanel, NotAllowedPanel } from "../shared/StatePanels";
import { usePortal } from "../shell/context";
import { AddDialog, DeleteDialog, MoveDialog, RenameDialog } from "./Dialogs";
import { useDemoGuard } from "../demo/demoGuard";
import { useAddGroup, useChangeGroup, useDeleteGroup, useLayout } from "./hooks";
import { ROOT_ID, indexLayout, pathTo, visibleRows } from "./model";
import { CompanyPanel, NodePanel, type PanelActions } from "./NodePanel";
import { WithHint } from "./PanelParts";
import { TreeView } from "./TreeView";
import type { GroupCreate, GroupPatch, LayoutGroup } from "./types";

type Dialog = { kind: "add"; parent: LayoutGroup | null } | { kind: "rename"; group: LayoutGroup } | { kind: "move"; group: LayoutGroup } | { kind: "delete"; group: LayoutGroup } | null;

const reasonOf = (e: unknown) => (e instanceof ApiError ? e.message : e instanceof Error ? e.message : "Please try again.");

function useIsPhone() {
  const [phone, setPhone] = useState(() => typeof window !== "undefined" && window.innerWidth < 768);
  useEffect(() => {
    const on = () => setPhone(window.innerWidth < 768);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return phone;
}

/** Screen C: the company layout on the left, the picked group's numbers on the right. */
export function TreeScreen() {
  const { orgId, orgName, base, role } = usePortal();
  const [period, setPeriod] = usePeriod();
  const [params, setParams] = useSearchParams();
  const phone = useIsPhone();
  const toast = useToast();
  const allowed = role !== "employee";
  const q = useLayout(orgId, allowed);
  const layout = q.data;
  const ix = useMemo(() => indexLayout(layout?.groups ?? []), [layout]);

  const isManager = role === "manager" || Boolean(layout?.your_group_id);
  const rootName = isManager ? null : orgName || TREE.kindCompany;
  const canEdit = Boolean(layout?.can_edit) && (role === "owner" || role === "admin") && !isManager;

  const wanted = params.get("node") ?? "";
  const home = isManager ? layout?.your_group_id ?? ix.tops[0]?.group_id ?? "" : ROOT_ID;
  const selectedId = (wanted === ROOT_ID && !isManager) || ix.byId.has(wanted) ? wanted : home;
  const selected = ix.byId.get(selectedId) ?? null;

  const [editing, setEditing] = useState(false);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState<Set<string>>(new Set([ROOT_ID]));
  const [panelOpen, setPanelOpen] = useState(() => Boolean(params.get("node")));
  const seeded = useRef(false);

  // First time the layout arrives: open the company, its top groups and the way down to the picked group.
  useEffect(() => {
    if (!layout || seeded.current) return;
    seeded.current = true;
    const next = new Set<string>([ROOT_ID, ...ix.tops.map((g) => g.group_id)]);
    for (const g of pathTo(ix, selectedId)) next.add(g.group_id);
    setOpen(next);
  }, [layout, ix, selectedId]);

  const rows = useMemo(() => visibleRows(ix, open, rootName, filter), [ix, open, rootName, filter]);

  const select = useCallback(
    (id: string) => {
      setParams((prev) => {
        const next = new URLSearchParams(prev);
        next.set("node", id);
        return next;
      });
      setPanelOpen(true);
    },
    [setParams],
  );
  const toggle = (id: string, on: boolean) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  const expandAll = () => setOpen(new Set([ROOT_ID, ...[...ix.children.keys()]]));
  const collapseAll = () => setOpen(new Set([ROOT_ID]));
  const allOpen = ix.children.size > 0 && [...ix.children.keys()].every((k) => open.has(k));

  const add = useAddGroup(orgId);
  const change = useChangeGroup(orgId);
  const del = useDeleteGroup(orgId);
  const guard = useDemoGuard();
  const close = () => {
    setDialog(null);
    setProblem(null);
  };
  const fail = (e: unknown) => setProblem(reasonOf(e));

  const submitAdd = (body: GroupCreate) =>
    guard() || add.mutate(body, {
      onSuccess: (g) => {
        close();
        toast({ message: TREE.addedToast(g.name), kind: "success" });
        if (body.parent_id) toggle(body.parent_id, true);
        else toggle(ROOT_ID, true);
        select(g.group_id);
      },
      onError: fail,
    });
  const submitChange = (group: LayoutGroup, body: GroupPatch) =>
    guard() || change.mutate(
      { id: group.group_id, body },
      {
        onSuccess: () => {
          close();
          if (body.parent_id !== undefined) toggle(body.parent_id ?? ROOT_ID, true);
        },
        onError: fail,
      },
    );
  const submitDelete = (group: LayoutGroup) =>
    guard() || del.mutate(group.group_id, {
      onSuccess: () => {
        close();
        select(group.parent_id && ix.byId.has(group.parent_id) ? group.parent_id : home);
      },
      onError: fail,
    });

  if (!allowed) return <NotAllowedPanel />;

  const actions: PanelActions = {
    editing: editing && canEdit,
    onAdd: (parent) => setDialog({ kind: "add", parent }),
    onRename: (group) => setDialog({ kind: "rename", group }),
    onMove: (group) => setDialog({ kind: "move", group }),
    onDelete: (group) => setDialog({ kind: "delete", group }),
  };
  const screen: SubtitleKey = role === "manager" ? "manager" : "tree";
  const yourGroup = layout?.your_group_id ? ix.byId.get(layout.your_group_id)?.name : ix.tops[0]?.name;
  const common = layout
    ? { orgId, base, period, onPeriod: setPeriod, ix, layout, canSeeAdvisor: role !== "manager", actions, onSelect: select }
    : null;

  const left = (
    <Panel className="flex min-w-0 flex-col gap-3 p-3" aria-label={TREE.treeLabel}>
      <div className="flex items-center gap-2">
        <label className="min-w-0 flex-1">
          <span className="sr-only">{TREE.search}</span>
          <input
            type="search"
            value={filter}
            placeholder={TREE.search}
            onChange={(e) => setFilter(e.target.value)}
            className="min-h-11 w-full rounded-[10px] border border-rule-strong bg-surface px-3 text-sm text-ink sm:min-h-9"
          />
        </label>
        <Explain id="tree.search" about={TREE.search} />
      </div>
      {rows.length === 0 && filter ? <p className="px-2 text-sm text-dim">{TREE.searchNone}</p> : <TreeView rows={rows} selectedId={selectedId} open={open} onSelect={select} onToggle={toggle} />}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="ghost" onClick={allOpen ? collapseAll : expandAll}>{allOpen ? TREE.collapseAll : TREE.expandAll}</Button>
        {editing && canEdit && (
          <WithHint hint="tree.add" about={TREE.addGroup}>
            <Button size="sm" onClick={() => setDialog({ kind: "add", parent: selected })}>{`+ ${TREE.addGroup}`}</Button>
          </WithHint>
        )}
      </div>
      <p className="flex items-start gap-2 text-[12px] text-muted">
        <span>{TREE.legend}</span>
        <Explain id="tree.lock" about={TREE.lockWord} />
      </p>
    </Panel>
  );

  const right = !layout || !common ? null : selectedId === ROOT_ID ? (
    ix.tops.length === 0 ? (
      <div className="flex flex-col gap-3">
        <EmptyPanel title={TREE.noGroups} why={TREE.noGroupsWhy} />
        {canEdit && <div><Button variant="primary" onClick={() => setDialog({ kind: "add", parent: null })}>{TREE.addGroup}</Button></div>}
      </div>
    ) : (
      <CompanyPanel name={rootName ?? ""} c={common} tops={ix.tops} editing={editing && canEdit} onAdd={() => setDialog({ kind: "add", parent: null })} />
    )
  ) : selected ? (
    <NodePanel key={selected.group_id} group={selected} rootName={rootName} c={common} />
  ) : (
    <EmptyPanel title={TREE.notFound} why={TREE.noGroupsWhy} />
  );

  const showList = !phone || !panelOpen;
  const showPanel = !phone || panelOpen;

  return (
    <div className="flex min-w-0 flex-col gap-4" data-screen="tree" data-phone={phone ? "yes" : "no"}>
      <ScreenHeader
        screen={screen}
        title={NAV_LABELS.tree}
        actions={
          <>
            <PeriodPicker value={period} onChange={setPeriod} />
            {canEdit && !editing && (
              <WithHint hint="tree.edit" about={TREE.edit}>
                <Button size="sm" onClick={() => setEditing(true)} aria-label={phone ? TREE.editOnPhone : TREE.edit}>{phone ? "..." : TREE.edit}</Button>
              </WithHint>
            )}
          </>
        }
      />

      {isManager && yourGroup && (
        <p data-part="scope" role="note" className="flex flex-wrap items-center gap-2 rounded-[12px] border border-accent/30 bg-accent-soft px-4 py-2 text-sm font-semibold text-ink">
          {TREE.scope(yourGroup)}
          <Explain id="tree.scope" about={TREE.scope(yourGroup)} />
        </p>
      )}
      {!canEdit && layout && <p className="text-[13px] text-dim" data-part="read-only">{TREE.readOnly}</p>}
      {editing && canEdit && (
        <div role="status" data-part="editing-strip" className="flex flex-wrap items-center justify-between gap-2 rounded-[12px] border border-accent/40 bg-accent-soft px-4 py-2 text-sm text-ink">
          <span><strong>{TREE.editing}</strong> {TREE.editingMore}</span>
          <WithHint hint="tree.done" about={TREE.done}><Button size="sm" variant="primary" onClick={() => setEditing(false)}>{TREE.done}</Button></WithHint>
        </div>
      )}

      {q.isPending && <LoadingPanel shape="list" />}
      {q.isError && <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />}

      {layout && (
        <div className="grid min-w-0 gap-4 md:grid-cols-[minmax(240px,300px)_minmax(0,1fr)]">
          {showList && <div className="min-w-0">{left}</div>}
          {showPanel && (
            <div className="min-w-0" data-testid="right-side">
              {phone && (
                <Button size="sm" variant="ghost" className="mb-2 min-h-11" onClick={() => setPanelOpen(false)}>{`< ${TREE.back}`}</Button>
              )}
              {right}
            </div>
          )}
        </div>
      )}

      {dialog?.kind === "add" && <AddDialog parent={dialog.parent} busy={add.isPending} problem={problem} onSubmit={submitAdd} onClose={close} />}
      {dialog?.kind === "rename" && <RenameDialog group={dialog.group} busy={change.isPending} problem={problem} onSubmit={(b) => submitChange(dialog.group, b)} onClose={close} />}
      {dialog?.kind === "move" && layout && <MoveDialog group={dialog.group} ix={ix} maxDepth={layout.caps.max_depth} busy={change.isPending} problem={problem} onSubmit={(b) => submitChange(dialog.group, b)} onClose={close} />}
      {dialog?.kind === "delete" && <DeleteDialog group={dialog.group} parentName={dialog.group.parent_id ? ix.byId.get(dialog.group.parent_id)?.name ?? null : null} busy={del.isPending} problem={problem} onSubmit={() => submitDelete(dialog.group)} onClose={close} />}
    </div>
  );
}
