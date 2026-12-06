# tokenheron

Sends a copy of each AI call to a TokenHeron dashboard, so you can see what your calls cost and whether a cheaper model would have been
good enough. It never raises into your app and never waits for the network.

```
pip install tokenheron
```

**One startup line, or none:**

```python
import tokenheron
tokenheron.instrument()     # patches openai, anthropic and google-genai when they are imported
```

```
python -m tokenheron run app.py
```

Or let the package add the two lines for you, after it shows the change and asks (nothing is edited without your yes; `--look-only` only
shows it, `undo` puts the file back): `python -m tokenheron add-to-app`. Save your address and key without touching any file or environment
variable: `python -m tokenheron login` (the key is typed hidden and never printed). Check your setup with `python -m tokenheron check`. To join your company: `python -m tokenheron join <code>`.

Set `TOKENHERON_API_KEY` (your project key) and `TOKENHERON_API_URL` (the address of your TokenHeron server).

**What is sent.** For each call: the model, tokens in and out, tokens read from the cache, how long it took, and whether it worked, plus a
fingerprint of your fixed instruction text and the file and function of the call. Your end users' text is not sent unless you set
`TOKENHERON_SEND_TEXT=true`. It sends in a background thread, adds well under 5 ms to a call, and never raises into your app.

**What it never does.** It never changes your code, your settings or your provider traffic, and it never blocks or reroutes a call.

**Optional: name the feature.** Pass `feature="support_summary"` with a call and the Cost analysis page shows what each of your features
cost. The label is your own word. It is not verified, it is not an identity, and it is not an invoice-grade chargeback record. Letters,
digits, spaces and `. _ -` only, at most 100 characters; anything else is turned into an underscore. Calls without a label are shown as
"Unlabelled". Nothing is ever guessed from your prompts to fill it in.

**Optional: name a task in code.** `with tokenheron.task("read-invoices"): ...` names an existing task explicitly.

**Manual recording** (if you prefer to write the call yourself):

```python
from tokenheron import RunRecorder, provider_for

with RunRecorder(job="read-invoices", provider=provider_for(client.base_url)) as rec:
    response = client.chat.completions.create(model="my-model", messages=[...])
    rec.capture(response, prompt=prompt, model="my-model")
```

This package is generated from the product's own recorder by `scripts/build_recorder_package.py`.

## Licence

MIT
