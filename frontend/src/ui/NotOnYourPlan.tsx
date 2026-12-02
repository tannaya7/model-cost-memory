import { Link } from "react-router-dom";
import { useP } from "../app/project";
import { MissingData } from "./MissingData";

/** A feature the project's plan does not include. Says what it is, what is missing, and links to how to ask for it. Nothing is paid in the app. */
export function NotOnYourPlan({ what, why, how, missing }: { what: string; why: string; how?: string; missing?: string[] }) {
  const p = useP();
  return (
    <MissingData what={what} why={why} how={how} testId="not-on-your-plan">
      {missing && missing.length > 0 && (
        <div>
          <p className="font-semibold text-ink">You are missing:</p>
          <ul className="ml-5 list-disc">
            {missing.map((m) => <li key={m}>{m}</li>)}
          </ul>
        </div>
      )}
      <p><Link className="font-semibold text-accent-ink hover:underline" to={p("/settings#upgrade")}>How to get Pro</Link></p>
    </MissingData>
  );
}
