import { MissingData } from "./MissingData";

/** Why money columns, budgets and cost widgets are not shown for a flat-fee plan. */
export function FlatPlanNote() {
  return (
    <MissingData
      what="No per-token bill"
      why="Your plan charges a flat fee, so we only know token use and list price."
      how="To see real dollars, enter your monthly fee in Settings, Billing. To see exact per-call cost, use a pay-per-token API key."
      testId="flat-plan-note"
    />
  );
}
