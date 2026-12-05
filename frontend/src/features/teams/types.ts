/** Team types come from the generated contract (contract/openapi.json). */
import type { components } from "../../shared/api/generated";

type S = components["schemas"];
export type TeamLimit = S["TeamLimitOut"];
export type LimitMeasure = TeamLimit["measure"];
export type Team = S["TeamOut"];
export type LimitInput = S["TeamLimitIn"];
export type LimitsBody = S["TeamLimitsPut"];
export type TeamUsageRow = S["TeamUsageRow"];
export type WindowState = TeamUsageRow["session"]["state"];
export type TeamUsage = S["TeamUsageOut"];
export type Sizing = S["SizingOut"];
export type DepartureSpace = S["DepartureIn"]["space"];
export type Departure = S["DepartureOut"];
export type MyTeam = S["MyTeamOut"];
export type MemberTeam = { team_id?: string | null; team_name?: string | null };
