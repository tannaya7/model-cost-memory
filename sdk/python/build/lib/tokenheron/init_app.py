"""`python -m tokenheron init`: adds TokenHeron's startup line to YOUR app's entry file, after showing you exactly what it would change and asking.
`python -m tokenheron doctor`: checks the two settings and that the dashboard accepts your key.

Same rules as `npx tokenheron init`: one file, only insertions, a preview first (`--print` changes nothing), a backup, `--undo`, a record of the
change in a separate file, and no key ever written. If it cannot find the one right place it changes nothing and says why. The no-edit way
is always there too: `python -m tokenheron run app.py`.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Mapping

BACKUP_SUFFIX = ".tokenheron-backup"
RECORD_NAME = ".tokenheron-init.json"
LINES = ("import tokenheron", "tokenheron.instrument()")
ENTRY_NAMES = ("main.py", "app.py", "run.py", "server.py", "wsgi.py")
Out = Callable[[str], None]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def _manual() -> list[str]:
    return [
        "Next: start your app through TokenHeron instead, with no change to your code:",
        "  python -m tokenheron run app.py",
        "or add these two lines near the top of your start file, after any docstring and `from __future__` lines:",
        f"  {LINES[0]}",
        f"  {LINES[1]}",
    ]


def _settings() -> list[str]:
    return [
        "Last step: save your dashboard address and project key with: python -m tokenheron login",
        "Then check it with: python -m tokenheron check",
    ]


def _refuse(reason: str, manual: list[str] | None = None, already: bool = False) -> dict:
    return {"ok": False, "reason": reason, "manual": manual, "already": already}


def plan(directory: str | Path, entry: str | None = None) -> dict:
    """Reads files, writes nothing. {ok: True, file, before, after, inserted} or {ok: False, reason, manual}."""
    root = Path(directory).resolve()
    if entry:
        file = (root / entry).resolve()
        if not file.is_file():
            return _refuse(f"We could not find {entry}, so we changed nothing.", _manual())
    else:
        found = [root / n for n in ENTRY_NAMES if (root / n).is_file()]
        if not found:
            return _refuse("We could not tell which file starts your app, so we changed nothing.", _manual())
        if len(found) > 1:
            names = ", ".join(f.name for f in found)
            return _refuse(f"We found several start files ({names}) and will not guess.\nNext: python -m tokenheron add-to-app --file app.py   (use the file you mean)", _manual())
        file = found[0]
    before = file.read_bytes().decode("utf8", errors="replace")
    if "\x00" in before:
        return _refuse(f"We could not read {file.name} as a Python file, so we changed nothing.", _manual())
    if any(line.split("#")[0].strip().startswith(("import tokenheron", "from tokenheron")) for line in before.splitlines()):
        return _refuse(f"Already set up: {file.name} already starts TokenHeron. Nothing to do.", None, already=True)
    try:
        tree = ast.parse(before)
    except SyntaxError as exc:
        return _refuse(f"We could not find a safe place to add the lines, so we changed nothing.\nWhy: {file.name} has a mistake on line {exc.lineno}. Fix it, then run this again.", _manual())
    body = tree.body
    index = 0
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
        index = 1  # the module docstring stays first
    while index < len(body) and isinstance(body[index], ast.ImportFrom) and body[index].module == "__future__":
        index += 1  # `from __future__` imports must stay before everything else
    eol = "\r\n" if "\r\n" in before else "\n"
    lines = before.split(eol) if eol in before else before.split("\n")
    if index < len(body):
        node = body[index]
        first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        at = first - 1
        # keep a comment block that sits directly above the statement together with it
        while at > 0 and lines[at - 1].lstrip().startswith("#") and not lines[at - 1].startswith("#!") and "coding" not in lines[at - 1]:
            at -= 1
    else:
        at = len(lines) - 1 if lines and lines[-1] == "" else len(lines)
    block = [LINES[0], LINES[1], ""]
    after = eol.join(lines[:at] + block + lines[at:])
    return {"ok": True, "file": file, "before": before, "after": after, "inserted": [(at + 1, LINES[0]), (at + 2, LINES[1])]}


def apply(p: dict, directory: str | Path) -> None:
    root = Path(directory).resolve()
    file: Path = p["file"]
    backup = file.with_name(file.name + BACKUP_SUFFIX)
    backup.write_bytes(p["before"].encode("utf8"))
    file.write_bytes(p["after"].encode("utf8"))
    (root / RECORD_NAME).write_text(json.dumps({"kind": "python", "file": str(file), "backup": str(backup), "after_sha256": _sha(p["after"])}, indent=2) + "\n", encoding="utf8")


def undo(directory: str | Path, *, out: Out = print, force: bool = False) -> int:
    root = Path(directory).resolve()
    record = root / RECORD_NAME
    if not record.is_file():
        out("Nothing to undo: TokenHeron has not changed this app.")
        return 0
    try:
        rec = json.loads(record.read_text(encoding="utf8"))
    except ValueError:
        out("Our note of what we changed is damaged.")
        out("Next: copy the file ending in .tokenheron-backup over the file it belongs to, yourself.")
        return 1
    file, backup = Path(rec["file"]), Path(rec["backup"])
    if not backup.is_file():
        out(f"The saved copy {backup.name} is missing, so we changed nothing.")
        out("Next: ask us for help and send us this file name.")
        return 1
    if file.is_file() and _sha(file.read_bytes().decode("utf8", errors="replace")) != rec["after_sha256"] and not force:
        out(f"You edited {file.name} after we did, so we did not undo it (your edits would be lost).")
        out("Next: to undo anyway, run: python -m tokenheron undo --replace")
        return 1
    file.write_bytes(backup.read_bytes())
    backup.unlink()
    record.unlink()
    out(f"Undone. {file.name} is back as before.")
    return 0


def init_main(directory: str = ".", *, entry: str | None = None, print_only: bool = False, yes: bool = False, do_undo: bool = False,
              force: bool = False, details: bool = False, out: Out = print, ask: Callable[[str], bool] | None = None) -> int:
    if do_undo:
        return undo(directory, out=out, force=force)
    p = plan(directory, entry)
    if not p["ok"]:
        if not p["already"]:
            out("We did not change anything.")
        for line in p["reason"].split("\n"):
            out(line)
        if p["manual"]:
            out("")
            for line in p["manual"]:
                out(line)
        return 0 if p["already"] else 1
    file: Path = p["file"]
    out("We found a Python app.")
    out(f"We will add TWO lines to {file.name} so TokenHeron can count your AI calls.")
    out("Your own code stays as it is.")
    out(f"A copy of the file is saved first as {file.name}{BACKUP_SUFFIX}. To undo: python -m tokenheron undo")
    if details or print_only:
        out("")
        out("The exact change:")
        for number, text in p["inserted"]:
            out(f"  + line {number}: {text}")
    if print_only:
        out("")
        for line in _settings():
            out(line)
        out("(Preview only. Nothing was changed.)")
        return 0
    go = yes or (ask("Go ahead? [y/N] ") if ask else False)
    if not go:
        out("Nothing was changed. To go ahead without questions, add --yes.")
        return 0
    apply(p, directory)
    out("Done: your app will now count its AI calls.")
    out("")
    for line in _settings():
        out(line)
    return 0


def doctor_main(api_url: str | None, api_key: str | None, *, opener: Callable | None = None, out: Out = print, timeout: float = 6.0,
                details: bool = False) -> int:
    """Are the two settings present, is the dashboard reachable, does it accept the key? Sends no records and never prints the key."""
    opener = opener or urllib.request.urlopen
    bad = 0

    def say(ok: bool, text: str) -> None:
        nonlocal bad
        out(("OK: " if ok else "Needs fixing: ") + text)
        bad += 0 if ok else 1

    def detail(text: object) -> None:
        if details:
            out(f"Technical detail: {text}")

    say(bool(api_url), "dashboard address saved" if api_url else "no dashboard address saved.\nNext: python -m tokenheron login")
    say(bool(api_key), "project key saved (never shown)" if api_key else "no project key saved.\nNext: python -m tokenheron login")
    if not api_url:
        return 1
    base = api_url.rstrip("/")

    def get(path: str, headers: Mapping[str, str] | None = None) -> int:
        request = urllib.request.Request(base + path, headers=dict(headers or {}))
        try:
            with opener(request, timeout=timeout) as response:
                return int(getattr(response, "status", 200))
        except urllib.error.HTTPError as exc:
            return int(exc.code)

    try:
        status = get("/healthz")
        ok = 200 <= status < 300
        say(ok, "we can reach your dashboard" if ok else "the dashboard did not answer properly.\nTry again in a minute, or check the address.")
        if not ok:
            detail(f"answered {status}")
    except Exception as exc:  # noqa: BLE001 - any network failure is one plain message
        say(False, f"we could not reach {base}.\nNext: check your internet, then run: python -m tokenheron check")
        detail(getattr(exc, "reason", None) or exc)
        return 1
    if api_key:
        unfinished = "the key check did not finish.\nTry again. If it keeps happening, run with --details and send us the output."
        try:
            status = get("/v1/jobs", {"Authorization": f"Bearer {api_key}"})
            if 200 <= status < 300:
                say(True, "your project key works")
            elif status in (401, 403):
                say(False, "the dashboard does not accept this key.\nIt may be mistyped or was replaced. Next: python -m tokenheron login")
            else:
                say(False, unfinished)
                detail(f"answered {status}")
        except Exception as exc:  # noqa: BLE001
            say(False, unfinished)
            detail(getattr(exc, "reason", None) or exc)
    out("Something needs fixing. See the lines marked Needs fixing above." if bad
        else "All good. Use your app once. Its AI calls will show on the dashboard under AI tasks within a minute.")
    return 1 if bad else 0


KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{12,200}$")


def clean_api_url(value: str | None) -> str | None:
    """An https address, or http for this computer only. Returns the cleaned address or None."""
    v = (value or "").strip().rstrip("/")
    if not re.match(r"""^https?://[^\s"'\\]+$""", v):
        return None
    if v.startswith("http://") and not re.match(r"^http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)", v):
        return None
    return v


