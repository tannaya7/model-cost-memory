import { CONTACT, LegalPage } from "./LegalPage";

const P = ({ children }: { children: React.ReactNode }) => <p>{children}</p>;
const L = ({ items }: { items: string[] }) => <ul className="list-disc space-y-1 pl-5">{items.map((i) => <li key={i}>{i}</li>)}</ul>;

/** Privacy draft. Every statement here was checked against the code; see the open questions for what was not. */
export default function Privacy() {
  return (
    <LegalPage
      title="Privacy"
      updated="Draft. Last edited 6 December 2026."
      intro="This page says, in plain words, what TokenHeron keeps about you and your company, what it never keeps, and how to get it removed."
      sections={[
        { heading: "What we collect", body: (<>
          <P>Only what is needed to show you what your AI use costs.</P>
          <L items={[
            "Your account: the email address (and name) Google gives us when you sign in with Google. We never see your Google password.",
            "Usage records of your AI calls: which model, how many tokens, what it cost, when it happened, how long it took, whether it worked, and the task name your app gives the call.",
            "An optional scrambled fingerprint of the fixed instruction text your app sends (the part you wrote, not what your users type). It is a one-way code, so the text cannot be read back from it. It lets us tell that two calls are the same kind of task.",
            "Text of calls (the instruction, the question and the answer) only if the customer turns text sending on. It is off by default. When it is on, the tool tries to remove obvious personal details before sending, but that is a best effort, not a promise.",
            "Tool names used in a call. Their arguments are kept only if the project turns that on.",
            "If you add a Slack or Teams alert address, or an AI provider key for trials, we store it (see below).",
          ]} />
        </>) },
        { heading: "What we never collect or show", body: (<>
          <L items={[
            "In the company portal, nobody sees prompts or answers. Admins and owners cannot read stored text in the app.",
            "Managers and admins never see one person's usage on its own. They see totals for groups.",
            "A group's figures stay hidden until at least 5 people count toward it, and hidden for 7 days after someone joins, leaves or moves, so figures cannot be compared just before and after. A company can switch to a smaller-group mode (3 to 5 people, 14-day hold) only after everyone has accepted the new notice.",
            "Managers never see people's email addresses.",
            "We do not collect payment card details. See the Terms for how paying works.",
          ]} />
        </>) },
        { heading: "How long we keep things", body: (<>
          <L items={[
            "Stored call text and answers: 30 days by default. A project can choose a different time, never more than 90 days. After that the text is emptied; the numbers (tokens, cost, time, model, pass or fail) stay so your statistics keep working.",
            "Fingerprints of tasks that nobody has named: let go 90 days after their last call. Named tasks keep theirs.",
            "Usage numbers and account details: kept until you delete the project or your account.",
            "Sign-in session: 14 days, or until you sign out.",
          ]} />
        </>) },
        { heading: "Who can see what", body: (<>
          <P>Roles in a company are viewer, member, admin and owner, plus managers who see only their own branch of the company tree.</P>
          <L items={[
            "Only a member can read stored text of their own project in the app. Admins and owners cannot.",
            "Admins and owners manage settings, people, alerts and budgets, and see group totals.",
            "Employees see their own usage.",
            "The people who run TokenHeron can reach the database to operate the service. Who exactly, and under what rules, is an open question below.",
          ]} />
        </>) },
        { heading: "Slack and Teams alerts", body: (
          <P>A Slack or Teams webhook address works like a password, so we store it encrypted and show only the host and the last four characters. Alerts contain figures such as budget warnings, not prompt text. You can disconnect it at any time.</P>
        ) },
        { heading: "Joining by company address", body: (
          <P>A company can prove it owns an email domain. After that, people who sign in with a Google-verified address at that domain can join as employees on their own. Free-mail domains such as gmail.com are always refused. The company can switch this off at any time. Each join is recorded in the company log (role and domain only).</P>
        ) },
        { heading: "Notices", body: (
          <P>When a company changes how privacy works for its people, each person is shown a notice and their acceptance (which notice version, and when) is saved, so the company can show who has seen it.</P>
        ) },
        { heading: "The sample company", body: (
          <P>The demo and sample company use made-up data. No real person or company is in it.</P>
        ) },
        { heading: "Outside services", body: (
          <L items={[
            "Google, for sign-in.",
            "An outside AI service, only if the project turns on AI summaries or you start a trial on another model with your own provider key. Summaries send computed figures or a few sample prompts only after that opt-in.",
            "Slack or Teams, only if you connect them.",
          ]} />
        ) },
        { heading: "Where it is hosted", body: (
          <P>The service runs on one server with a cloud provider. The country and region are to be confirmed by the owner.</P>
        ) },
        { heading: "Cookies", body: (
          <P>One cookie, called mcm_session. It keeps you signed in. It is signed, not readable by scripts (httpOnly), limited to this site (SameSite Lax), marked Secure on https, and lasts 14 days. We set no advertising or tracking cookies. The app may remember your colour theme in your browser.</P>
        ) },
        { heading: "Deleting or exporting your data", body: (<>
          <P>You can delete a project in the app. That removes everything recorded under it. You can delete your account in the app too: your personal projects go with it, your seat in companies ends, and company projects stay with the company. If you are the only owner of a company, hand it over or delete it first. Totals already counted for a team stay as anonymous team totals.</P>
          <P>To ask for a copy of your data, or for help with deletion, write to {CONTACT}.</P>
        </>) },
      ]}
      questions={[
        "Hosting country, region and cloud provider are not recorded anywhere we could check. Owner to confirm.",
        "Contact address for privacy requests does not exist yet (there is no domain or email).",
        "Which laws apply (for example GDPR, India's DPDP Act, US state laws)? Is the company the data controller or processor for company projects?",
        "Does accepting a notice count as valid consent, or is it only a notice? Should access be blocked until accepted (today it is not)?",
        "Who on the operator side can reach the database, and is a processor agreement needed with the hosting and email providers?",
        "Is a data export feature offered to every user, or only on request by hand? The wording above assumes by request.",
        "The best-effort removal of personal details from sent text: is the wording strong enough, and is a list of providers needed?",
        "Backups: how long copies of deleted data stay in backups is not confirmed.",
        "Browser storage: we mention only a colour theme; a lawyer should confirm nothing else is stored in the browser.",
        "Children: no age limit has been stated.",
      ]}
    />
  );
}
