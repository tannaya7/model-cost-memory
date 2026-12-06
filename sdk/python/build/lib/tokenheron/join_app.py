"""`python -m tokenheron join <code>` and `python -m tokenheron undo`: the terminal side of joining a company.

Same conversation, same plain words and same rules as `npx tokenheron join <code>` (sdk/js/src/join.js; the server side is described in
sdk/js/src/join-contract.md). It says what it will do and asks first, exchanges the code, finds the AI tools on this computer, shows each
change in plain words, and writes only after the person agrees. It never writes inside a code folder (a git repository you are standing
in) and never prints the key. `--look-only` shows everything and changes nothing; `undo` puts every settings file back byte for byte.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping

from . import connect as claude
from . import connect_tools as tools
from .connect import BACKUP_SUFFIX, normalise_args
from .recorder_config import load_config

HOSTED_ADDRESS = "https://app.tokenheron.com"
DEFAULT_ADDRESS = "http://127.0.0.1:8000"
JOIN_RECORD = "join.json"
Out = Callable[[str], None]

TOOLS = [
    {"id": "claude-code", "label": "Claude Code", "dir": ".claude", "path": claude.settings_path, "record": claude.record_path,
     "connect": claude.connect, "undo": claude.undo},
    {"id": "gemini-cli", "label": "Gemini CLI", "dir": ".gemini", "path": tools.gemini_path,
     "record": lambda h: tools._record(tools.GEMINI_RECORD, h), "connect": tools.connect_gemini, "undo": tools.undo_gemini},
    {"id": "codex", "label": "Codex", "dir": ".codex", "path": tools.codex_path,
     "record": lambda h: tools._record(tools.CODEX_RECORD, h), "connect": tools.connect_codex, "undo": tools.undo_codex},
]

CODE_PROBLEM = {
    "invalid": ("This code did not work: it is not valid.", "check you copied all of it, or ask your admin for a new one."),
    "used": ("This code did not work: it was already used.", "ask your admin for a new code. Each code works once."),
    "expired": ("This code did not work: it expired (codes last 7 days).", "ask your admin for a new code."),
}


def join_record_path(home: Path | None = None) -> Path:
    return (home if home is not None else Path.home()) / ".tokenheron" / JOIN_RECORD


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _norm(path: str | Path) -> str:
    text = str(path).replace("\\", "/").rstrip("/")
    return text.lower() if re.match(r"^[a-zA-Z]:", text) else text  # Windows paths ignore capital letters


def is_inside(parent: str | Path, child: str | Path) -> bool:
    a, b = _norm(parent), _norm(child)
    return b == a or b.startswith(a + "/")


def repo_root(cwd: Path) -> Path | None:
    here = Path(cwd).resolve()
    for folder in (here, *here.parents):
        if (folder / ".git").exists():
            return folder
    return None


def inside_code_folder(target: Path, cwd: Path, home: Path) -> bool:
    root = repo_root(cwd)
    return bool(root) and _norm(root) != _norm(home) and is_inside(root, target)


def detect_tools(home: Path) -> list[dict]:
    return [{**t, "found": (home / t["dir"]).exists()} for t in TOOLS]


def resolve_address(address: str | None, env: Mapping[str, str], home: Path) -> str:
    cfg = load_config({"api_url": address or None}, env=env, home=home)
    return cfg.api_url if address or cfg.api_url != DEFAULT_ADDRESS else HOSTED_ADDRESS


class _Down(Exception):
    def __init__(self, timed_out: bool, detail: str) -> None:
        super().__init__(detail)
        self.timed_out, self.detail = timed_out, detail


def _post(base: str, path: str, payload: dict, timeout: float, opener: Callable | None = None) -> tuple[int, dict]:
    opener = opener or urllib.request.urlopen
    request = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(payload).encode("utf8"), method="POST",
                                     headers={"content-type": "application/json", "user-agent": "tokenheron-cli"})
    try:
        with opener(request, timeout=timeout) as response:
            status, raw = int(getattr(response, "status", 200)), response.read()
    except urllib.error.HTTPError as exc:
        status, raw = int(exc.code), exc.read()
    except Exception as exc:  # noqa: BLE001 - any network failure is one plain message
        reason = getattr(exc, "reason", exc)
        raise _Down("timed out" in str(reason).lower() or isinstance(reason, TimeoutError), f"{type(exc).__name__}: {reason}") from None
    try:
        body = json.loads(raw.decode("utf8") or "{}")
    except ValueError:
        body = {}
    return status, body if isinstance(body, dict) else {}


def _kind(status: int, body: dict) -> str:
    if status >= 500:
        return "down"
    return body.get("error") if body.get("error") in CODE_PROBLEM else "invalid"


def _code_problem(out: Out, kind: str) -> None:
    what, nxt = CODE_PROBLEM.get(kind, CODE_PROBLEM["invalid"])
    out(what)
    out(f"Next: {nxt}")


def _server_down(out: Out, base: str, code: str, details: bool, err: _Down | None, timeout: float) -> None:
    out("We could not reach TokenHeron. Nothing was changed.")
    if err is not None:
        out(f"Why: no answer from {base} in {round(timeout)} seconds. Check your internet." if err.timed_out
            else f"Why: we could not connect to {base}. Check your internet.")
    else:
        out("Why: TokenHeron had a problem on its side.")
    out(f"Next: python -m tokenheron join {code}")
    if details and err is not None:
        out(f"Technical detail: {err.detail}")
    else:
        out("(For technical detail, add --details.)")


def _write_secret(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8", newline="\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _unlink(path: Path) -> None:
    path.unlink(missing_ok=True)
    try:
        if path.parent.name == ".tokenheron" and not any(path.parent.iterdir()):
            path.parent.rmdir()
    except OSError:
        pass


def join_main(code: str | None, *, home: Path | None = None, cwd: Path | None = None, out: Out = print, ask: Callable[[str], bool] | None = None,
              yes: bool = False, look_only: bool = False, details: bool = False, replace: bool = False, address: str | None = None,
              env: Mapping[str, str] | None = None, timeout: float = 6.0, opener: Callable | None = None) -> int:
    home = home if home is not None else Path.home()
    cwd = Path(cwd) if cwd is not None else Path.cwd()
    env = os.environ if env is None else env
    code = (code or "").strip().upper()
    if not code:
        out("We need your join code.")
        out("Next: python -m tokenheron join <code>   (your admin can give you one)")
        return 2
    if not re.match(r"^[A-Z0-9]{2,}(-[A-Z0-9]{2,}){1,5}$", code):
        _code_problem(out, "invalid")
        return 1
    base = resolve_address(address, env, home)
    out("Checking your code...")
    try:
        status, info = _post(base, "/v1/join/check", {"code": code}, timeout, opener)
    except _Down as err:
        _server_down(out, base, code, details, err, timeout)
        return 1
    if status >= 300:
        kind = _kind(status, info)
        if kind == "down":
            _server_down(out, base, code, details, None, timeout)
        else:
            _code_problem(out, kind)
        return 1
    company = info.get("company_name") or "your company"
    k = int(info.get("min_group") or 5)
    for_name = f" ({info['for_name']})" if info.get("for_name") else ""
    out(f"Good: this code is for {company}. It was made by {info.get('made_by_name') or 'your admin'} for you{for_name}.")
    out("")
    out("This command will:")
    out("  1. Sign you in with this code. We never see your password.")
    out("  2. Look for AI tools on this computer (for example Claude Code).")
    out("  3. Ask you, tool by tool, before changing anything.")
    out("")
    out("What your company can see about you:")
    out(f"  YES  Team totals, only when {k} or more people are counted together.")
    out("  NO   What you type. What the AI answers. Your own numbers.")
    out(f"Read the full notice any time: {base.rstrip('/')}/privacy")
    out("")
    if look_only:
        out("Here is what we WOULD do. Nothing will be changed.")
    elif not yes:
        if ask is None:
            out("Nothing was changed. To go ahead without questions, add --yes.")
            return 0
        if not ask("Continue? [y/N] "):
            out("Nothing was changed.")
            out(f"You can join later with: python -m tokenheron join {code}")
            return 0
    out("")
    out("Step 1 of 3: signing in")
    person: dict = {"project_key": "th_live_preview_000000000000"}
    if look_only:
        out("Skipped in a preview: we would sign you in with your code.")
    else:
        out("Signing you in with your code...")
        try:
            status, person = _post(base, "/v1/join/exchange", {"code": code, "device": {
                "platform": sys.platform, "tools": [t["id"] for t in detect_tools(home) if t["found"]]}}, timeout, opener)
        except _Down as err:
            _server_down(out, base, code, details, err, timeout)
            return 1
        if status >= 300:
            kind = _kind(status, person)
            if kind == "down":
                _server_down(out, base, code, details, None, timeout)
            else:
                _code_problem(out, kind)
            return 1
        if not person.get("project_key"):
            out("TokenHeron did not send everything we need. Nothing was changed on this computer.")
            out(f"Next: python -m tokenheron join {code}")
            return 1
        out(f"Done: signed in{' as ' + person['email'] if person.get('email') else ''}.")
    key = person["project_key"]
    out("")
    out("Step 2 of 3: looking for AI tools")
    found_tools = detect_tools(home)
    found = [t for t in found_tools if t["found"]]
    missing = [t for t in found_tools if not t["found"]]
    record = {"company": company, "person_name": person.get("person_name", ""), "address": base, "key": key, "tools": [],
              "joined_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if not found:
        out("We did not find any AI tools we know on this computer.")
        out("That is fine. You can connect one later with: python -m tokenheron connect claude-code")
    else:
        out(f"Found: {', '.join(t['label'] for t in found)}")
        if missing:
            out(f"Not found: {', '.join(t['label'] for t in missing)} (skipped)")
    connected = []
    for t in found:
        out("")
        out(f"Step 3 of 3: connecting {t['label']}")
        target: Path = t["path"](home)
        if inside_code_folder(target, cwd, home):
            out(f"Skipped: {t['label']}. Its settings file is inside your code folder, and we never write there.")
            out(f"You can connect it later from another folder with: python -m tokenheron connect {t['id']}")
            continue
        existed = target.exists()
        original = target.read_bytes() if existed else None
        report: dict = {}
        kwargs = dict(home=home, dry_run=look_only, force=replace, yes=yes, details=details, ask=ask, out=out, in_join=True, offer_exact=True, report=report)
        if t["id"] == "codex":
            kwargs.pop("force")
        if t["connect"](base, key, **kwargs) != 0:
            out(f"Skipped: {t['label']}. Nothing was changed.")
            continue
        if report.get("outcome") == "connected":
            connected.append(t)
            record["tools"].append({"tool": t["id"], "path": str(target), "existed": existed, "after_sha256": _sha(target.read_bytes()),
                                    "original_b64": base64.b64encode(original).decode("ascii") if original is not None else None})
    out("")
    if look_only:
        out("That was a preview. Nothing was changed.")
        out(f"Next: python -m tokenheron join {code}")
        return 0
    _write_secret(join_record_path(home), json.dumps(record, indent=2) + "\n")
    name = person.get("person_name")
    out(f"Done: {name + ', you' if name else 'You'} joined {company}.")
    out("")
    if connected:
        labels = " and ".join(t["label"] for t in connected)
        out(f"Next: restart {labels}, then use {'them' if len(connected) > 1 else 'it'} once.")
        out("Then check that it works:  python -m tokenheron check")
        out("To stop counting any time:  python -m tokenheron undo")
    else:
        out(f"You are still in {company}.")
        out("Next: connect a tool later with: python -m tokenheron connect claude-code")
    return 0


def _read_record(home: Path) -> dict | None:
    try:
        data = json.loads(join_record_path(home).read_text(encoding="utf8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _by_id(tool_id: str) -> dict | None:
    return next((t for t in TOOLS if t["id"] == tool_id), None)


def undo_main(*, tool: str | None = None, home: Path | None = None, out: Out = print, ask: Callable[[str], bool] | None = None,
              yes: bool = False, look_only: bool = False) -> int:
    home = home if home is not None else Path.home()
    rec = _read_record(home)
    if tool and not _by_id(tool):
        out(f"We do not know a tool called {tool}.")
        out("Next: python -m tokenheron undo claude-code   (or gemini-cli, or codex)")
        return 2
    wanted = [_by_id(tool)] if tool else TOOLS
    entries = [e for e in (rec or {}).get("tools", []) if any(t["id"] == e["tool"] for t in wanted)]
    if rec and entries:
        if not tool:
            out("This will stop counting your AI calls and put your tool settings back as before.")
            out(f"It does NOT remove you from {rec.get('company') or 'your company'} (ask your admin for that).")
        else:
            out(f"This will put {_by_id(tool)['label']} back as before.")
        if look_only:
            out("That was a preview. Nothing was changed.")
            return 0
        if not yes and ask is not None and not ask("Undo now? [y/N] "):
            out("Nothing was changed.")
            return 0
        bad = 0
        for e in entries:
            t = _by_id(e["tool"])
            path = Path(e["path"])
            current = path.read_bytes() if path.exists() else None
            if current is not None and _sha(current) == e["after_sha256"]:
                if e["original_b64"] is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(base64.b64decode(e["original_b64"]))
                Path(str(path) + BACKUP_SUFFIX).unlink(missing_ok=True)
                _unlink(t["record"](home))
                code = 0
            elif current is None and e["original_b64"] is None:
                _unlink(t["record"](home))
                code = 0
            else:  # you changed the file after we did: take out only what we added
                lines: list[str] = []
                code = t["undo"](home=home, out=lines.append)
                if code:
                    for line in lines:
                        out(line)
            if code == 0:
                out(f"Done: {t['label']} settings are back as before.")
            else:
                bad = 1
        rec["tools"] = [e for e in rec["tools"] if e not in entries]
        if not rec["tools"]:
            _unlink(join_record_path(home))
            out("Done: counting is off.")
        else:
            _write_secret(join_record_path(home), json.dumps(rec, indent=2) + "\n")
        out(f"Next: restart {' and '.join(_by_id(e['tool'])['label'] for e in entries)}.")
        return bad
    with_record = [t for t in wanted if t["record"](home).exists()]
    if with_record:
        bad = 0
        for t in with_record:
            bad = max(bad, t["undo"](home=home, dry_run=look_only, out=out))
        if rec and not rec.get("tools"):
            _unlink(join_record_path(home))
        return bad
    if rec and not rec.get("tools"):
        _unlink(join_record_path(home))
        out("Done: counting is off.")
        return 0
    out("Nothing to undo: TokenHeron has not changed this tool." if tool else "Nothing to undo: TokenHeron has not changed this computer.")
    return 0


HELP = {
    "join": [
        "python -m tokenheron join <code>",
        "  Join your company and start counting your AI calls.",
        "  What it does: signs you in with your code, finds the AI tools on",
        "                this computer, asks before changing anything, then",
        "                turns counting on.",
        "  What it never does: read or send what you type or what the AI answers.",
        "                It never writes into your own code folders.",
        "  Example:   python -m tokenheron join ACME-4F7K-92QX",
        "  Options:   --yes          do not ask questions (for scripts)",
        "             --look-only    show what would change; change nothing",
        "             --details      show technical detail if something goes wrong",
        "             --address      the web address of your company dashboard",
        "  To undo:   python -m tokenheron undo",
    ],
    "undo": [
        "python -m tokenheron undo [tool]",
        "  Put back what TokenHeron changed on this computer, byte for byte.",
        "  It does not remove you from your company (ask your admin for that).",
        "  Example:   python -m tokenheron undo",
        "  One tool:  python -m tokenheron undo claude-code",
        "  Options:   --yes (do not ask)  --look-only  --details",
    ],
}


def main(argv: list[str] | None = None, *, out: Out = print, interactive: bool | None = None, home: Path | None = None,
         env: Mapping[str, str] | None = None, cwd: Path | None = None) -> int:
    import argparse

    args = normalise_args(list(sys.argv[1:] if argv is None else argv))
    command = args[0] if args else "join"
    parser = argparse.ArgumentParser(prog=f"python -m tokenheron {command}", add_help=False)
    parser.add_argument("word", nargs="?")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--look-only", action="store_true")
    parser.add_argument("--undo", action="store_true")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--address")
    parser.add_argument("--help", action="store_true")
    ns = parser.parse_args(args[1:])
    if ns.help:
        for line in HELP.get(command, HELP["join"]):
            out(line)
        return 0
    tty = sys.stdin.isatty() if interactive is None else interactive
    ask = (lambda q: input(q).strip().lower() in ("y", "yes")) if tty and not ns.look_only else None
    if command == "undo" or ns.undo:
        return undo_main(tool=None if ns.undo else ns.word, home=home, out=out, ask=ask, yes=ns.yes, look_only=ns.look_only)
    return join_main(ns.word, home=home, cwd=cwd, out=out, ask=ask, yes=ns.yes, look_only=ns.look_only, details=ns.details,
                     replace=ns.replace, address=ns.address, env=env)
