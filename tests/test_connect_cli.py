"""`connect claude-code`: merges telemetry settings into a settings file. Every test uses a temporary home, never the real one."""

import json

import pytest

from agent_memory import connect as cc

URL = "http://127.0.0.1:8000"
KEY = "mcm_secretkey123"


def read(home):
    return json.loads(cc.settings_path(home).read_text(encoding="utf8"))


def seed(home, data):
    path = cc.settings_path(home)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data), encoding="utf8")


def quiet(lines=None):
    return (lines.append if lines is not None else (lambda _l: None))


def test_merge_keeps_other_keys_and_writes_a_backup_first(tmp_path):
    seed(tmp_path, {"theme": "dark", "env": {"FOO": "1"}})
    lines = []
    assert cc.connect(URL, KEY, home=tmp_path, out=quiet(lines)) == 0
    got = read(tmp_path)
    assert got["theme"] == "dark" and got["env"]["FOO"] == "1"
    assert got["env"]["CLAUDE_CODE_ENABLE_TELEMETRY"] == "1" and got["env"]["OTEL_LOGS_EXPORTER"] == "otlp"
    assert got["env"]["OTEL_METRICS_EXPORTER"] == "otlp" and got["env"]["OTEL_EXPORTER_OTLP_PROTOCOL"] == "http/json"
    assert got["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == URL + "/v1/otlp"
    assert got["env"]["OTEL_EXPORTER_OTLP_HEADERS"] == "x-api-key=" + KEY
    backup = cc.settings_path(tmp_path).with_name("settings.json.tokenheron-backup")
    assert json.loads(backup.read_text(encoding="utf8")) == {"theme": "dark", "env": {"FOO": "1"}}
    text = "\n".join(lines)
    assert "restart Claude Code" in text and KEY not in text and "OTEL" not in text


def test_dry_run_writes_nothing(tmp_path):
    assert cc.connect(URL, KEY, home=tmp_path, dry_run=True, out=quiet()) == 0
    assert not cc.settings_path(tmp_path).exists()
    seed(tmp_path, {"a": 1})
    assert cc.connect(URL, KEY, home=tmp_path, dry_run=True, out=quiet()) == 0
    assert read(tmp_path) == {"a": 1} and not cc.settings_path(tmp_path).with_name("settings.json.tokenheron-backup").exists()


def test_a_second_run_changes_nothing(tmp_path):
    cc.connect(URL, KEY, home=tmp_path, out=quiet())
    first = cc.settings_path(tmp_path).read_text(encoding="utf8")
    lines = []
    assert cc.connect(URL, KEY, home=tmp_path, out=quiet(lines)) == 0
    assert cc.settings_path(tmp_path).read_text(encoding="utf8") == first and "Already connected" in lines[-1]


def test_an_otel_key_pointing_elsewhere_is_refused_asked_about_or_forced(tmp_path):
    seed(tmp_path, {"env": {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://elsewhere:4318"}})
    assert cc.connect(URL, KEY, home=tmp_path, out=quiet()) == 1  # non-interactive
    assert cc.connect(URL, KEY, home=tmp_path, ask=lambda q: False, out=quiet()) == 1
    assert read(tmp_path)["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://elsewhere:4318"
    assert cc.connect(URL, KEY, home=tmp_path, ask=lambda q: True, out=quiet()) == 0
    assert read(tmp_path)["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == URL + "/v1/otlp"
    assert cc.undo(home=tmp_path, out=quiet()) == 0
    assert read(tmp_path) == {"env": {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://elsewhere:4318"}}


def test_force_replaces_without_asking(tmp_path):
    seed(tmp_path, {"env": {"OTEL_LOGS_EXPORTER": "console"}})
    assert cc.connect(URL, KEY, home=tmp_path, force=True, out=quiet()) == 0
    assert read(tmp_path)["env"]["OTEL_LOGS_EXPORTER"] == "otlp"


def test_undo_removes_only_what_was_added(tmp_path):
    seed(tmp_path, {"env": {"FOO": "1"}, "other": True})
    cc.connect(URL, KEY, home=tmp_path, out=quiet())
    assert cc.undo(home=tmp_path, out=quiet()) == 0
    assert read(tmp_path) == {"env": {"FOO": "1"}, "other": True}


def test_undo_deletes_a_settings_file_the_connect_created(tmp_path):
    cc.connect(URL, KEY, home=tmp_path, out=quiet())
    assert cc.undo(home=tmp_path, out=quiet()) == 0
    assert not cc.settings_path(tmp_path).exists()


def test_undo_restores_the_backup_when_there_is_no_record(tmp_path):
    seed(tmp_path, {"a": 1})
    cc.connect(URL, KEY, home=tmp_path, out=quiet())
    cc.record_path(tmp_path).unlink()  # no record of what was changed: fall back to the backup
    assert cc.undo(home=tmp_path, out=quiet()) == 0
    assert read(tmp_path) == {"a": 1}


def test_claudes_own_settings_file_gets_only_the_telemetry_variables(tmp_path):
    seed(tmp_path, {"a": 1})
    cc.connect(URL, KEY, home=tmp_path, out=quiet())
    data = read(tmp_path)
    assert set(data) == {"a", "env"}  # no marker key of ours inside Claude's file
    assert cc.record_path(tmp_path).exists() and "_mcm" not in data
    assert cc.undo(home=tmp_path, out=quiet()) == 0
    assert not cc.record_path(tmp_path).exists()


def test_a_marker_written_inside_settings_by_an_earlier_version_is_moved_out(tmp_path):
    seed(tmp_path, {"env": {"CLAUDE_CODE_ENABLE_TELEMETRY": "1"}, "_mcm": {"added": ["CLAUDE_CODE_ENABLE_TELEMETRY"], "replaced": {}, "created_env": True, "created_file": False}})
    cc.connect(URL, KEY, home=tmp_path, out=quiet())
    assert "_mcm" not in read(tmp_path)
    assert "CLAUDE_CODE_ENABLE_TELEMETRY" in json.loads(cc.record_path(tmp_path).read_text(encoding="utf8"))["added"]


def test_a_broken_settings_file_is_left_alone(tmp_path):
    path = cc.settings_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("{ nope", encoding="utf8")
    assert cc.connect(URL, KEY, home=tmp_path, out=quiet()) == 1
    assert path.read_text(encoding="utf8") == "{ nope"


def test_main_takes_the_key_from_the_environment_and_refuses_without_one(tmp_path):
    assert cc.main(["claude-code"], env={}, home=tmp_path, out=quiet(), interactive=False) == 1
    assert not cc.settings_path(tmp_path).exists()
    env = {"TOKENHERON_API_URL": "http://x.test/", "TOKENHERON_API_KEY": KEY}
    assert cc.main(["claude-code"], env=env, home=tmp_path, out=quiet(), interactive=False) == 0
    assert read(tmp_path)["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://x.test/v1/otlp"
    assert cc.main(["claude-code", "--undo"], env=env, home=tmp_path, out=quiet(), interactive=False) == 0


def test_send_text_opts_in_on_both_sides(tmp_path):
    cc.connect(URL, KEY, home=tmp_path, send_text=True, out=quiet())
    env = read(tmp_path)["env"]
    assert env["OTEL_LOG_USER_PROMPTS"] == "1" and env["OTEL_EXPORTER_OTLP_HEADERS"].endswith("x-mcm-send-text=true")


@pytest.mark.parametrize("bad", ["[]", '"x"'])
def test_settings_that_are_not_an_object_are_left_alone(tmp_path, bad):
    path = cc.settings_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(bad, encoding="utf8")
    assert cc.connect(URL, KEY, home=tmp_path, out=quiet()) == 1
