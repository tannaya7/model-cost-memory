"""`python -m tokenheron init` and `doctor`: the one-line setup that asks first, changes one file, and can be undone."""

from __future__ import annotations

import urllib.error

import pytest

from agent_memory import init_app
from agent_memory.init_app import BACKUP_SUFFIX, RECORD_NAME, doctor_main, init_main, plan


def run(tmp_path, *flags, entry=None):
    lines: list[str] = []
    code = init_main(str(tmp_path), entry=entry, out=lines.append, **{k: True for k in flags})
    return code, "\n".join(lines)


APP = 'import os\n\nprint("hello")\n'


def put(path, text):
    """Exact bytes: write_text would turn \n into \r\n on Windows and hide what these tests check."""
    path.write_bytes(text.encode("utf8"))


def test_print_shows_the_two_lines_and_changes_nothing(tmp_path):
    (tmp_path / "app.py").write_text(APP)
    code, text = run(tmp_path, "print_only")
    assert code == 0
    assert "import tokenheron" in text and "tokenheron.instrument()" in text and "Nothing was changed" in text and "Your own code stays as it is" in text
    assert (tmp_path / "app.py").read_text() == APP
    assert not (tmp_path / ("app.py" + BACKUP_SUFFIX)).exists()


def test_without_yes_and_nobody_to_ask_nothing_is_changed(tmp_path):
    (tmp_path / "app.py").write_text(APP)
    code, text = run(tmp_path)
    assert code == 0 and "Nothing was changed" in text
    assert (tmp_path / "app.py").read_text() == APP


def test_asking_yes_applies_and_asking_no_does_not(tmp_path):
    (tmp_path / "app.py").write_text(APP)
    lines: list[str] = []
    assert init_main(str(tmp_path), out=lines.append, ask=lambda q: False) == 0
    assert (tmp_path / "app.py").read_text() == APP
    assert init_main(str(tmp_path), out=lines.append, ask=lambda q: True) == 0
    assert (tmp_path / "app.py").read_text().startswith("import tokenheron\ntokenheron.instrument()\n")


def test_yes_adds_exactly_the_two_lines_keeps_a_backup_and_undo_restores_the_file(tmp_path):
    file = tmp_path / "app.py"
    put(file, APP)
    code, text = run(tmp_path, "yes")
    assert code == 0
    assert file.read_text() == "import tokenheron\ntokenheron.instrument()\n\nimport os\n\nprint(\"hello\")\n"
    assert (tmp_path / ("app.py" + BACKUP_SUFFIX)).read_text() == APP
    assert (tmp_path / RECORD_NAME).exists()
    assert "python -m tokenheron login" in text
    code, text = run(tmp_path, "do_undo")
    assert code == 0 and file.read_text() == APP
    assert not (tmp_path / ("app.py" + BACKUP_SUFFIX)).exists() and not (tmp_path / RECORD_NAME).exists()


def test_the_docstring_future_imports_shebang_and_a_leading_comment_block_stay_first(tmp_path):
    source = '#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n"""My app."""\nfrom __future__ import annotations\n\n# set things up\nimport os\n'
    put(tmp_path / "main.py", source)
    p = plan(tmp_path)
    assert p["ok"]
    assert p["after"] == '#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n"""My app."""\nfrom __future__ import annotations\n\nimport tokenheron\ntokenheron.instrument()\n\n# set things up\nimport os\n'
    compile(p["after"], "main.py", "exec")  # still valid Python


def test_a_decorated_first_statement_gets_the_lines_above_its_decorator(tmp_path):
    put(tmp_path / "app.py", '@decorator\ndef go():\n    pass\n')
    p = plan(tmp_path)
    assert p["after"].startswith("import tokenheron\ntokenheron.instrument()\n\n@decorator\n")
    compile(p["after"], "app.py", "exec")


def test_windows_line_endings_are_kept(tmp_path):
    (tmp_path / "app.py").write_bytes(b'import os\r\nprint(1)\r\n')
    p = plan(tmp_path)
    assert p["after"] == "import tokenheron\r\ntokenheron.instrument()\r\n\r\nimport os\r\nprint(1)\r\n"


def test_an_empty_file_and_a_docstring_only_file_still_work(tmp_path):
    put(tmp_path / "app.py", "")
    p = plan(tmp_path)
    assert p["ok"] and p["after"].startswith("import tokenheron\ntokenheron.instrument()")
    put(tmp_path / "app.py", '"""Only a docstring."""\n')
    p = plan(tmp_path)
    assert p["after"] == '"""Only a docstring."""\nimport tokenheron\ntokenheron.instrument()\n\n'


