/** Every word on the landing page. Plain, everyday words. Every number here is made up for the page and says so. */

export const HERO = {
  brand: "TokenHeron",
  kicker: "Cost-and-quality memory for AI",
  lines: ["Stand still.", "Watch the river.", "Strike when it’s"] as const,
  underlined: "worth it.",
  lede: "A heron waits in the water and watches. It moves only when something is worth the effort.",
  ledeBold: "TokenHeron does the same with your AI bill.",
  ledeEnd: "It remembers what every AI call cost and how well it did, then tells you when a cheaper model would do the work just as well.",
  cta: "Try the sample company",
  signIn: "Sign in",
  cue: "Follow the river down. Seven short stops.",
};

export const NAV = { sample: "Sample company", signIn: "Sign in", openProjects: "Open your projects", home: "TokenHeron, back to top", skip: "Skip to the story" };

export const CAPS = {
  calls: "Each droplet: one AI call",
  groups: "Each ring: calls of one kind",
  tasks: "Each block: a named task",
  savings: "Each red ring: money kept",
} as const;
export type Mode = keyof typeof CAPS;

export const RAIL = { sealed: "words sealed", tipSample: "(sample)" };

export const TICKER_LABEL = "SAMPLE";
export const TICKER_ARIA = "Sample AI calls, made up for this page";
/** provider, model, tokens, cost */
export const TICKER: ReadonlyArray<readonly [string, string, string, string]> = [
  ["openai", "gpt-4o-mini", "1,204", "0.0004"],
  ["anthropic", "claude-sonnet", "3,880", "0.0231"],
  ["google", "gemini-flash", "910", "0.0003"],
  ["openai", "gpt-4o", "2,611", "0.0187"],
  ["anthropic", "claude-haiku", "640", "0.0006"],
  ["google", "gemini-pro", "5,102", "0.0214"],
  ["anthropic", "claude-sonnet", "1,930", "0.0118"],
  ["openai", "gpt-4o-mini", "822", "0.0003"],
];

export const CONNECT = {
  rule: "Stop 01 / Connect",
  title: ["One line. Then the ", "river", " starts."] as const,
  lede: "Install the small package. Add one line when your app starts. That’s it, no code around each call. From then on, every call to OpenAI, Claude or Gemini, from your apps, agents and tools, shows up as a droplet in the river. Each one carries its model, its size and its cost.",
  ledeBold: "Look left and try hovering a droplet.",
  codeLabel: "Three lines: install the package, add one line at the very top of your first file, or start your app through the package instead.",
  // Same wording as the connect guide in the app (features/jobs/snippets/package.ts). The package is a beta and is not published yet.
  codeInstall: "# 1. install (the beta file you were given; not on the public package sites yet)",
  codeInstallCmd: "pip install tokenheron-0.0.1b1-py3-none-any.whl",
  codeOnce: "# 2. at the very top of the first file your app runs",
  codeLine1: "import tokenheron",
  codeLine2: "tokenheron.instrument()",
  codeOr: "# or, with no code change at all:  python -m tokenheron run app.py",
  fig: "Fig. 1: one call, as TokenHeron sees it",
  sample: "Sample",
  tabs: [
    ["sees", "What the heron sees"],
    ["never", "What you never see"],
  ] as const,
  tabsLabel: "Choose what to look at",
  slipRows: [
    ["Tool", "Support helper"],
    ["Model", "claude-sonnet"],
    ["Size", "3,880 tokens"],
    ["Cost", "$0.0231"],
    ["Fingerprint of the fixed instructions", "a91f…c3"],
  ] as const,
  sealed: "sealed",
  words: "Your users’ words",
  quote: "“Hi, my order 4821 has not arrived and I would like a refund, please.”",
  stamp: "Never read. Never kept.",
  noteSees: "It keeps the model, the size, the cost and a scrambled fingerprint of your fixed instructions. That is enough to tell calls apart, and useless to read.",
  noteNever: "Your users’ words stay with you. TokenHeron never reads them and never keeps them.",
};

export const GATHER = {
  rule: "Stop 02 / Gather",
  title: ["Calls that look alike ", "swim together."] as const,
  lede1: "New calls land in ",
  ledeBold: "New groups of AI calls",
  lede2: ". You name each group once, like “Support replies” or “Weekly report”. From then on, new calls find their group on their own, and each group becomes a task you can follow.",
  fig: "Fig. 2: 36 calls, sorted into three groups",
  svgLabel: "Thirty-six dots scatter, then gather into three named groups: Support replies, Weekly report and Summaries.",
  chipNew: "New",
  newText: "Three groups waiting for a name.",
  chipThen: "Then",
  thenText: "Named once. Sorted forever.",
  unnamed: "Unnamed group",
  groups: [
    [130, 150, "Support replies", 14],
    [360, 150, "Weekly report", 9],
    [590, 150, "Summaries", 13],
  ] as ReadonlyArray<readonly [number, number, string, number]>,
  callsSuffix: "calls this week, sample",
};

export const WATCH = {
  rule: "Stop 03 / Watch & strike",
  title: ["It remembers what each task costs, and ", "how well it did."] as const,
  lede: "Every task gets a price tag and a quality score. The heron waits and watches. When a cheaper model does the same work just as well,",
  ledeBold: "it strikes.",
  ledeEnd: "It only says so when it is 99% sure, and it keeps your safety checks in place.",
  fig: "Fig. 3: what each task costs a month, and how well it does",
  caption: "Sample tasks with monthly cost and quality score",
  head: ["Task", "Cost a month", "Quality"] as const,
  rows: [
    ["Support replies", 85, "$1,420", 92, false],
    ["Weekly report", 19, "$310", 96, false],
    ["Summaries", 52, "$860", 94, true],
  ] as ReadonlyArray<readonly [string, number, string, number, boolean]>,
  strikeKicker: "The heron strikes",
  strikeTitle: "Switch Summaries to a cheaper model",
  strikeBig: "about $212 a month",
  strikeText: "A cheaper model scored the same quality on Summaries. Same work, smaller bill.",
  chips: ["Estimate", "99% sure", "Safety checks kept"] as const,
  caught: "A catch. Not a guess, not a rule of thumb: a saving the heron watched long enough to trust.",
};

