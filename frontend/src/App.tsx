/** The way through the app:
 *    /                 landing page (signed-in people go to their projects)
 *    /signin           sign in with Google
 *    /projects         all of your projects; none yet goes to /projects/new
 *    /projects/new     name a project, take its key, set up the recorder
 *    /p/:project/...   the project's dashboard: overview, jobs, models, activity, settings
 *    /key              open a project with its key instead of signing in
 * Old addresses (/jobs, /alerts, /runs?job=x, ...) open in the project last used. */
import { lazy, Suspense } from "react";
import { createBrowserRouter, Navigate, RouterProvider, useParams, useSearchParams } from "react-router-dom";
import { LegacyRedirect, ProjectScope, RequireUser } from "./app/project";
import { Skeleton } from "./ui/primitives";
import { projectPath } from "./shared/projectPath";

import { MotionRoot } from "./shared/motion/MotionRoot";
const Landing = lazy(() => import("./screens/Landing"));
const SignIn = lazy(() => import("./screens/SignIn"));
const Projects = lazy(() => import("./screens/Projects"));
const NewProject = lazy(() => import("./screens/NewProject"));
const Company = lazy(() => import("./screens/Company"));
const CompanyOverview = lazy(() => import("./screens/CompanyOverview"));
const CompanyTeams = lazy(() => import("./screens/CompanyTeams"));
const CompanySizing = lazy(() => import("./screens/CompanySizing"));
// The company portal (new). Screens other than Home are stubs until later steps fill them in.
const PortalFrame = lazy(() => import("./screens/portal/PortalFrame"));
const PortalHome = lazy(() => import("./screens/portal/Home"));
const PortalTree = lazy(() => import("./screens/portal/Tree"));
const PortalBreakdown = lazy(() => import("./screens/portal/Breakdown"));
const PortalAdvisor = lazy(() => import("./screens/portal/Advisor"));
const PortalModels = lazy(() => import("./screens/portal/Models"));
const PortalPeople = lazy(() => import("./screens/portal/People"));
const PortalSettings = lazy(() => import("./screens/portal/Settings"));
const PortalAlerts = lazy(() => import("./screens/portal/Alerts"));
const PortalExports = lazy(() => import("./screens/portal/Exports"));
const PortalMe = lazy(() => import("./screens/portal/Me"));
const PortalManager = lazy(() => import("./screens/portal/Manager"));
const PortalWizard = lazy(() => import("./screens/portal/Wizard"));
const DemoLanding = lazy(() => import("./screens/portal/DemoLanding"));
const Welcome = lazy(() => import("./screens/Welcome"));
const JoinCompany = lazy(() => import("./screens/JoinCompany"));
const UseKey = lazy(() => import("./screens/UseKey"));
const Overview = lazy(() => import("./screens/Overview"));
const Jobs = lazy(() => import("./screens/Jobs"));
const JobWorkspace = lazy(() => import("./screens/job/JobWorkspace"));
const Models = lazy(() => import("./screens/Models"));
const Compare = lazy(() => import("./screens/compare/Compare"));
const SmartBudget = lazy(() => import("./screens/SmartBudget"));
const McpAgents = lazy(() => import("./screens/McpAgents"));
const CostAnalysis = lazy(() => import("./screens/CostAnalysis"));
const CostPlanner = lazy(() => import("./screens/CostPlanner"));
const DataCoverage = lazy(() => import("./screens/DataCoverage"));
const Activity = lazy(() => import("./screens/Activity"));
const Settings = lazy(() => import("./screens/Settings"));
const RetestStart = lazy(() => import("./screens/Retest").then((m) => ({ default: m.RetestStart })));
const RetestRun = lazy(() => import("./screens/Retest").then((m) => ({ default: m.RetestRun })));
const Privacy = lazy(() => import("./screens/legal/Privacy"));
const Terms = lazy(() => import("./screens/legal/Terms"));
const PageNotFound = lazy(() => import("./screens/PageNotFound"));
const NotFound = lazy(() => import("./screens/Retest").then((m) => ({ default: m.NotFound })));

function Loading() {
  return (
    <div className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-4 p-8" role="status" aria-label="Loading">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-28 w-full" />
    </div>
  );
}

const page = (el: React.ReactNode) => <Suspense fallback={<Loading />}>{el}</Suspense>;

/** Inside a project, /runs?job=x opens that job's runs. */
function RunsRedirect() {
  const [params] = useSearchParams();
  const { projectRef = "" } = useParams();
  const job = params.get("job");
  const base = projectPath(projectRef);
  return <Navigate to={job ? `${base}/jobs/${encodeURIComponent(job)}?tab=runs` : `${base}/jobs`} replace />;
}

function InProject({ to }: { to: string }) {
  const { projectRef = "" } = useParams();
  return <Navigate to={`${projectPath(projectRef)}${to}`} replace />;
}

