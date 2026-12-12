/** The one example of how an app starts sending its AI calls: a few terminal commands, no code to write, nothing around each call. Shown when a project is
 *  created and again in the tour. The package names are placeholders until the real name is chosen; "How to connect your app" has the full steps. */
export const FIRST_CALL_SNIPPET = `# In a terminal, in your project's folder. Each command shows what it will do and asks first.
# Python:
python -m tokenheron init
python -m tokenheron login
# Node or Cloudflare Workers:
npx tokenheron init
npx tokenheron login`;
