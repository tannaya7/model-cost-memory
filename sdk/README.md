# Recorders for apps that use TokenHeron

Small, separate recorders so a customer's app never has to install the whole server. **Nothing here is published**, and both are
marked private so they cannot be uploaded by accident. The public names and the licence are the owner's decisions.

| Folder | What | Install size |
|---|---|---|
| `python/` | The product's own Python recorder, copied out by `scripts/build_recorder_package.py` (plain files, one dependency: `httpx`). Do not edit by hand. | tiny |
| `js/` | A JavaScript/TypeScript recorder for Node 18+, no dependencies. Written by hand, tested against the Python reader. | tiny |
| `fixtures/fingerprint_cases.json` | Instruction texts and the normalised text and SHA-256 both recorders must produce. Python and JavaScript read the same file. | |
| `fixtures/usage_cases.json` | Provider usage blocks and what the Python reader makes of them. Both recorders must agree. Written by `scripts/build_usage_fixtures.py`. | |

What a customer is shown today does not depend on these: the Connect guide gives a developer a short copy-paste function (Python,
JavaScript) or a plain web request (any language). Those need nothing installed. These packages are the next step once the owner
picks a public name and licence.

## Zero-code recording

Install the package, then run the setup commands: `npx tokenheron join <code>` (join your company), `add-to-app`, `login`, `check` and `undo` (or `python -m tokenheron join|add-to-app|login|check|undo`),
and `tokenheron connect claude-code|gemini-cli` for those coding tools. No hand-written code, no per-call code, no task name typed by hand.
`connect codex` is a preview: Codex events are received but skipped. ChatGPT and other chat websites are not captured. The packages are
named `tokenheron` on both npm and PyPI and are MIT licensed. Until they are published, install from the files: `npm install ./tokenheron-0.0.1-beta.1.tgz`
(made with `npm pack` in `sdk/js`) and `pip install tokenheron-0.0.1b1-py3-none-any.whl` (built from `sdk/python`).

```python
# Python (3.9+)
import tokenheron
tokenheron.instrument()                       # patches openai, anthropic, google-genai when they are imported
# or with no code change:   python -m tokenheron run app.py
# optional explicit label:  with tokenheron.task("read-invoices"): ...      @tokenheron.task("read-invoices")
```

```js
// Node 18+  (ESM)
import { instrument, task } from "tokenheron/auto";
await instrument();                    // openai, @anthropic-ai/sdk, @google/genai, @google/generative-ai if installed
// or with no code change:   node --import tokenheron/register app.js
// optional explicit label:  await task("read-invoices", () => doTheWork())

// Cloudflare Workers (no process.env, no fs; settings come from the Worker's env bindings)
import { instrument } from "tokenheron/edge";
const heron = instrument(env, ctx, { sdks: [OpenAI] });   // or: const client = heron.wrap(new OpenAI(...))
```

**Settings**, first one that sets a value wins: arguments, then environment (`TOKENHERON_API_URL`, `TOKENHERON_API_KEY`, `TOKENHERON_SEND_TEXT`,
`TOKENHERON_NORMALISE`), then `./.tokenheron/config`, then `~/.tokenheron/config` (KEY=value lines). Workers read the same four names from `env`. No API
key: nothing is patched, nothing is sent, one log line.

**What is sent per call** to `POST /v1/runs`: model, usage, latency, a `group_key` (SHA-256 of the developer's fixed instruction text
after normalisation, see `fixtures/fingerprint_cases.json`) and a `call_site` (relative file and function, no line number). A call with
no instruction text is grouped by its call site. `job` is sent only when you wrap the call in `task("name")` (the name must already exist
in the dashboard, otherwise the server answers 404), never guessed.

**Privacy defaults.** The end user's text is not sent: `prompt` is the placeholder `[instruction fingerprint only]` and `output` is
`[withheld]`. With `TOKENHERON_SEND_TEXT=true` the user text and the answer are sent after redaction (emails, secret-looking tokens, long digit
runs masked, 4,000 characters at most). The recorder only observes: the app gets the original result, stream or error back, and a failing
sender, bad response or network outage never reaches the app.

**Limits.**
- Streaming: Anthropic and Gemini report usage at the end of the stream; OpenAI only if the app asked for it (`stream_options.include_usage`).
  A stream without usage is sent with `usage_shape: "none"` and an estimate of 4 characters per token. Streams are wrapped (Python: a proxy
  object that delegates everything; JavaScript: the same object with its iteration observed).
- Bundlers (esbuild, wrangler, webpack) inline the SDK, so it cannot be patched from outside: use `instrument(env, ctx, { sdks })` or `wrap(client)`.
- JavaScript: the SDKs are found by importing them from this package's location; if the app resolves a different copy of the SDK, call `wrap(client)`.
  Calls the app makes with `.asResponse()` / `.withResponse()` are not recorded (they are not read, so nothing breaks).
- The manual `RunRecorder` suppresses the automatic record inside its `with` block (Python). The JavaScript manual recorder does not, so use one or the other.
- Workers: `task()` needs AsyncLocalStorage, so use `heron.wrap(client, { job: "name" })` there. Call `instrument(env, ctx)` at the top of each request.
- Not verified against the real provider SDKs in this repository (no network, SDKs not installed): the method names and stream shapes are
  taken from their documented types and tested with fakes. Run one real call per provider before relying on it.
- Fingerprints are pseudonymised data, not anonymous: the server re-keys them per project.

## Raw HTTP capture (apps that call a provider without an SDK)

