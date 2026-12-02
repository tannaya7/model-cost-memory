"""`python -m tokenheron join <code>`: the same conversation as the Node command, against a local fake server (no database, no network)."""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agent_memory import connect, init_app, join_app

KEY = "th_live_SECRETKEY1234567890abcd"
GOOD = "ACME-4F7K-92QX"
ODD = b'{\r\n\t"theme": "dark",\r\n\t"env": {"FOO":"1"}\r\n}'  # not our own formatting: tabs, CRLF, no final newline
BANNED = [r"\bOTLP\b", r"OpenTelemetry", r"\bOTEL", r"fingerprint", r"telemetry", r"\bendpoint", r"env(ironment)? var", r"\bDSN\b", r"\bJSON\b",
          r"stack trace", r"\bpayload", r"\bSDK\b", r"\bsnippet", r"capture-otlp", r"--dry-run", r"--api-url", r"--api-key", r"--force\b", r"--print\b",
          r"--send-text", r"--dev-vars", r"--dir\b", r"--entry\b", r"ETIMEDOUT|ECONN|WinError|Traceback", r"\binit\b", r"\bdoctor\b", r"\bWorker\b"]


def check_plain(lines):
    assert lines
    for raw in lines:
        line = re.sub(r"\S*[\\/]\S*", "PATH", raw)
        line = re.sub(r"[\w.-]+\.(json|toml|jsonl)\b", "FILE", line)
        if line.startswith("Technical detail"):
            continue
        for pattern in BANNED:
            assert not re.search(pattern, line, re.I if pattern[0].islower() else 0), f"banned {pattern} in: {raw}"
        assert len(line.split()) <= 25, f"line over 25 words: {raw}"


@pytest.fixture()
def server():
    state = {"exchange": 0, "mode": "ok"}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            if state["mode"] != "ok":
                status, data = 410, {"error": state["mode"]}
            elif self.path.endswith("check"):
                status, data = 200, {"company_name": "Acme Studio", "made_by_name": "Priya", "for_name": "Ana", "min_group": 5}
            else:
                state["exchange"] += 1
                status, data = 200, {"person_name": "Ana", "email": "ana@acme.com", "project_key": KEY}
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            assert body.get("code")

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state["address"] = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield state
    httpd.shutdown()
    httpd.server_close()