@pytest.mark.parametrize("files,entry,message", [
    ({}, None, "We could not tell which file starts your app"),
    ({"main.py": "x = 1\n", "app.py": "y = 2\n"}, None, "will not guess"),
    ({"app.py": "def broken(:\n"}, None, "has a mistake on line 1"),
])
def test_it_leaves_an_unclear_project_alone_says_why_and_shows_the_manual_lines(tmp_path, files, entry, message):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    before = {n: (tmp_path / n).read_text() for n in files}
    code, text = run(tmp_path, "yes", entry=entry)
    assert code == 1 and "We did not change anything" in text and message in text
    assert "python -m tokenheron run app.py" in text
    assert {n: (tmp_path / n).read_text() for n in files} == before
    assert not list(tmp_path.glob("*" + BACKUP_SUFFIX))


def test_several_entry_files_can_be_settled_with_entry(tmp_path):
    (tmp_path / "main.py").write_text("x = 1\n")
    (tmp_path / "app.py").write_text("y = 2\n")
    code, _ = run(tmp_path, "yes", entry="app.py")
    assert code == 0
    assert (tmp_path / "app.py").read_text().startswith("import tokenheron")
    assert (tmp_path / "main.py").read_text() == "x = 1\n"


def test_already_set_up_says_so_and_changes_nothing(tmp_path):
    source = "import tokenheron\ntokenheron.instrument()\n"
    (tmp_path / "app.py").write_text(source)
    code, text = run(tmp_path, "yes")
    assert code == 0 and "already starts TokenHeron" in text
    assert (tmp_path / "app.py").read_text() == source


def test_undo_will_not_overwrite_later_edits_unless_forced(tmp_path):
    file = tmp_path / "app.py"
    file.write_text(APP)
    run(tmp_path, "yes")
    file.write_text(file.read_text() + "# my later edit\n")
    code, text = run(tmp_path, "do_undo")
    assert code == 1 and "You edited app.py after we did" in text and "my later edit" in file.read_text()
    code, _ = run(tmp_path, "do_undo", "force")
    assert code == 0 and file.read_text() == APP


def test_nothing_to_undo_is_explained(tmp_path):
    code, text = run(tmp_path, "do_undo")
    assert code == 0 and "Nothing to undo" in text


def test_init_never_writes_a_key_anywhere(tmp_path, monkeypatch):
    monkeypatch.setenv("TOKENHERON_API_KEY", "th_live_SECRETSECRET1234")
    (tmp_path / "app.py").write_text(APP)
    run(tmp_path, "yes")
    for path in tmp_path.iterdir():
        assert "SECRETSECRET" not in path.read_text(), path.name


class FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_for(statuses, seen=None):
    def opener(request, timeout=None):
        if seen is not None:
            seen.append((request.full_url, request.get_header("Authorization")))
        status = statuses[request.full_url.rsplit("/", 1)[-1]]
        if status >= 400:
            raise urllib.error.HTTPError(request.full_url, status, "x", {}, None)
        return FakeResponse(status)
    return opener


def test_doctor_all_good_never_prints_the_key(tmp_path):
    lines: list[str] = []
    seen: list = []
    code = doctor_main("https://d.example/", "k1", opener=opener_for({"healthz": 200, "jobs": 200}, seen), out=lines.append)
    assert code == 0 and "your project key works" in "\n".join(lines)
    assert [u for u, _ in seen] == ["https://d.example/healthz", "https://d.example/v1/jobs"]
    assert seen[1][1] == "Bearer k1"
    assert "k1" not in "\n".join(lines)


def test_doctor_gives_a_plain_message_for_each_problem():
    lines: list[str] = []
    assert doctor_main("https://d.example", None, opener=opener_for({"healthz": 200, "jobs": 200}), out=lines.append) == 1
    assert "no project key saved" in "\n".join(lines)
    lines.clear()
    assert doctor_main("https://d.example", "bad", opener=opener_for({"healthz": 200, "jobs": 401}), out=lines.append) == 1
    assert "does not accept this key" in "\n".join(lines)
    lines.clear()

    def down(request, timeout=None):
        raise OSError("name not known")
    assert doctor_main("https://d.example", "k", opener=down, out=lines.append) == 1
    assert "could not reach" in "\n".join(lines)
    lines.clear()
    assert doctor_main(None, "k", opener=down, out=lines.append) == 1
    assert "no dashboard address saved" in "\n".join(lines)