export const HEADSUP = {
  rule: "Stop 04 / Heads-up",
  title: ["A tap on the shoulder, ", "before the bill."] as const,
  lede: "A sudden jump in spending. A limit you are about to hit. A plan that is too big, or too small. TokenHeron tells you in the app, and in Slack or Teams.",
  fig: "Fig. 4: one day of spending, with a spike",
  svgLabel: "A line of daily spend that stays flat, then jumps sharply on Tuesday at 14:10.",
  peak: "Tue 14:10 · 3x its usual",
  days: ["Mon", "Tue", "Wed", "Thu"] as const,
  items: [
    ["Spend spike", true, "Support replies cost 3x its usual since 14:10."],
    ["Limit near", false, "You have used 91% of this month’s limit, with 6 days left."],
    ["Plan fit", false, "You use 38% of what you pay for. A smaller plan would do."],
  ] as ReadonlyArray<readonly [string, boolean, string]>,
  slackLabel: "A sample alert message, as it would appear in Slack or Teams",
  slackChannel: "#ai-costs",
  slackKind: "Slack or Teams",
  slackTime: "2:10 PM",
  slackBefore: "Spend spike: ",
  slackBold: "Support replies",
  slackAfter: " is at 3x its usual. (sample)",
};

export type PlanKey = "tight" | "fits" | "loose";
export const PLAN = {
  rule: "Stop 05 / Subscriptions",
  title: ["On a flat plan? It ", "learns your week."] as const,
  lede: "Pay a flat fee for a Claude or ChatGPT plan, and there is no bill per call. So TokenHeron learns how much of your weekly allowance you really use, and tells you if your plan fits. Try the three kinds of week.",
  fig: "Fig. 5: use each day, against your daily allowance",
  segLabel: "Pick a sample week",
  weeks: [
    ["tight", "Busy week"],
    ["fits", "Normal week"],
    ["loose", "Quiet week"],
  ] as const,
  allowance: "Allowance",
  days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const,
  data: {
    tight: { use: [70, 95, 120, 140, 140, 60, 40], head: "Busy week: you ran out on Wednesday and waited.", sub: "The heron says a bigger plan would fit you." },
    fits: { use: [55, 70, 60, 85, 75, 30, 22], head: "Your plan fits.", sub: "You used about 62% of this week’s allowance with 3 days left." },
    loose: { use: [12, 22, 16, 24, 18, 6, 5], head: "You use about a fifth of it.", sub: "A smaller plan would do, and cost less." },
  } as Record<PlanKey, { use: number[]; head: string; sub: string }>,
};

export type ViewKey = "adm" | "mgr" | "emp";
export const COMPANY = {
  rule: "Stop 06 / Companies",
  title: ["A whole company, ", "without watching any one person."] as const,
  lede: "See teams inside teams on one map. Managers see their own branch. Employees see their own use. And any group smaller than 5 people stays in the fog, so nobody can be singled out.",
  ledeBold: "Switch who is looking.",
  fig: "Fig. 6: a sample company, and who sees what",
  viewLabel: "Choose who is looking",
  views: [
    ["adm", "Company admin"],
    ["mgr", "Manager of Support"],
    ["emp", "Employee in Tier 1"],
  ] as const,
  svgLabel: "A company tree. Acme has Support, Data and Sales. Support has Tier 1, Tier 2 and Escalations. Data has Models and Analytics. Sales has a field team. Groups under 5 people are hidden in fog.",
  hidden: "hidden, under 5",
  notes: {
    adm: "The admin sees every team that has 5 or more people. Groups under 5 stay in the fog.",
    mgr: "The manager of Support sees only the Support branch. Other teams fade out. Escalations has 3 people, so it stays hidden.",
    emp: "An employee sees only their own use, never anyone else’s.",
  } as Record<ViewKey, string>,
  facts: [
    ["Managers", "See only their own branch.", false],
    ["Employees", "See only their own use.", false],
    ["Small groups", "Under 5 people are hidden. Nobody can be singled out.", false],
    ["Never", "No prompts. No per-person numbers for managers.", true],
    ["Plan advisor", "Tells you which plan each team needs. (sample: Support, Team plan)", false],
    ["Joining", "People join with their company email address.", false],
  ] as ReadonlyArray<readonly [string, string, boolean]>,
};

export const LEDGER = {
  rule: "Stop 07 / The ledger",
  title: ["What you spend. ", "What you could save."] as const,
  lede: "The river ends in a calm page. No charts to decode. One honest list of what you spend, and what the heron has found.",
  rows: [
    ["You spend this month", "$3,480"],
    ["Switch Summaries to a cheaper model", "$212"],
    ["Move Support replies to a cheaper model", "$540"],
    ["Drop a plan that is too big", "$374"],
  ] as const,
  totalLabel: "You could save",
  totalSub: "a month, sample numbers",
  total: 1126,
  est: "Estimate",
};

export const FOOT = {
  privacy: "Privacy",
  terms: "Terms",
  signIn: "Sign in",
  liveDemo: "Live demo",
  animOn: "Animations: on",
  animOff: "Animations: off",
  small: "Every number on this page is made up, for illustration. Real numbers come from your own calls. Savings are always an estimate.",
};

export const THEME_LABEL = "Switch between light and dark";
