"""Build the small standalone Python recorder package from the product's own recorder.

    python scripts/build_recorder_package.py            # writes sdk/python/
    python scripts/build_recorder_package.py --check    # fails if sdk/python/ is out of date

Why: `agent_memory` is the whole server. A customer's app only needs the recorder, which uses three plain files and one
dependency (httpx). This copies exactly those files, so the small package can never drift from the real recorder, and
copies the recorder's own tests so they run against the small package too.

Nothing here publishes anything. The package is marked private (the classifier `Private :: Do Not Upload` makes PyPI refuse
an upload) until the owner chooses its public name and licence.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "agent_memory"
OUT = ROOT / "sdk" / "python"
FILES = ("recorder.py", "privacy.py", "usage_ledger.py", "fingerprint.py", "recorder_config.py", "autocapture.py", "connect.py", "rules_eval.py", "rules_sync.py", "connect_tools.py", "capture_otlp.py", "otlp_proto.py", "init_app.py", "join_app.py")
PACKAGE = "tokenheron"

PYPROJECT = '''[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "tokenheron"
version = "0.0.1b1"
description = "Sends a copy of each AI call to a TokenHeron dashboard. Never raises, never waits for the network."
readme = "README.md"
requires-python = ">=3.9"
license = { text = "MIT" }
keywords = ["llm", "ai", "cost", "tokens", "observability", "openai", "anthropic", "gemini"]
dependencies = ["httpx"]
classifiers = [
    "Development Status :: 4 - Beta",
    "License :: OSI Approved :: MIT License",
    "Programming Language :: Python :: 3",
    "Topic :: Software Development :: Libraries",
]

[tool.setuptools.packages.find]
where = ["src"]
'''

README = '''# tokenheron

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
'''

LICENSE_TEXT = '''MIT License

Copyright (c) 2026 TokenHeron

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
'''

INIT = '''"""The TokenHeron recorder. Generated from the product's recorder: do not edit by hand."""

from .autocapture import instrument, task
from .recorder import RunRecorder, Sender, provider_for, read_response

__all__ = ["RunRecorder", "Sender", "instrument", "provider_for", "read_response", "task"]
'''

MAIN = '''"""`python -m tokenheron join <code>` joins your company and connects the AI tools it finds; `undo` puts everything back; `connect <tool>` counts one tool you already use; `check` tests your setup; `login` saves your address and key (typed hidden); `add-to-app` adds the startup lines to your own app after asking; `run app.py` counts an app's AI calls without changing it. Older names (init, doctor, capture-otlp) still work. Generated: do not edit by hand."""

import sys

from .autocapture import main

_FIRST = sys.argv[1:2]
if _FIRST in (["sample-usage"], ["capture-otlp"]):
    from .capture_otlp import main as capture_main

    sys.exit(capture_main(sys.argv[2:]))
if _FIRST == ["connect"]:
    from .connect import main as connect_main

    sys.exit(connect_main(sys.argv[2:]))
if _FIRST in (["join"], ["undo"]):
    from .join_app import main as join_main

    sys.exit(join_main(sys.argv[1:]))
if _FIRST in (["init"], ["add-to-app"], ["doctor"], ["check"], ["login"]):
    from .init_app import main as init_main

    sys.exit(init_main(sys.argv[1:]))
if _FIRST == ["run"] or not _FIRST:
    sys.exit(main())
print("Join your company: python -m tokenheron join <code>")
print("More help: python -m tokenheron join --help   (also: connect, check, login, undo, run)")
sys.exit(2)
'''


def _functions(source: str) -> list[str]:
    """Split a test module into its header and one chunk per test function."""
    return re.split(r"(?m)^(?=(?:@pytest\.|async def test_|def test_))", source)


def build_tests() -> str:
    source = (ROOT / "tests" / "test_recorder.py").read_text(encoding="utf8")
    chunks = _functions(source)
    kept, buffer = [], ""
    for chunk in chunks:
        # decorators come as their own chunk and belong to the function that follows
        if chunk.startswith("@pytest."):
            buffer += chunk
            continue
        chunk = buffer + chunk
        buffer = ""
        if "agent_memory.insights" in chunk:  # needs the server side: not part of the small package
            continue
        kept.append(chunk)
    text = "".join(kept)
    text = text.replace("from agent_memory.recorder import", f"from {PACKAGE}.recorder import")
    return text


def build_autocapture_tests() -> str:
    source = (ROOT / "tests" / "test_autocapture.py").read_text(encoding="utf8")
    return source.replace("agent_memory.", f"{PACKAGE}.").replace("from agent_memory import", f"from {PACKAGE} import")


def build_rules_tests() -> str:
    source = (ROOT / "tests" / "test_rules_package.py").read_text(encoding="utf8")
    return source.replace("agent_memory.", f"{PACKAGE}.").replace("from agent_memory import", f"from {PACKAGE} import")


def render() -> dict[Path, str]:
    files: dict[Path, str] = {
        OUT / "pyproject.toml": PYPROJECT,
        OUT / "README.md": README,
        OUT / "LICENSE": LICENSE_TEXT,
        OUT / "src" / PACKAGE / "__init__.py": INIT,
        OUT / "src" / PACKAGE / "__main__.py": MAIN,
        OUT / "tests" / "test_recorder.py": build_tests(),
        OUT / "tests" / "test_autocapture.py": build_autocapture_tests(),
        OUT / "tests" / "test_rules_package.py": build_rules_tests(),
    }
    for name in FILES:
        text = (SRC / name).read_text(encoding="utf8")
        text = text.replace("from agent_memory.recorder import", f"from {PACKAGE} import").replace('"agent_memory.recorder"', f'"{PACKAGE}.recorder"')
        files[OUT / "src" / PACKAGE / name] = text
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail if sdk/python is out of date")
    args = parser.parse_args(argv)
    files = render()
    if args.check:
        stale = [str(p.relative_to(ROOT)) for p, text in files.items() if not p.exists() or p.read_text(encoding="utf8") != text]
        if stale:
            print("sdk/python is out of date; run scripts/build_recorder_package.py:\n  " + "\n  ".join(stale))
            return 1
        return 0
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf8", newline="\n")
    print(f"wrote {len(files)} files under {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
