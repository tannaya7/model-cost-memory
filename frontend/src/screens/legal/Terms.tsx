import { CONTACT, LegalPage } from "./LegalPage";

const P = ({ children }: { children: React.ReactNode }) => <p>{children}</p>;
const L = ({ items }: { items: string[] }) => <ul className="list-disc space-y-1 pl-5">{items.map((i) => <li key={i}>{i}</li>)}</ul>;

/** Terms draft. Placeholders are marked in square brackets and listed in the open questions. */
export default function Terms() {
  return (
    <LegalPage
      title="Terms of use"
      updated="Draft. Last edited 6 December 2026."
      intro="These are the rules for using TokenHeron, in plain words. By signing in or using a project key you agree to them."
      sections={[
        { heading: "What the service does", body: (
          <P>TokenHeron records how your AI calls perform and cost, and suggests which model could do each task for less. It only analyses. It does not change, stop or reroute your AI calls on its own.</P>
        ) },
        { heading: "Estimates, not guarantees", body: (
          <P>Costs, savings, forecasts and plan advice are estimates worked out from the records you send and from price lists that can change. They can be wrong. A recommendation to use another model is a suggestion: test it before you rely on it. We do not promise any saving.</P>
        ) },
        { heading: "Accounts and keys", body: (
          <L items={[
            "You sign in with Google. Keep your account safe and tell us if someone else uses it.",
            "A project key lets your app send records. Treat it like a password. Anyone who has it can send records to that project. You can replace a key at any time and the old one stops working at once.",
            "You are responsible for what happens under your account and your keys.",
          ]} />
        ) },
        { heading: "Acceptable use", body: (
          <L items={[
            "Do not break the law or use the service to harm others.",
            "Do not try to get into other people's projects or data, or to get around the limits and privacy protections (for example, trying to work out one person's usage from group figures).",
            "Do not overload the service or send records you have no right to send.",
            "Only send personal data of others if you have the right to, and keep text sending off unless you need it.",
          ]} />
        ) },
        { heading: "Your data", body: (
          <P>Your records stay yours. You allow us to store and process them only to run the service for you. How we handle them is in the Privacy page.</P>
        ) },
        { heading: "Plans and payment", body: (
          <P>A project is on the Free plan or the Pro plan. To get Pro, you ask for it in the app and pay the service owner outside the app. The owner then switches your project to Pro and you see a notice. There is no card checkout in the app. Terms of payment, refunds and tax are [to be added by the owner].</P>
        ) },
        { heading: "Ending use", body: (
          <P>You can delete your project or account in the app at any time. We may suspend access that breaks these terms. To ask us for anything about these terms, write to {CONTACT}.</P>
        ) },
        { heading: "No warranty", body: (
          <P>The service is provided as it is and as available, with no promise that it will always work, be free of mistakes or be available without breaks. [Exact wording to be written by a lawyer.]</P>
        ) },
        { heading: "Liability", body: (
          <P>[Limit of liability to be written by a lawyer.]</P>
        ) },
        { heading: "Governing law", body: (
          <P>[Governing law and place for disputes to be chosen by the owner and a lawyer.]</P>
        ) },
        { heading: "Changes", body: (
          <P>We may change these terms. We will update this page and, for important changes, tell signed-in people in the app. [How and how far ahead to be confirmed.]</P>
        ) },
      ]}
      questions={[
        "Who is the legal entity offering the service (name, address, registration)? Not stated anywhere yet.",
        "Governing law, courts and dispute process are placeholders.",
        "Limit of liability and warranty disclaimer are placeholders for the lawyer's wording.",
        "Payment terms, refunds, tax and invoices for Pro (paid outside the app, switched on by the owner) are not written.",
        "Does a company admin accepting these terms bind the whole company and its employees?",
        "Is there a minimum age for using the service?",
        "Notice period and method for changing terms.",
        "Contact address does not exist yet (no domain or email).",
        "Does using the free sample or demo need separate terms?",
        "Is the 'Estimates, not guarantees' wording enough for the savings and plan-advice figures, given they are shown as money amounts?",
      ]}
    />
  );
}