/** The pages inside the company frame. Paths are written in full so the older company pages keep their addresses. */
const portalPages = (root: string) => [
  { path: `${root}/home`, element: <PortalHome /> },
  { path: `${root}/tree`, element: <PortalTree /> },
  { path: `${root}/breakdown`, element: <PortalBreakdown /> },
  { path: `${root}/advisor`, element: <PortalAdvisor /> },
  { path: `${root}/models`, element: <PortalModels /> },
  { path: `${root}/people`, element: <PortalPeople /> },
  { path: `${root}/settings`, element: <PortalSettings /> },
  { path: `${root}/alerts`, element: <PortalAlerts /> },
  { path: `${root}/exports`, element: <PortalExports /> },
  { path: `${root}/me`, element: <PortalMe /> },
  { path: `${root}/manager`, element: <PortalManager /> },
];

const router = createBrowserRouter([
  { path: "/", element: page(<Landing />) },
  { path: "/signin", element: page(<SignIn />) },
  { path: "/key", element: page(<UseKey />) },
  { path: "/privacy", element: page(<Privacy />) },
  { path: "/terms", element: page(<Terms />) },
  {
    element: <RequireUser />,
    children: [
      { path: "/projects", element: page(<Projects />) },
      { path: "/projects/new", element: page(<NewProject />) },
      { path: "/welcome", element: page(<Welcome />) },
      { path: "/company/new", element: page(<PortalWizard />) },
      { path: "/company/:orgId", element: page(<Company />) },
      { path: "/company/:orgId/overview", element: page(<CompanyOverview />) },
      { path: "/company/:orgId/teams", element: page(<CompanyTeams />) },
      { path: "/company/:orgId/sizing", element: page(<CompanySizing />) },
      { path: "/join/:token", element: page(<JoinCompany />) },
      // The new company pages, inside their own frame (menu, phone bar, privacy line).
      { element: page(<PortalFrame />), children: portalPages("/company/:orgId") },
    ],
  },
  // The sample company: open to anyone, same pages, no sign-in.
  { path: "/demo", element: page(<DemoLanding />) },
  { path: "/demo/company/:orgId", element: <Navigate to="home" replace /> },
  { element: page(<PortalFrame />), children: portalPages("/demo/company/:orgId") },
  {
    path: "/p/:projectRef",
    element: <ProjectScope />,
    children: [
      { index: true, element: <Overview /> },
      { path: "jobs", element: <Jobs /> },
      { path: "jobs/:jobName", element: <JobWorkspace /> },
      { path: "models", element: <Models /> },
      { path: "compare", element: <Compare /> },
      { path: "budget", element: <SmartBudget /> },
      { path: "agents", element: <McpAgents /> },
      { path: "costs", element: <CostAnalysis /> },
      { path: "planner", element: <CostPlanner /> },
      { path: "coverage", element: <DataCoverage /> },
      { path: "activity", element: <Activity /> },
      { path: "settings", element: <Settings /> },
      { path: "retest", element: <RetestStart /> },
      { path: "retest/:retestId", element: <RetestRun /> },
      // Older addresses inside a project.
      { path: "runs", element: <RunsRedirect /> },
      { path: "alerts", element: <InProject to="/activity" /> },
      { path: "news", element: <InProject to="/activity?tab=news" /> },
      { path: "flow", element: <InProject to="/activity?tab=live" /> },
      { path: "spend", element: <InProject to="" /> },
      { path: "history", element: <InProject to="/jobs" /> },
      { path: "limits", element: <InProject to="/settings#limits" /> },
      { path: "*", element: <NotFound /> },
    ],
  },
  // Addresses from before projects were in the address: open them in the project last used.
  ...["/jobs", "/jobs/:jobName", "/models", "/compare", "/budget", "/agents", "/costs", "/planner", "/coverage", "/activity", "/settings", "/retest", "/retest/:retestId", "/runs"].map((path) => ({
    path,
    element: <LegacyRedirect />,
  })),
  { path: "/alerts", element: <LegacyRedirect to="/activity" /> },
  { path: "/news", element: <LegacyRedirect to="/activity?tab=news" /> },
  { path: "/flow", element: <LegacyRedirect to="/activity?tab=live" /> },
  { path: "/spend", element: <LegacyRedirect to="" /> },
  { path: "/history", element: <LegacyRedirect to="/jobs" /> },
  { path: "/limits", element: <LegacyRedirect to="/settings#limits" /> },
  { path: "/projects/:projectRef", element: <ProjectSettingsRedirect /> },
  { path: "*", element: page(<PageNotFound />) },
]);

function ProjectSettingsRedirect() {
  const { projectRef = "" } = useParams();
  return <Navigate to={projectPath(projectRef, "/settings")} replace />;
}

export default function App() {
  return (
    <>
      <MotionRoot />
      <RouterProvider router={router} />
    </>
  );
}
