/** The company portal's frame: a sidebar on desktop, a bottom bar on phones, the sample-data strip in the
 *  demo, and the privacy line under every page. Role decides which pages the menu shows. */
import { Suspense, useMemo } from "react";
import { Link, Outlet } from "react-router-dom";
import { RouteErrorBoundary } from "../../shared/components/RouteErrorBoundary";
import { ThemeToggle } from "../../ui/ThemeToggle";
import { SignOutConfirm } from "../../ui/SignOutConfirm";
import { SHARED } from "../../features/portal/copy";
import { PortalContext } from "../../features/portal/shell/context";
import { usePortalContext } from "../../features/portal/shell/usePortalContext";
import { useBadges } from "../../features/portal/shell/useBadges";
import { navFor } from "../../features/portal/shell/nav";
import { Sidebar } from "../../features/portal/shell/Sidebar";
import { BottomBar } from "../../features/portal/shell/BottomBar";
import { SampleBanner } from "../../features/portal/shell/SampleBanner";
import { PrivacyFooter } from "../../features/portal/shell/PrivacyFooter";
import { NoticeBanner } from "../../features/portal/notice/NoticeBanner";
import { LoadingPanel } from "../../features/portal/shared/StatePanels";

export default function PortalFrame() {
  const { value, ready, companies } = usePortalContext();
  const items = useMemo(() => navFor(value.role, value.base), [value.role, value.base]);
  const badges = useBadges(value.orgId, value.role);
  return (
    <PortalContext.Provider value={value}>
      <a href="#portal-main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2 focus:text-ink">{SHARED.skipToContent}</a>
      {value.demo && <SampleBanner />}
      <div className="flex min-h-screen w-full min-w-0 bg-bg text-ink">
        <Sidebar items={items} orgName={value.orgName} companies={companies} orgId={value.orgId} demo={value.demo} badges={badges} />
        <div className="flex min-w-0 flex-1 flex-col">
          {/* Phones have no sidebar: the company name, the projects link and the theme switch live up here. */}
          <div className="flex items-center justify-between gap-3 border-b border-rule px-4 py-2 md:hidden">
            <p className="min-w-0 truncate text-sm font-semibold">{value.orgName}</p>
            <div className="flex shrink-0 items-center gap-3">
              {!value.demo && <Link to="/projects" className="rounded text-[13px] font-semibold text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{SHARED.openProjects}</Link>}
              <ThemeToggle />
            </div>
          </div>
          <main id="portal-main" tabIndex={-1} className="mx-auto w-full min-w-0 max-w-6xl flex-1 px-4 pb-24 pt-5 sm:px-6 md:pb-10 md:pt-8">
            {!value.demo && (
              <div className="mb-2 flex justify-end">
                <div className="max-w-sm text-right [&_[role=group]]:text-left">
                  <SignOutConfirm />
                </div>
              </div>
            )}
            {ready && <NoticeBanner />}
            <RouteErrorBoundary>
              {ready ? (
                <Suspense fallback={<LoadingPanel />}>
                  <Outlet />
                </Suspense>
              ) : (
                <LoadingPanel />
              )}
            </RouteErrorBoundary>
            <PrivacyFooter />
          </main>
        </div>
      </div>
      <BottomBar items={items} />
    </PortalContext.Provider>
  );
}
