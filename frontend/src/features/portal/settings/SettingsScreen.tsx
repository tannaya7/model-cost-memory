import { useState } from "react";
import { Link } from "react-router-dom";
import { Panel, Segmented } from "../../../ui/primitives";
import { SETTINGS } from "../copy";
import { Explain } from "../shared/Explain";
import { ScreenHeader } from "../shared/ScreenHeader";
import { NotAllowedPanel } from "../shared/StatePanels";
import { usePortal } from "../shell/context";
import { HistoryCard } from "./HistoryCard";
import { DomainsCard } from "./DomainsCard";
import { NotifyCard } from "./NotifyCard";
import { PlansCard } from "./PlansCard";
import { PrivacyCard } from "./PrivacyCard";

type Tab = "privacy" | "notifications" | "domains" | "plans" | "history";

/** Screen J: privacy mode, what we send, plan prices and History. Owners and admins only. */
export function SettingsScreen() {
  const { orgId, role } = usePortal();
  const [tab, setTab] = useState<Tab>("privacy");
  if (role !== "owner" && role !== "admin") return <NotAllowedPanel />;
  const canEdit = true;
  return (
    <div className="flex min-w-0 flex-col gap-5" data-screen="settings">
      <ScreenHeader screen="settings" />
      <div className="flex max-w-full items-center gap-2">
        <div className="min-w-0 max-w-full overflow-x-auto">
          <Segmented<Tab>
            label={SETTINGS.tabsLabel}
            value={tab}
            onChange={setTab}
            options={[
              { value: "privacy", label: SETTINGS.tabs.privacy },
              { value: "notifications", label: SETTINGS.tabs.notifications },
              { value: "domains", label: SETTINGS.tabs.domains },
              { value: "plans", label: SETTINGS.tabs.plans },
              { value: "history", label: SETTINGS.tabs.history },
            ]}
          />
        </div>
        <Explain id="settings.tabs" about={SETTINGS.tabsLabel} />
      </div>
      {tab === "privacy" && <PrivacyCard orgId={orgId} isOwner={role === "owner"} />}
      {tab === "notifications" && <NotifyCard orgId={orgId} canEdit={canEdit} />}
      {tab === "domains" && <DomainsCard orgId={orgId} />}
      {tab === "plans" && <PlansCard canEdit={canEdit} />}
      {tab === "history" && <HistoryCard orgId={orgId} />}
      <Panel className="p-4" aria-label={SETTINGS.keysTitle}>
        <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{SETTINGS.keysTitle}<Explain id="settings.keys" about={SETTINGS.keysTitle} /></h2>
        <p className="mt-1 text-sm text-dim">{SETTINGS.keysText}</p>
        <Link to="/settings" className="mt-2 inline-block text-sm font-semibold text-accent hover:underline">{SETTINGS.keysLink}</Link>
      </Panel>
    </div>
  );
}