Some apps (a Cloudflare Worker, a small script) call Gemini, OpenAI or Anthropic with a plain `fetch` / `httpx` / `requests` request and no
SDK, so the SDK patches above never see the call. Raw capture watches those calls too. It is opt-in, and it only observes: the original
call is made first with the arguments as given, the app gets the original response (or its original error) back, and the reply is read
from a **copy** (`response.clone()` in JavaScript) after the fact, so the app's own read of the body is never affected and no latency is
added. Nothing in it throws into the app. Names are placeholders; nothing is published.

```js
// Cloudflare Workers: wrap globalThis.fetch once (idempotent) ...
import { instrument } from "tokenheron/edge";
const heron = instrument(env, ctx, { fetch: true });          // the copy is read inside ctx.waitUntil
// ... or wrap only the fetch your code injects (e.g. `fetchImpl = fetch` as a parameter), with an explicit job label:
const geminiFetch = heron.wrapFetch(fetchImpl, { job: "weather plan" });
// tests can undo the global patch:  import { restoreFetch } from "tokenheron/edge"; restoreFetch();

// Node 18+
import { instrument, wrapFetch, task } from "tokenheron/auto";
await instrument({ fetch: true });                          // or set TOKENHERON_CAPTURE_FETCH=true (also works with --import tokenheron/register)
const myFetch = wrapFetch(fetch);                           // wrap one function instead of the global
```

```python
# Python: httpx (Client and AsyncClient) and requests (Session)
import tokenheron
tokenheron.instrument(http=True)                                   # or set TOKENHERON_CAPTURE_HTTP=true / python -m tokenheron run app.py
```

Recognised calls (POST only, everything else passes straight through untouched): `generativelanguage.googleapis.com`
`/models/<model>:generateContent` and `:streamGenerateContent`; `api.openai.com` `/v1/chat/completions` and `/v1/responses`;
`api.anthropic.com` `/v1/messages`. The payload is the same as the SDK path: model (from the URL for Gemini, from the body otherwise),
`model_version` from the reply, `group_key` from the fixed instruction text (Gemini `systemInstruction`, OpenAI `system`/`developer`
messages and `instructions`, Anthropic `system`) through the same fingerprint code, `call_site`, usage (Gemini: input = `promptTokenCount`,
cache read = `cachedContentTokenCount`, output = candidates + thoughts), `job` only from `task()` / `wrapFetch(..., { job })`. Failed
replies (non-2xx) record nothing. Same privacy defaults: placeholders unless `TOKENHERON_SEND_TEXT=true`.

**Limits.**
- A request body that is a stream, FormData or Blob is not read: the call is still recorded, but grouped by call site instead of
  by instruction text. Only string, ArrayBuffer and `Request` bodies are read.
- Streams (Gemini `streamGenerateContent`, OpenAI/Anthropic `stream: true`) are read from the copy to the end, line by line, and only the usage is
  kept (at most about 1 MB is held for one line, 4 MB for a non-event-stream reply). A stream the app abandons early records nothing in Python and
  records what the copy delivered in JavaScript. OpenAI streams without `include_usage` are sent with `usage_shape: "none"` and an estimate.
- Python `requests` replies read with `stream=True` are not recorded (httpx streams are).
- The patch changes `globalThis.fetch` at the time `instrument` runs. Code that captured `fetch` earlier (a bundler that inlined it, a
  module-level `const f = fetch`) keeps the original: wrap that function with `wrapFetch` instead. Code that resolves `fetch` at call time (default
  parameters, plain `fetch(...)`) is covered.
- One call is recorded once. With both the SDK patches and raw capture on, the OpenAI and Anthropic SDKs call fetch/httpx inside: on Node and in
  Python the SDK wrapper marks its own context (AsyncLocalStorage / a context variable) and raw capture skips calls made inside it, retries
  included. On Workers there is no AsyncLocalStorage, so a counter of pending SDK calls is used instead: while one is pending, a raw
  call to a provider host that starts at the same moment is not recorded (an under-count, never a double). On Workers `instrument` also keeps the
  most recent request's `ctx`, so concurrent requests in one isolate share it (the background read is still handed to a live `waitUntil`).
- Calls that fail before a reply (network error) record nothing. Providers behind another host or a proxy URL are not recognised.
- Fakes only so far: not run against the real endpoints.

## The optional feature label

**Optional: name the feature.** Pass `feature="support_summary"` (Python) or `feature: "support_summary"` (JavaScript) with a call and the
Cost analysis page shows what each of your features cost. It is entirely optional, and you choose whether to add it: TokenHeron
never changes your code. The label is your own word. It is not verified, it is not an identity, and it is not an invoice-grade chargeback
record. Letters, digits, spaces and `. _ -` only, at most 100 characters; anything else is turned into an underscore. Calls without a label
are shown as "Unlabelled". Nothing is ever guessed from your prompts to fill it in.

## Checks

```
python scripts/build_recorder_package.py --check      # sdk/python is up to date with the real recorder
python scripts/build_usage_fixtures.py --check        # the shared cases are up to date
(cd sdk/python && PYTHONPATH=src python -m pytest tests)   # the recorder's own tests, run against the small package
(cd sdk/js && node --test)                            # the JavaScript tests, including both parity cases files
.venv/Scripts/python -m pytest tests/test_autocapture.py tests/test_sdk_packages.py -q   # the auto-capture tests (also copied into sdk/python/tests)
```

`tests/test_sdk_packages.py` runs all four as part of the normal test suite. No test makes a network call.

## What is not covered
- The Python package has not been built into a wheel or uploaded anywhere: that needs the build tools and a name.
- The JavaScript recorder does not send tool calls or raw usage blocks (the Python one does).
- There is no recorder for other languages: they use the plain web request.