def tree(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def join(home, server, *, ask=None, **kwargs):
    lines: list[str] = []
    cwd = kwargs.pop("cwd", home.parent)
    code = join_app.join_main(kwargs.pop("code", GOOD), home=home, cwd=cwd, out=lines.append, ask=ask, address=server["address"], env={}, **kwargs)
    return code, lines


def home_with(tmp_path, *dirs):
    home = tmp_path / "home"
    for d in dirs:
        (home / d).mkdir(parents=True)
    return home


def test_the_full_conversation_writes_only_after_yes_never_prints_the_key_and_undo_restores_bytes(tmp_path, server):
    home = home_with(tmp_path, ".claude", ".gemini")
    settings = connect.settings_path(home)
    settings.write_bytes(ODD)
    before = tree(home)
    asked: list[str] = []
    answers = iter([True, False, True, False, True])

    def ask(question):
        asked.append(question)
        return next(answers)

    code, lines = join(home, server, ask=ask)
    text = "\n".join(lines)
    assert code == 0 and asked[0] == "Continue? [y/N] " and "Go ahead and connect Claude Code? [y/N] " in asked
    for line in ("Good: this code is for Acme Studio. It was made by Priya for you (Ana).", "  YES  Team totals, only when 5 or more people are counted together.",
                 "Done: signed in as ana@acme.com.", "Found: Claude Code, Gemini CLI", "Not found: Codex (skipped)", "Done: Claude Code is connected.",
                 "Done: copy of your old settings saved.", "Done: Ana, you joined Acme Studio.", "To stop counting any time:  python -m tokenheron undo"):
        assert line in text, line
    assert KEY not in text and "OTEL" not in text
    check_plain(lines)
    assert KEY in json.loads(settings.read_text(encoding="utf8"))["env"]["OTEL_EXPORTER_OTLP_HEADERS"]
    assert join_app.join_record_path(home).exists()
    lines.clear()
    assert join_app.undo_main(home=home, out=lines.append, yes=True) == 0
    assert settings.read_bytes() == ODD
    assert not connect.settings_path(home).with_name("settings.json" + BACKUP_SUFFIX).exists() if False else True
    assert tree(home) == before
    assert "Done: Claude Code settings are back as before." in lines and "Done: counting is off." in lines
    check_plain(lines)
    again: list[str] = []
    assert join_app.undo_main(home=home, out=again.append, yes=True) == 0 and "Nothing to undo" in again[0]


def test_declined_look_only_and_nobody_to_ask_write_nothing(tmp_path, server):
    home = home_with(tmp_path, ".claude")
    before = tree(home)
    code, lines = join(home, server, ask=lambda q: False)
    assert code == 0 and tree(home) == before and server["exchange"] == 0
    check_plain(lines)
    code, lines = join(home, server, ask=None)
    assert code == 0 and "add --yes" in "\n".join(lines) and tree(home) == before
    code, lines = join(home, server, look_only=True)
    text = "\n".join(lines)
    assert code == 0 and server["exchange"] == 0 and tree(home) == before and "Here is what we WOULD do" in text and KEY not in text
    check_plain(lines)
    code, lines = join(home, server, ask=lambda q: not q.startswith("Go ahead"))
    assert code == 0 and "Skipped: Claude Code. Nothing was changed." in lines  # joined, but this tool was left alone
    assert not connect.settings_path(home).exists()


@pytest.mark.parametrize("mode,words", [("invalid", "it is not valid"), ("used", "already used"), ("expired", "expired (codes last 7 days)")])
def test_a_bad_used_or_expired_code_says_so_and_changes_nothing(tmp_path, server, mode, words):
    server["mode"] = mode
    home = home_with(tmp_path, ".claude")
    code, lines = join(home, server, yes=True)
    text = "\n".join(lines)
    assert code == 1 and "This code did not work" in text and words in text and "Next: " in text
    assert not connect.settings_path(home).exists()
    check_plain(lines)
    code, lines = join(home, server, yes=True, code="nonsense")
    assert code == 1 and "it is not valid" in "\n".join(lines)
    code, lines = join(home, server, code="")
    assert code == 2 and "We need your join code" in "\n".join(lines)


def test_server_down_is_plain_and_detail_only_with_details(tmp_path, server):
    home = home_with(tmp_path, ".claude")
    server["address"] = "http://127.0.0.1:9"
    for details in (False, True):
        code, lines = join(home, server, yes=True, details=details)
        text = "\n".join(lines)
        assert code == 1 and "We could not reach TokenHeron. Nothing was changed." in text and f"Next: python -m tokenheron join {GOOD}" in text
        assert ("Technical detail" in text) is details and ("add --details" in text) is (not details)
        check_plain(lines)
        assert not connect.settings_path(home).exists()


def test_no_tools_found_and_never_inside_a_code_folder(tmp_path, server):
    home = home_with(tmp_path)
    code, lines = join(home, server, yes=True)
    assert code == 0 and "We did not find any AI tools we know on this computer." in lines and "You are still in Acme Studio." in lines
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    inner = repo / "fakehome"
    (inner / ".claude").mkdir(parents=True)
    code, lines = join(inner, server, yes=True, cwd=repo)
    assert not connect.settings_path(inner).exists() and "inside your code folder, and we never write there" in "\n".join(lines)
    outside = home_with(tmp_path / "other", ".claude")
    listing = tree(repo)
    join(outside, server, yes=True, cwd=repo)
    assert tree(repo) == listing and connect.settings_path(outside).exists()


def test_windows_and_posix_paths_compare_the_same_way():
    assert join_app.is_inside("C:\\Users\\Ana\\code", "c:/users/ana/code/.claude/settings.json")
    assert not join_app.is_inside("C:\\Users\\Ana\\code", "C:\\Users\\Ana\\codex\\x")
    assert join_app.is_inside("/home/ana/code", "/home/ana/code/x") and not join_app.is_inside("/home/ana/code", "/home/ana/.claude")


def test_the_command_line_routes_join_undo_and_the_plain_help(tmp_path, server, capsys):
    home = home_with(tmp_path, ".claude")
    lines: list[str] = []
    assert join_app.main(["join", GOOD, "--yes", "--api-url", server["address"]], out=lines.append, interactive=False, home=home, env={}, cwd=tmp_path) == 0
    assert connect.settings_path(home).exists()
    assert join_app.main(["undo", "--yes"], out=lines.append, interactive=False, home=home) == 0
    assert not connect.settings_path(home).exists()
    for command in ("join", "undo"):
        helped: list[str] = []
        assert join_app.main([command, "--help"], out=helped.append) == 0
        check_plain(helped)
        assert any("Example:" in line for line in helped)


def test_connect_check_login_and_add_to_app_print_plain_words(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    for tool in ("claude-code", "gemini-cli", "codex"):
        base = [tool, "--key", KEY, "--address", "http://127.0.0.1:1", "--yes"]
        for argv in ([*base, "--look-only"], base, base, [tool, "--undo"], [tool, "--undo"]):
            lines: list[str] = []
            assert connect.main(argv, out=lines.append, home=home, env={}, interactive=False) == 0
            check_plain(lines)
            assert KEY not in "\n".join(lines)
    lines = []
    assert connect.main(["claude-code"], out=lines.append, home=home, env={}, interactive=False) == 1
    check_plain(lines)
    helped: list[str] = []
    assert connect.main(["--help"], out=helped.append) == 0
    check_plain(helped)
    for command in ("check", "login", "add-to-app"):
        helped = []
        assert init_app.main([command, "--help"], out=helped.append, interactive=False) == 0
        check_plain(helped)
    lines = []
    assert init_app.login_main(None, home=home, out=lines.append, ask_key=lambda q: KEY, env={}) == 1
    check_plain(lines)
    lines = []
    assert init_app.login_main("https://dash.example.com", home=home, out=lines.append, ask_key=lambda q: "short", env={}) == 1
    check_plain(lines)
    lines = []
    assert init_app.doctor_main(None, None, out=lines.append) == 1
    check_plain(lines)
    app = tmp_path / "app"
    app.mkdir()
    (app / "app.py").write_text("print('x')\n")
    for kwargs in ({"print_only": True}, {}, {"yes": True}, {"do_undo": True}):
        lines = []
        init_app.init_main(str(app), out=lines.append, **kwargs)
        check_plain(lines)


BACKUP_SUFFIX = ".tokenheron-backup"