def test_the_command_line_routes_init_and_doctor(tmp_path, monkeypatch):
    (tmp_path / "app.py").write_text(APP)
    lines: list[str] = []
    assert init_app.main(["init", "--print", "--dir", str(tmp_path)], out=lines.append, interactive=False) == 0
    assert "We found a Python app" in "\n".join(lines)
    assert (tmp_path / "app.py").read_text() == APP
    monkeypatch.setattr(init_app.urllib.request, "urlopen", opener_for({"healthz": 200, "jobs": 200}))
    monkeypatch.setenv("TOKENHERON_API_URL", "https://d.example")
    monkeypatch.setenv("TOKENHERON_API_KEY", "k")
    lines.clear()
    assert init_app.main(["doctor"], out=lines.append, interactive=False) == 0


# ---- login: the key typed hidden, saved where the package already looks ----
from agent_memory.init_app import clean_api_url, login_main, remove_lines, set_lines  # noqa: E402
from agent_memory.recorder_config import load_config  # noqa: E402

LOGIN_KEY = "th_live_ABCDEFGH12345678abcdefgh"
LOGIN_URL = "https://dash.example.com"


def test_login_saves_the_address_and_key_where_the_package_reads_them_and_never_prints_the_key(tmp_path):
    lines: list[str] = []
    code = login_main(LOGIN_URL, home=tmp_path, out=lines.append, ask_key=lambda q: LOGIN_KEY, env={})
    assert code == 0
    file = tmp_path / ".tokenheron" / "config"
    assert file.read_bytes().decode().replace("\r\n", "\n") == f"TOKENHERON_API_URL={LOGIN_URL}\nTOKENHERON_API_KEY={LOGIN_KEY}\n"
    cfg = load_config({}, env={}, home=tmp_path)
    assert cfg.api_url == LOGIN_URL and cfg.api_key == LOGIN_KEY
    assert LOGIN_KEY not in "\n".join(lines) and "python -m tokenheron join" in "\n".join(lines)


def test_login_keeps_other_lines_replaces_an_old_key_and_undo_removes_only_its_own(tmp_path):
    file = tmp_path / ".tokenheron" / "config"
    file.parent.mkdir()
    put(file, "# mine\nTOKENHERON_SEND_TEXT=false\nTOKENHERON_API_KEY=old_old_old_old_1\n")
    login_main(LOGIN_URL, home=tmp_path, out=lambda l: None, ask_key=lambda q: LOGIN_KEY, env={})
    text = file.read_bytes().decode().replace("\r\n", "\n")
    assert text == f"# mine\nTOKENHERON_SEND_TEXT=false\nTOKENHERON_API_KEY={LOGIN_KEY}\nTOKENHERON_API_URL={LOGIN_URL}\n"
    assert login_main(do_undo=True, home=tmp_path, out=lambda l: None, env={}) == 0
    assert file.read_bytes().decode().replace("\r\n", "\n") == "# mine\nTOKENHERON_SEND_TEXT=false\n"


def test_login_refuses_a_bad_address_or_a_bad_key_and_saves_nothing(tmp_path):
    lines: list[str] = []
    assert login_main(None, home=tmp_path, out=lines.append, ask_key=lambda q: LOGIN_KEY, env={}) == 1
    assert "need your dashboard address" in "\n".join(lines)
    assert login_main("dash.example.com", home=tmp_path, out=lambda l: None, ask_key=lambda q: LOGIN_KEY, env={}) == 1
    for bad in ("", "short", "has spaces in it ok ok ok", 'quote"key_1234567890'):
        lines.clear()
        assert login_main(LOGIN_URL, home=tmp_path, out=lines.append, ask_key=lambda q, b=bad: b, env={}) == 1, bad
        assert "does not look like a project key" in "\n".join(lines)
    assert not (tmp_path / ".tokenheron" / "config").exists()
    assert login_main(None, home=tmp_path, out=lambda l: None, ask_url=lambda q: LOGIN_URL + "/", ask_key=lambda q: LOGIN_KEY, env={}) == 0


def test_the_address_rules_and_line_helpers():
    assert clean_api_url("https://dash.example.com/") == LOGIN_URL
    assert clean_api_url("http://localhost:8000") == "http://localhost:8000"
    for bad in ("http://dash.example.com", "dash.example.com", "javascript:alert(1)", "https://a b.com", 'https://x.com"; drop', "", None):
        assert clean_api_url(bad) is None, bad
    assert set_lines("A=1\n", {"B": "2"}) == "A=1\nB=2\n"
    assert remove_lines("TOKENHERON_API_KEY=x\n") == "" and remove_lines("A=1\nTOKENHERON_API_URL=y\n") == "A=1\n"
