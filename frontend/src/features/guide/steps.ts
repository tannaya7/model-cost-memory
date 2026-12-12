/** The first-visit tour, as plain data: what each step says and which real part of the app it points at.
 * A step with no `target` is shown as a centred card. Every other step points at an element marked
 * `data-tour="<target>"` (the sidebar and the phone's bottom bar both carry the marks). */

export interface TourStep {
  id: string;
  title: string;
  /** One or two short sentences about what the page is for. */
  body: string;
  /** What the person will see there once calls arrive. The screens are empty now. */
  later: string;
  target?: string;
  /** Shown with the exact line of code. */
  code?: boolean;
}

export const TOUR_STEPS: readonly TourStep[] = [
  {
    id: "first-call",
    title: "Send your first call",
    body: "Your project is ready, but your app has not sent anything yet. Install the package, then run its set-up command in your project's folder: it shows what it will change, asks first, and every AI call is recorded. You write no code. Save your address and key with the login command; the key is typed hidden and is under API keys in Settings.",
    later: "Once a call arrives, everything on the next pages starts to fill in.",
    code: true,
  },
  {
    id: "overview",
    title: "Overview",
    body: "This is your home page. It shows what your app spends on AI and how often the answers are correct.",
    later: "Once calls arrive, you will see your spending and your correct-answer rate here.",
    target: "overview",
  },
  {
    id: "tasks",
    title: "AI tasks",
    body: "An AI task is one kind of work your code asks an AI to do, such as reading invoices. New calls arrive in groups; you name each group once and it becomes an AI task.",
    later: "Once calls arrive, each task is listed here with its own cost and results.",
    target: "tasks",
  },
  {
    id: "models",
    title: "Models",
    body: "The AI models you use, what each costs per million tokens, which ones are being retired, and where each price comes from.",
    later: "Once calls arrive, the models you run are marked 'you use it'.",
    target: "models",
  },
  {
    id: "compare",
    title: "Smart compare",
    body: "Here you can see which AI model costs the least and still gives answers that are good enough.",
    later: "Once enough of your answers are checked, we show how each model did on your own work.",
    target: "compare",
  },
  {
    id: "budget",
    title: "Smart budget",
    body: "Where this month is heading, with a spending limit that only warns and never stops your app. You can also try what happens if other people use your key.",
    later: "Once calls arrive, you see this month's spending and a forecast.",
    target: "budget",
  },
  {
    id: "activity",
    title: "Activity and alerts",
    body: "This page shows warnings, such as answers getting worse or a model being retired. A red dot appears when something needs you.",
    later: "Once calls arrive, you will see them here as they come in.",
    target: "activity",
  },
  {
    id: "agents",
    title: "MCP and agents",
    body: "If your app uses agents or tool servers, this shows which ones use the most tokens and points out a call that keeps repeating. It only reads your records and never changes anything.",
    later: "Fills in when your calls include agent or tool details.",
    target: "agents",
  },
  {
    id: "costs",
    title: "Cost analysis",
    body: "How your spending was worked out, where your tokens went, your biggest single calls, and how fast your AI answers. You can download your calls as a file.",
    later: "Once calls arrive, the biggest calls and the answer times appear here.",
    target: "costs",
  },
  {
    id: "planner",
    title: "Cost planner",
    body: "A calculator: type how much traffic you expect and see what a task might cost. Nothing is sent anywhere and nothing changes.",
    later: "Pick one of your tasks once it has calls.",
    target: "planner",
  },
  {
    id: "coverage",
    title: "Data coverage",
    body: "How complete the calls we received are, so you know how far to trust the totals and the advice.",
    later: "Once calls arrive, you see how many have a cost and a right-or-wrong check.",
    target: "coverage",
  },
  {
    id: "trials",
    title: "Model trials",
    body: "Test a cheaper model before you switch: we replay some of your past prompts on it, within a spending cap you set. It needs your own provider key, and we only suggest it when it would help.",
    later: "Nothing runs until you start a trial.",
    target: "trials",
  },
  {
    id: "settings",
    title: "Settings",
    body: "Set your limits here and we warn you before you reach them. We never stop your app. You can also change your alerts and keys.",
    later: "Nothing is watched until you set a limit.",
    target: "settings",
  },
];

export interface GuideFlags {
  tour_seen?: boolean;
  first_results_seen?: boolean;
  welcome_seen?: boolean;
}

/** The tour opens by itself once: for a signed-in owner, on a project with no calls yet, who has not seen it. */
export function shouldAutoStartTour(a: { flagsLoaded: boolean; flags: GuideFlags; owned: boolean; dataLoaded: boolean; totalRuns: number }): boolean {
  return a.owned && a.flagsLoaded && a.dataLoaded && !a.flags.tour_seen && a.totalRuns === 0;
}

/** What "next", "back" and "skip" do. `null` means the tour is over. */
export function nextStep(at: number, dir: 1 | -1, count: number = TOUR_STEPS.length): number | null {
  const to = at + dir;
  if (to < 0) return 0;
  return to >= count ? null : to;
}
