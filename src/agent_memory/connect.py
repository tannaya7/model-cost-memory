"""`python -m tokenheron connect claude-code`: point Claude Code's telemetry at your dashboard, in one command.
(`connect gemini-cli` and `connect codex` work the same way: see connect_tools.py. This file keeps the Claude Code rules.)

Merges the settings below into the `env` block of ~/.claude/settings.json (the user-level file; Claude Code ignores OTEL
settings in a repository's own settings). Nothing else in the file is touched. Before the first change a copy is saved as
settings.json.tokenheron-backup, a diff is shown, and `--dry-run` writes nothing. What was added or replaced is recorded in a separate
file, ~/.tokenheron/claude-code-connect.json (never inside Claude's own settings), so `--undo` removes exactly that (or restores the backup
when there is no record). An older `_mcm` key written by an earlier version is moved out of settings.json on the next run.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import sys
from pathlib import Path
from typing import Callable, Mapping

from .recorder_config import load_config

BACKUP_SUFFIX = ".tokenheron-backup"
MARKER = "_mcm"  # only the key an EARLIER version wrote inside settings.json: it is read and removed, never written
RECORD_NAME = "claude-code-connect.json"
NOTICE = ("What is sent: how many calls, which model, how long, and if it worked. "
          "What is never sent: what you type or what the AI answers. Restart Claude Code to start.")


def settings_path(home: Path | None = None) -> Path:
    return (home if home is not None else Path.home()) / ".claude" / "settings.json"


def wanted_env(url: str, key: str, send_text: bool = False) -> dict[str, str]:
    headers = f"x-api-key={key}" + (",x-mcm-send-text=true" if send_text else "")
    env = {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "OTEL_LOGS_EXPORTER": "otlp",
        "OTEL_METRICS_EXPORTER": "otlp",
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",  # the default is protobuf, which the dashboard does not read
        "OTEL_EXPORTER_OTLP_ENDPOINT": url.rstrip("/") + "/v1/otlp",
        "OTEL_EXPORTER_OTLP_HEADERS": headers,
    }
    if send_text:
        env["OTEL_LOG_USER_PROMPTS"] = "1"
        env["OTEL_LOG_ASSISTANT_RESPONSES"] = "1"
    return env


def record_path(home: Path | None = None) -> Path:
    return (home if home is not None else Path.home()) / ".tokenheron" / RECORD_NAME


def _load_record(home: Path | None) -> dict | None:
    """What an earlier run changed, from the record file; None when there is none."""
    data = _load(record_path(home))
    return data if data else None


def _load(path: Path) -> dict | None:
    """The settings, {} when the file is absent, None when it is not a JSON object."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf8") or "{}")
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _dump(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tokenheron-tmp")
    tmp.write_text(text, encoding="utf8", newline="\n")
    os.replace(tmp, path)


def _mask(text: str, key: str) -> str:
    return text.replace(key, key[:4] + "...") if key else text


def _diff(before: dict, after: dict, key: str, name: str) -> str:
    lines = difflib.unified_diff(_dump(before).splitlines(), _dump(after).splitlines(), f"{name} (before)", f"{name} (after)", lineterm="")
    return _mask("\n".join(lines), key)


WHAT_IS_SENT = "What is sent: how many calls, which model, how long, and if it worked."
NEVER_SENT = "What is never sent: what you type or what the AI answers."
ALREADY = "Already connected. Nothing to change."


def _damaged(out: Callable[[str], None], path: Path) -> None:
    out("Your settings file looks damaged, so we did not touch it.")
    out(f"File: {path}")
    out("Next: open it and fix it, or rename it, then run the same command again.")


def _preview_lines(label: str, path: Path, existed: bool, count: int, backup_name: str, send_text: bool = False) -> list[str]:
    return [
        f"We will {'change' if existed else 'create'} ONE file: {path}",
        f"We will add {count} lines so {label} counts its AI calls (how many, which model, how long, did it work).",
        "We will ALSO send what you type and what the AI answers, with secrets blanked." if send_text
        else "We will NOT send what you type or what the AI answers.",
        f"A copy of the file is saved first as {backup_name}." if existed else "The file is new, so there is nothing to copy first.",
    ]


def _review(label: str, command: str, lines: list[str], exact: str, *, out: Callable[[str], None], ask: Callable[[str], bool] | None,
            yes: bool = False, dry_run: bool = False, details: bool = False, offer_exact: bool = False) -> str:
    """Shows the plain preview, then asks. Returns "go", "preview" or "skipped". Nobody to ask means: go ahead (as before)."""
    for line in lines:
        out(line)
    if details:
        out(exact)
    elif offer_exact and ask is not None and not yes and not dry_run and ask("Show the exact change first? [y/N] "):
        out(exact)
    if dry_run:
        out("That was a preview. Nothing was changed.")
        return "preview"
    if ask is not None and not yes and not ask(f"Go ahead and connect {label}? [y/N] "):
        out(f"Skipped: {label}. Nothing was changed.")
        out(f"You can connect it later with: python -m tokenheron connect {command}")
        return "skipped"
    return "go"


def connect(url: str, key: str, *, home: Path | None = None, dry_run: bool = False, force: bool = False,
            send_text: bool = False, ask: Callable[[str], bool] | None = None, out: Callable[[str], None] = print,
            yes: bool = False, details: bool = False, in_join: bool = False, offer_exact: bool = False,
            report: dict | None = None) -> int:
    """0 done, 1 refused or failed. `ask(question)` returns True to go ahead; None means non-interactive (refuse a switch unless force)."""
    report = report if report is not None else {}
    path = settings_path(home)
    settings = _load(path)
    env = settings.get("env") if settings is not None else None
    if settings is None or (env is not None and not isinstance(env, dict)):
        _damaged(out, path)
        report["outcome"] = "blocked"
        return 1
    existing = dict(env or {})
    wanted = wanted_env(url, key, send_text)
    conflicts = {k: existing[k] for k, v in wanted.items() if k in existing and str(existing[k]) != v}
    if conflicts:
        out("Claude Code already sends its usage somewhere else.")
        out("Switching it to TokenHeron would replace that. We keep a copy so undo can put it back.")
        if not force and not (ask is not None and ask("Switch it to TokenHeron? You can undo this any time. [y/N] ")):
            out("Nothing was changed." + ("" if ask is not None else " To switch anyway, run the same command with --replace."))
            report["outcome"] = "blocked"
            return 1
    added = [k for k in wanted if k not in existing]
    previous = {k: existing[k] for k in conflicts}
    new_env = {**existing, **wanted}
    new = dict(settings)
    new["env"] = new_env
    legacy = settings.get(MARKER) if isinstance(settings.get(MARKER), dict) else None
    new.pop(MARKER, None)  # an earlier version kept its record inside settings.json: move it out
    old_marker = _load_record(home) or legacy or {}
    record = {  # keep what an earlier run recorded: undo must restore the user's own values, not ours
        "added": sorted(set(old_marker.get("added", [])) | set(added)),
        "replaced": {**previous, **old_marker.get("replaced", {})},
        "created_env": bool(old_marker.get("created_env", env is None)),
        "created_file": bool(old_marker.get("created_file", not path.exists())),
    }
    if new == settings and not legacy:
        out(ALREADY)
        report["outcome"] = "already"
        return 0
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    verdict = _review("Claude Code", "claude-code", _preview_lines("Claude Code", path, path.exists(), len(added) + len(conflicts), backup.name, send_text),
                      _diff(settings, new, key, "settings.json"), out=out, ask=ask, yes=yes, dry_run=dry_run, details=details, offer_exact=offer_exact)
    report["outcome"] = "connected" if verdict == "go" else verdict
    if verdict != "go":
        return 0
    if path.exists() and not backup.exists():
        _write(backup, path.read_text(encoding="utf8"))
    _write(path, _dump(new))
    _write(record_path(home), _dump(record))
    report["backup"] = backup.exists()
    if in_join:
        out("Done: Claude Code is connected.")
        if report["backup"]:
            out("Done: copy of your old settings saved.")
        return 0
    out("Done: Claude Code now counts its AI calls.")
    if report["backup"]:
        out(f"Done: a copy of your old settings is saved as {backup.name}.")
    out(WHAT_IS_SENT)
    out(NEVER_SENT)
    out("Next: restart Claude Code to start.")
    return 0


def undo(*, home: Path | None = None, dry_run: bool = False, out: Callable[[str], None] = print) -> int:
    path = settings_path(home)
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    settings = _load(path)
    if settings is None:
        _damaged(out, path)
        return 1
    marker = _load_record(home) or (settings.get(MARKER) if isinstance(settings.get(MARKER), dict) else None)
    if isinstance(marker, dict):
        new = {k: v for k, v in settings.items() if k != MARKER}
        env = {k: v for k, v in (new.get("env") or {}).items() if k not in marker.get("added", [])}
        env.update({k: v for k, v in (marker.get("replaced") or {}).items()})
        if env:
            new["env"] = env
        else:
            new.pop("env", None)
        if not new and marker.get("created_file"):
            new = None
    elif backup.exists():
        new = _load(backup)
        if new is None:
            out("The saved copy of your old settings is damaged, so we changed nothing.")
            out(f"File: {backup}")
            out("Next: ask us for help and send us this file name.")
            return 1
    else:
        out("Nothing to undo: TokenHeron has not changed this tool.")
        return 0
    if dry_run:
        out("That was a preview. Nothing was changed.")
        return 0
    if new is None:
        path.unlink(missing_ok=True)
    else:
        _write(path, _dump(new))
    if backup.exists() and isinstance(marker, dict):
        backup.unlink()
    record_path(home).unlink(missing_ok=True)
    out("Undone. Claude Code is back as before.")
    out("Next: restart Claude Code.")
    return 0


# The older flag names keep working as hidden aliases of the plain ones.
_FLAG_ALIASES = {"--dry-run": "--look-only", "--print": "--look-only", "--api-url": "--address", "--api-key": "--key",
                 "--send-text": "--include-text", "--force": "--replace", "--dir": "--folder", "--entry": "--file", "--dev-vars": "--for-worker"}


def normalise_args(argv: list[str]) -> list[str]:
    """Old flag names become the plain ones, in both `--flag value` and `--flag=value` forms."""
    result = []
    for a in argv:
        if a.startswith("--"):
            name, eq, value = a.partition("=")
            result.append(_FLAG_ALIASES.get(name, name) + eq + value)
        else:
            result.append(a)
    return result


HELP = [
    "python -m tokenheron connect <tool>",
    "  Count the AI calls of one tool you already use.",
    "  Tools: claude-code, gemini-cli, codex (preview)",
    "  What it never does: read or send what you type or what the AI answers",
    "                (unless you ask for it with --include-text).",
    "  Example:   python -m tokenheron connect claude-code",
    "  Options:   --look-only      show the change and write nothing",
    "             --yes            do not ask questions",
    "             --replace        switch settings that point somewhere else",
    "             --include-text   also send what is typed and answered, with",
    "                              secrets blanked. Off by default.",
    "             --key            your project key",
    "             --address        your dashboard address",
    "             --details        show technical detail",
    "  To undo:   python -m tokenheron connect claude-code --undo",
]


def main(argv: list[str] | None = None, *, env: Mapping[str, str] | None = None, home: Path | None = None,
         out: Callable[[str], None] = print, interactive: bool | None = None) -> int:
    from . import connect_tools as tools

    parser = argparse.ArgumentParser(prog="python -m tokenheron connect", add_help=False)
    parser.add_argument("tool", nargs="?")
    parser.add_argument("--look-only", action="store_true")
    parser.add_argument("--undo", action="store_true")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--include-text", action="store_true")
    parser.add_argument("--address")
    parser.add_argument("--key")
    parser.add_argument("--help", action="store_true")
    args = parser.parse_args(normalise_args(sys.argv[1:] if argv is None else argv))
    if args.help:
        for line in HELP:
            out(line)
        return 0
    if args.tool not in ("claude-code", "gemini-cli", "codex"):
        out(f"We do not know a tool called {args.tool}." if args.tool else "Which tool? Pick one of: claude-code, gemini-cli, codex (preview).")
        out("Next: python -m tokenheron connect claude-code")
        return 2
    tty = (sys.stdin.isatty() if interactive is None else interactive)
    undoers = {"claude-code": undo, "gemini-cli": tools.undo_gemini, "codex": tools.undo_codex}
    connectors = {"claude-code": connect, "gemini-cli": tools.connect_gemini, "codex": tools.connect_codex}
    if args.undo:
        return undoers[args.tool](home=home, dry_run=args.look_only, out=out)
    cfg = load_config({"api_url": args.address, "api_key": args.key}, env=os.environ if env is None else env, home=home)
    key, url = cfg.api_key, cfg.api_url
    if not key:
        if not tty:
            out("We need your project key and did not find one.")
            out("Next: python -m tokenheron login")
            return 1
        import getpass

        key = getpass.getpass("Paste your project key (it is hidden as you type): ").strip()
        if not key:
            return 1
    ask = (lambda q: input(q).strip().lower() in ("y", "yes")) if tty else None
    return connectors[args.tool](url, key, home=home, dry_run=args.look_only, force=args.replace, yes=args.yes, send_text=args.include_text,
                                 details=args.details, ask=ask, out=out)
