/** Shapes of your own view, written from auth/portal_schemas.py (MyUsageOut). Only your own numbers; there is no way to ask for anyone else's. */
export type MySeriesPoint = { start: string; calls: number; tokens: number; cost_usd: number };
export type MyModelShare = { model: string; share_of_calls: number; share_of_cost: number };
export type MyUsage = {
  period: string;
  series: MySeriesPoint[];
  models: MyModelShare[];
  tips: string[];
  /** A coarse sentence, only when your group shows its numbers. Never an exact figure for the group. */
  group_average_band: string | null;
};
export type MyProject = { project_id: string; name: string | null; counted: boolean };
export type MyTeamAnswer = { team_id: string | null; team_name: string | null; share_usage: boolean; projects: MyProject[] };
export type NoticeSection = { heading: string; body: string[] };
export type NoticeAnswer = { version: string; sections: NoticeSection[] };