def set_lines(text: str, values: dict[str, str]) -> str:
    """Set KEY=value lines in a settings file text, keeping every other line (comments included)."""
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    for key, value in values.items():
        at = next((i for i, line in enumerate(lines) if re.match(rf"^\s*{key}\s*=", line)), None)
        if at is None:
            lines.append(f"{key}={value}")
        else:
            lines[at] = f"{key}={value}"
    return eol.join(lines) + eol


def remove_lines(text: str, keys: tuple[str, ...] = ("TOKENHERON_API_URL", "TOKENHERON_API_KEY")) -> str:
    kept = [line for line in text.splitlines() if not any(re.match(rf"^\s*{k}\s*=", line) for k in keys)]
    return ("\n".join(kept) + "\n") if "".join(kept).strip() else ""


def login_main(api_url: str | None = None, *, do_undo: bool = False, home: Path | None = None, out: Out = print,
               ask_key: Callable[[str], str] | None = None, ask_url: Callable[[str], str] | None = None,
               env: Mapping[str, str] | None = None) -> int:
    """Saves your dashboard address and project key to ~/.tokenheron/config, which the package already reads. The key is typed at a hidden
    prompt: never on the command line, never printed, never in your code."""
    env = os.environ if env is None else env
    target = (home or Path.home()) / ".tokenheron" / "config"
    if do_undo:
        if not target.is_file():
            out("Nothing to remove here.")
            return 0
        text = remove_lines(target.read_text(encoding="utf8"))
        target.write_text(text, encoding="utf8")
        out(f"Done: removed what login saved from {target}.")
        return 0
    url = clean_api_url(api_url or env.get("TOKENHERON_API_URL"))
    if not url and ask_url:
        url = clean_api_url(ask_url("Your dashboard address (for example https://my-dashboard.example.com): "))
    if not url:
        out("We need your dashboard address.")
        out("Next: python -m tokenheron login --address https://my-dashboard.example.com")
        return 1
    key = (ask_key("Paste your project key (typing is hidden, this is normal): ") if ask_key else "").strip()
    if not KEY_RE.match(key):
        out("That does not look like a project key. Nothing was saved.")
        out("Find it in the dashboard: Settings, then Project key.")
        out("Next: python -m tokenheron login")
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    before = target.read_text(encoding="utf8") if target.is_file() else ""
    target.write_text(set_lines(before, {"TOKENHERON_API_URL": url, "TOKENHERON_API_KEY": key}), encoding="utf8")
    try:
        os.chmod(target, 0o600)  # owner-only where the system supports it
    except OSError:
        pass
    out(f"Done: saved on this computer in {target}. We never show your key.")
    out("Next: python -m tokenheron join <code>   (or, for your own app: python -m tokenheron add-to-app)")
    return 0


