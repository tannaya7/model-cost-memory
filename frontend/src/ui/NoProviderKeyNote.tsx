import { MissingData } from "./MissingData";

/** Shown wherever a trial is offered but no model API key is saved yet. One wording for every page. */
export function NoProviderKeyNote() {
  return <MissingData what="No model API key" why="Trials need your own model API key." how="Add one in Settings, Provider key. Flat-plan logins cannot be re-run from here." testId="no-provider-key" />;
}
