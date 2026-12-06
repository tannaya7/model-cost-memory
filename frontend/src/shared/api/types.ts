import type { components } from "./generated";

export type Job = components["schemas"]["JobOut"];
export type TaskProfile = components["schemas"]["TaskProfileOut"];
export type TaskSummary = components["schemas"]["TaskSummaryOut"];
export type JobCreate = components["schemas"]["JobCreate"];
export type Run = components["schemas"]["RunOut"];
export type RunDetail = components["schemas"]["RunDetail"];
export type RunPage = components["schemas"]["RunPage"];
export type LabelCreate = components["schemas"]["LabelCreate"];
export type CheckKind = components["schemas"]["JobCreate"]["check_kind"];

export type Model = components["schemas"]["ModelOut"];
export type ModelPage = components["schemas"]["ModelPage"];
export type ModelStatus = components["schemas"]["ModelOut"]["status"];

export type Verdict = components["schemas"]["RecommendationOut"]["verdict"];
export type Recommendation = components["schemas"]["RecommendationOut"];
export type ModelEvidence = components["schemas"]["ModelEvidenceOut"];
export type ModelEvidenceStatus = ModelEvidence["status"];
export type FailingRun = components["schemas"]["FailingRunOut"];
export type SpendInsight = components["schemas"]["SpendOut"];
export type Forecast = components["schemas"]["ForecastOut"];
export type History = components["schemas"]["HistoryOut"];
export type HistoryEntry = components["schemas"]["HistoryEntryOut"];
export type Alert = components["schemas"]["AlertOut"];
export type RegressionAlert = Alert;
export type RetestStatus = components["schemas"]["RetestOut"];
export type RetestExecutionStatus = RetestStatus["status"];
export type RetestCreateInput = components["schemas"]["RetestCreate"];
export type RetestLimits = components["schemas"]["RetestLimits"];
export type ProviderKeyInput = components["schemas"]["ProviderKeyIn"];
export type ProviderKey = components["schemas"]["ProviderKeyOut"];


export type User = components["schemas"]["UserOut"];
export type AuthConfig = components["schemas"]["AuthConfig"];
export type Project = components["schemas"]["ProjectOut"];
export type News = components["schemas"]["NewsOut"];
export type DayPoint = components["schemas"]["DayPointOut"];
export type NewsItem = components["schemas"]["NewsItemOut"];
export type NewsRefresh = components["schemas"]["NewsRefreshOut"];
export type ProjectCreateInput = components["schemas"]["ProjectCreate"];
export type ProjectCreateResult = components["schemas"]["ProjectCreated"];
export type ProjectPatchInput = components["schemas"]["ProjectPatch"];
export type ProjectKeyResult = components["schemas"]["ProjectKey"];
export type JobInsights = components["schemas"]["JobInsightsOut"];
// TODO: replace with generated type after contract regeneration (the generator now gives this name a long prefix because the company portal has a BreakdownOut too).
export type Breakdown = components["schemas"]["agent_memory__schemas__BreakdownOut"];

export type UsageLimit = components["schemas"]["UsageLimitOut"];
export type UsageLimitInput = components["schemas"]["UsageLimitIn"];
export type LimitSuggestion = components["schemas"]["LimitSuggestionOut"];
export type LimitState = UsageLimit["state"];

export type Workspace = components["schemas"]["WorkspaceOut"];
export type CompanyRole = Workspace["role"];
export type Member = components["schemas"]["MemberOut"];
export type Invite = components["schemas"]["InviteOut"];
export type InviteCreated = components["schemas"]["InviteCreated"];
export type CompanyEvent = components["schemas"]["EventOut"];
export type PermissionRow = { permission: string; means: string; roles: CompanyRole[] };
export type PermissionMatrix = { roles: CompanyRole[]; project: PermissionRow[]; company: PermissionRow[] };
export type CompanyOverview = components["schemas"]["CompanyOverviewOut"];
export type CompanyNotice = components["schemas"]["CompanyNoticeOut"];
export type YouInCompany = components["schemas"]["YouInCompany"];
export type RollupResult = components["schemas"]["RollupOut"];
export type RetestPreview = components["schemas"]["RetestPreviewOut"];
export type RetestPreviewInput = components["schemas"]["RetestPreviewRequest"];