HELP = {
    "check": [
        "python -m tokenheron check",
        "  See if everything is set up. Each line says OK or Needs fixing,",
        "  and what to type next. It sends no AI calls and never shows your key.",
        "  Example:   python -m tokenheron check",
        "  Options:   --address  --key  --details",
    ],
    "login": [
        "python -m tokenheron login",
        "  Save your dashboard address and project key on this computer.",
        "  The key is hidden as you type and is never shown again.",
        "  Example:   python -m tokenheron login --address https://my-dashboard.example.com",
        "  Options:   --address     your dashboard address",
        "  To undo:   python -m tokenheron login --undo",
    ],
    "add-to-app": [
        "python -m tokenheron add-to-app",
        "  Add two lines to your own app so TokenHeron can count its AI calls.",
        "  It shows the change first, asks, and saves a copy of the file.",
        "  What it never does: change the rest of your code, or write your key.",
        "  Example:   python -m tokenheron add-to-app --folder my-app",
        "  Options:   --look-only  --yes  --folder  --file  --details",
        "  To undo:   python -m tokenheron undo",
    ],
}


def main(argv: list[str] | None = None, *, out: Out = print, interactive: bool | None = None) -> int:
    """`add-to-app` (older name: init), `check` (older name: doctor) and `login`. Older flag names still work."""
    import argparse

    from .connect import normalise_args

    args = normalise_args(list(sys.argv[1:] if argv is None else argv))
    command = {"init": "add-to-app", "doctor": "check"}.get(args[0] if args else "", args[0] if args else "add-to-app")
    parser = argparse.ArgumentParser(prog=f"python -m tokenheron {command}", add_help=False)
    parser.add_argument("--help", action="store_true")
    parser.add_argument("--details", action="store_true")
    tty = sys.stdin.isatty() if interactive is None else interactive
    if command == "login":
        import getpass

        parser.add_argument("--address")
        parser.add_argument("--undo", action="store_true")
        ns = parser.parse_args(args[1:])
        if ns.help:
            return _help(command, out)
        return login_main(ns.address, do_undo=ns.undo, out=out, ask_key=getpass.getpass,
                          ask_url=(lambda question: input(question)) if tty else None)
    if command == "check":
        from .recorder_config import load_config

        parser.add_argument("--address")
        parser.add_argument("--key")
        ns = parser.parse_args(args[1:])
        if ns.help:
            return _help(command, out)
        cfg = load_config({"api_url": ns.address, "api_key": ns.key})
        return doctor_main(cfg.api_url, cfg.api_key, out=out, details=ns.details)
    parser.add_argument("--look-only", action="store_true", help="show the change and write nothing")
    parser.add_argument("--yes", action="store_true", help="apply without asking")
    parser.add_argument("--undo", action="store_true", help="put the file back as it was")
    parser.add_argument("--replace", action="store_true", help="with --undo: restore even if the file changed since")
    parser.add_argument("--folder", default=".")
    parser.add_argument("--file")
    ns = parser.parse_args(args[1:] if args and args[0] in ("add-to-app", "init") else args)
    if ns.help:
        return _help("add-to-app", out)
    ask = (lambda question: input(question).strip().lower() in ("y", "yes")) if tty and not (ns.look_only or ns.yes or ns.undo) else None
    return init_main(ns.folder, entry=ns.file, print_only=ns.look_only, yes=ns.yes, do_undo=ns.undo, force=ns.replace, details=ns.details, out=out, ask=ask)


def _help(command: str, out: Out) -> int:
    for line in HELP[command]:
        out(line)
    return 0
