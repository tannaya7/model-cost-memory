"""`connect gemini-cli` and `connect codex` (preview): the same safety rules as `connect claude-code` (see connect.py).

Gemini CLI: merges a `telemetry` block into ~/.gemini/settings.json. The official page names `.gemini/settings.json`; the CLI
commonly also reads the one in the home folder, so that is where this writes (said plainly in the output). The block is
{enabled, target: "local", otlpEndpoint, otlpProtocol: "http", otlpHeaders, logPrompts}. logPrompts is false unless --send-text.
Backup first, masked diff, a differing existing telemetry value is refused without --force, every other key is kept. What was added
or replaced is recorded in ~/.tokenheron/gemini-cli-connect.json, never inside Gemini's own file.

Codex: PREVIEW. Codex config is TOML and no TOML writer is available here, so a clearly marked `[otel]` block is only APPENDED when the
file has no otel table at all (otherwise nothing is written and the block to add by hand is printed). The exact appended text is
recorded in ~/.tokenheron/codex-connect.json so --undo removes exactly that. NOT CONFIRMED: the event and field names Codex emits, so there
is no Codex mapper: its events are received and counted as skipped until a real sample confirms the names.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from .connect import ALREADY, BACKUP_SUFFIX, _damaged, _diff, _dump, _load, _mask, _preview_lines, _review, _write

GEMINI_RECORD = "gemini-cli-connect.json"
CODEX_RECORD = "codex-connect.json"
GEMINI_NOTICE = ("What is sent: call counts, model and timing. Never what you type.",
                 "Some Gemini counts may be slightly off; we will say if so.")
CODEX_PREVIEW = "Codex support is a preview: your calls will arrive but may not be counted until we confirm the format."
CODEX_BEGIN = "# >>> tokenheron (preview) >>>"
CODEX_END = "# <<< tokenheron (preview) <<<"
_OTEL_TABLE = re.compile(r"(?m)^\s*(\[\s*otel\s*[.\]]|otel\s*[.=])")


def _record(name: str, home: Path | None) -> Path:
    return (home if home is not None else Path.home()) / ".tokenheron" / name


def gemini_path(home: Path | None = None) -> Path:
    return (home if home is not None else Path.home()) / ".gemini" / "settings.json"


def codex_path(home: Path | None = None) -> Path:
    return (home if home is not None else Path.home()) / ".codex" / "config.toml"


def wanted_telemetry(url: str, key: str, send_text: bool = False) -> dict:
    return {
        "enabled": True, "target": "local", "otlpEndpoint": url.rstrip("/") + "/v1/otlp", "otlpProtocol": "http",
        "otlpHeaders": f"x-api-key={key}" + (",x-mcm-send-text=true" if send_text else ""), "logPrompts": bool(send_text),
    }


def connect_gemini(url: str, key: str, *, home: Path | None = None, dry_run: bool = False, force: bool = False,
                   send_text: bool = False, ask: Callable[[str], bool] | None = None, out: Callable[[str], None] = print,
                   yes: bool = False, details: bool = False, in_join: bool = False, offer_exact: bool = False,
                   report: dict | None = None) -> int:
    report = report if report is not None else {}
    path = gemini_path(home)
    settings = _load(path)
    block = settings.get("telemetry") if settings is not None else None
    if settings is None or (block is not None and not isinstance(block, dict)):
        _damaged(out, path)
        report["outcome"] = "blocked"
        return 1
    existing, wanted = dict(block or {}), wanted_telemetry(url, key, send_text)
    conflicts = {k: existing[k] for k, v in wanted.items() if k in existing and existing[k] != v}
    if conflicts:
        out("Gemini CLI already sends its usage somewhere else.")
        out("Switching it to TokenHeron would replace that. We keep a copy so undo can put it back.")
        if not force and not (ask is not None and ask("Switch it to TokenHeron? You can undo this any time. [y/N] ")):
            out("Nothing was changed." + ("" if ask is not None else " To switch anyway, run the same command with --replace."))
            report["outcome"] = "blocked"
            return 1
    new = {**settings, "telemetry": {**existing, **wanted}}
    if new == settings:
        out(ALREADY)
        report["outcome"] = "already"
        return 0
    old = _load(_record(GEMINI_RECORD, home)) or {}
    added = [k for k in wanted if k not in existing]
    record = {
        "added": sorted(set(old.get("added", [])) | set(added)),
        "replaced": {**conflicts, **old.get("replaced", {})},
        "created_block": bool(old.get("created_block", block is None)),
        "created_file": bool(old.get("created_file", not path.exists())),
    }
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    verdict = _review("Gemini CLI", "gemini-cli", _preview_lines("Gemini CLI", path, path.exists(), len(added) + len(conflicts), backup.name, send_text),
                      _diff(settings, new, key, "settings.json"), out=out, ask=ask, yes=yes, dry_run=dry_run, details=details, offer_exact=offer_exact)
    report["outcome"] = "connected" if verdict == "go" else verdict
    if verdict != "go":
        return 0
    if path.exists() and not backup.exists():
        _write(backup, path.read_text(encoding="utf8"))
    _write(path, _dump(new))
    _write(_record(GEMINI_RECORD, home), _dump(record))
    report["backup"] = backup.exists()
    if in_join:
        out("Done: Gemini CLI is connected.")
        if report["backup"]:
            out("Done: copy of your old settings saved.")
        return 0
    out("Done: Gemini CLI now counts its AI calls.")
    if report["backup"]:
        out(f"Done: a copy of your old settings is saved as {backup.name}.")
    for line in GEMINI_NOTICE:
        out(line)
    out("Next: restart Gemini CLI to start.")
    return 0


def undo_gemini(*, home: Path | None = None, dry_run: bool = False, out: Callable[[str], None] = print) -> int:
    path = gemini_path(home)
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    settings = _load(path)
    if settings is None:
        _damaged(out, path)
        return 1
    rec = _load(_record(GEMINI_RECORD, home)) or None
    if rec is not None:
        new = dict(settings)
        block = {k: v for k, v in (new.get("telemetry") or {}).items() if k not in rec.get("added", [])}
        block.update(rec.get("replaced") or {})
        if block:
            new["telemetry"] = block
        else:
            new.pop("telemetry", None)
        if not new and rec.get("created_file"):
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
    if backup.exists() and rec is not None:
        backup.unlink()
    _record(GEMINI_RECORD, home).unlink(missing_ok=True)
    out("Undone. Gemini CLI is back as before.")
    out("Next: restart Gemini CLI.")
    return 0


def codex_block(url: str, key: str, send_text: bool = False) -> str:
    """The TOML text to add (without any surrounding blank line)."""
    headers = f'"x-api-key" = "{key}"' + (', "x-mcm-send-text" = "true"' if send_text else "")
    endpoint = url.rstrip("/") + "/v1/otlp/v1/logs"
    return (f"{CODEX_BEGIN}\n[otel]\nexporter = {{ otlp-http = {{ endpoint = \"{endpoint}\", protocol = \"json\", "
            f"headers = {{ {headers} }} }} }}\n{CODEX_END}\n")


def connect_codex(url: str, key: str, *, home: Path | None = None, dry_run: bool = False, force: bool = False,
                  send_text: bool = False, ask: Callable[[str], bool] | None = None, out: Callable[[str], None] = print,
                  yes: bool = False, details: bool = False, in_join: bool = False, offer_exact: bool = False,
                  report: dict | None = None) -> int:
    report = report if report is not None else {}
    path = codex_path(home)
    try:
        text = path.read_bytes().decode("utf8") if path.exists() else ""
    except (OSError, UnicodeDecodeError):
        _damaged(out, path)
        report["outcome"] = "blocked"
        return 1
    block = codex_block(url, key, send_text)
    if CODEX_BEGIN in text and _load(_record(CODEX_RECORD, home)):
        out(ALREADY)
        out(CODEX_PREVIEW)
        report["outcome"] = "already"
        return 0
    if _OTEL_TABLE.search(text):
        out("Codex already has a usage setting and allows only one. We did not change it.")
        out(f"File: {path}")
        out("Next: add these lines yourself (shown below).")
        out(_mask(block, key))
        out(CODEX_PREVIEW)
        report["outcome"] = "blocked"
        return 1
    appended = ("" if not text or text.endswith("\n") else "\n") + ("\n" if text else "") + block
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    verdict = _review("Codex", "codex", _preview_lines("Codex", path, path.exists(), len(block.splitlines()), backup.name, send_text) + [CODEX_PREVIEW],
                      _mask("\n".join("+" + line for line in appended.splitlines()), key), out=out, ask=ask, yes=yes, dry_run=dry_run,
                      details=details, offer_exact=offer_exact)
    report["outcome"] = "connected" if verdict == "go" else verdict
    if verdict != "go":
        return 0
    created_file = not path.exists()
    if path.exists() and not backup.exists():
        _write(backup, text)
    _write(path, text + appended)
    _write(_record(CODEX_RECORD, home), _dump({"appended": appended, "created_file": created_file}))
    report["backup"] = backup.exists()
    if in_join:
        out("Done (preview): Codex is connected.")
        if report["backup"]:
            out("Done: copy of your old settings saved.")
        return 0
    out("Done (preview): Codex now sends its call counts.")
    if report["backup"]:
        out(f"Done: a copy of your old settings is saved as {backup.name}.")
    out("Next: restart Codex.")
    return 0


def undo_codex(*, home: Path | None = None, dry_run: bool = False, out: Callable[[str], None] = print) -> int:
    path = codex_path(home)
    rec = _load(_record(CODEX_RECORD, home)) or None
    if rec is None or not isinstance(rec.get("appended"), str):
        out("Nothing to undo: TokenHeron has not changed this tool.")
        return 0
    try:
        text = path.read_bytes().decode("utf8") if path.exists() else ""
    except (OSError, UnicodeDecodeError):
        _damaged(out, path)
        return 1
    if rec["appended"] not in text:
        out("You edited what we added, so we did not touch it.")
        out(f"Next: delete the lines marked TokenHeron in {path} yourself.")
        return 1
    rest = text.replace(rec["appended"], "", 1)
    if dry_run:
        out("That was a preview. Nothing was changed.")
        return 0
    if not rest.strip() and rec.get("created_file"):
        path.unlink(missing_ok=True)
    else:
        _write(path, rest)
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    backup.unlink(missing_ok=True)
    _record(CODEX_RECORD, home).unlink(missing_ok=True)
    out("Undone. Codex is back as before.")
    out("Next: restart Codex.")
    return 0
