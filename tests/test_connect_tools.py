"""`connect gemini-cli`, `connect codex` (preview) and `capture-otlp`. Every test uses a temporary home, never the real one."""

import base64
import gzip
import json
import urllib.request

import pytest

from agent_memory import capture_otlp, connect as cc, connect_tools as ct

URL = "http://127.0.0.1:8000"
KEY = "mcm_secretkey123"


def quiet(lines=None):
    return lines.append if lines is not None else (lambda _l: None)


def gread(home):
    return json.loads(ct.gemini_path(home).read_text(encoding="utf8"))


def gseed(home, data):
    ct.gemini_path(home).parent.mkdir(parents=True)
    ct.gemini_path(home).write_text(json.dumps(data), encoding="utf8")


def test_gemini_merge_keeps_other_keys_backs_up_and_masks_the_key(tmp_path):
    gseed(tmp_path, {"theme": "dark", "telemetry": {"useCollector": True}})
    lines = []
    assert ct.connect_gemini(URL, KEY, home=tmp_path, out=quiet(lines)) == 0
    got = gread(tmp_path)
    assert got["theme"] == "dark" and got["telemetry"]["useCollector"] is True
    assert got["telemetry"] == {"useCollector": True, "enabled": True, "target": "local", "otlpEndpoint": URL + "/v1/otlp",
                                "otlpProtocol": "http", "otlpHeaders": "x-api-key=" + KEY, "logPrompts": False}
    assert json.loads(ct.gemini_path(tmp_path).with_name("settings.json.tokenheron-backup").read_text(encoding="utf8")) == {
        "theme": "dark", "telemetry": {"useCollector": True}}
    text = "\n".join(lines)
    assert KEY not in text and str(ct.gemini_path(tmp_path)) in text and "slightly off" in text
    assert KEY not in (tmp_path / ".tokenheron" / ct.GEMINI_RECORD).read_text(encoding="utf8")  # the record names keys, never the secret


def test_gemini_send_text_is_the_only_way_to_log_prompts(tmp_path):
    assert ct.connect_gemini(URL, KEY, home=tmp_path, send_text=True, out=quiet()) == 0
    block = gread(tmp_path)["telemetry"]
    assert block["logPrompts"] is True and block["otlpHeaders"] == f"x-api-key={KEY},x-mcm-send-text=true"


def test_gemini_dry_run_second_run_and_conflicts(tmp_path):
    assert ct.connect_gemini(URL, KEY, home=tmp_path, dry_run=True, out=quiet()) == 0
    assert not ct.gemini_path(tmp_path).exists()
    assert ct.connect_gemini(URL, KEY, home=tmp_path, out=quiet()) == 0
    lines = []
    assert ct.connect_gemini(URL, KEY, home=tmp_path, out=quiet(lines)) == 0 and "Already connected" in lines[0]
    other = tmp_path / "h2"
    gseed(other, {"telemetry": {"otlpEndpoint": "http://elsewhere:4318", "enabled": False}})
    assert ct.connect_gemini(URL, KEY, home=other, out=quiet()) == 1
    assert gread(other)["telemetry"]["otlpEndpoint"] == "http://elsewhere:4318"
    assert ct.connect_gemini(URL, KEY, home=other, ask=lambda q: True, out=quiet()) == 0
    assert gread(other)["telemetry"]["otlpEndpoint"] == URL + "/v1/otlp"


def test_gemini_undo_puts_back_the_users_own_values_and_deletes_a_created_file(tmp_path):
    gseed(tmp_path, {"theme": "dark", "telemetry": {"enabled": False, "keep": 1}})
    assert ct.connect_gemini(URL, KEY, home=tmp_path, force=True, out=quiet()) == 0
    assert ct.undo_gemini(home=tmp_path, dry_run=True, out=quiet()) == 0 and gread(tmp_path)["telemetry"]["enabled"] is True
    assert ct.undo_gemini(home=tmp_path, out=quiet()) == 0
    assert gread(tmp_path) == {"theme": "dark", "telemetry": {"enabled": False, "keep": 1}}
    fresh = tmp_path / "h3"
    assert ct.connect_gemini(URL, KEY, home=fresh, out=quiet()) == 0
    assert ct.undo_gemini(home=fresh, out=quiet()) == 0 and not ct.gemini_path(fresh).exists()
    assert not (fresh / ".tokenheron" / ct.GEMINI_RECORD).exists()


def test_gemini_broken_settings_are_left_alone(tmp_path):
    ct.gemini_path(tmp_path).parent.mkdir(parents=True)
    ct.gemini_path(tmp_path).write_text("{nope", encoding="utf8")
    assert ct.connect_gemini(URL, KEY, home=tmp_path, out=quiet()) == 1
    assert ct.gemini_path(tmp_path).read_text(encoding="utf8") == "{nope"
    gseed(tmp_path / "x", {"telemetry": "on"})
    assert ct.connect_gemini(URL, KEY, home=tmp_path / "x", out=quiet()) == 1


def test_main_dispatches_the_three_tools_with_the_same_flags(tmp_path):
    lines = []
    env = {"TOKENHERON_API_KEY": KEY, "TOKENHERON_API_URL": URL}
    assert cc.main(["gemini-cli", "--dry-run"], env=env, home=tmp_path, out=quiet(lines), interactive=False) == 0
    assert not ct.gemini_path(tmp_path).exists()
    assert cc.main(["gemini-cli"], env=env, home=tmp_path, out=quiet(), interactive=False) == 0
    assert cc.main(["gemini-cli", "--undo"], env=env, home=tmp_path, out=quiet(), interactive=False) == 0
    assert cc.main(["codex"], env={}, home=tmp_path, out=quiet(lines), interactive=False) == 1
    assert cc.main(["codex", "--api-key", KEY, "--api-url", URL], env={}, home=tmp_path, out=quiet(lines), interactive=False) == 0
    assert cc.main(["codex", "--undo"], env={}, home=tmp_path, out=quiet(), interactive=False) == 0
    assert KEY not in "\n".join(lines)


def cseed(home, text):
    ct.codex_path(home).parent.mkdir(parents=True)
    ct.codex_path(home).write_bytes(text.encode("utf8"))


def test_codex_appends_a_marked_block_records_it_and_undo_removes_exactly_that(tmp_path):
    original = 'model = "gpt-5"\r\n\r\n[profiles.fast]\r\nmodel = "x"\r\n'
    cseed(tmp_path, original)
    lines = []
    assert ct.connect_codex(URL, KEY, home=tmp_path, out=quiet(lines)) == 0
    text = ct.codex_path(tmp_path).read_bytes().decode("utf8")
    assert text.startswith(original) and ct.CODEX_BEGIN in text and "[otel]" in text
    assert f'endpoint = "{URL}/v1/otlp/v1/logs"' in text and 'protocol = "json"' in text and f'"x-api-key" = "{KEY}"' in text
    shown = "\n".join(lines)
    assert KEY not in shown and ct.CODEX_PREVIEW in shown
    assert ct.codex_path(tmp_path).with_name("config.toml.tokenheron-backup").read_bytes().decode("utf8") == original
    assert json.loads((tmp_path / ".tokenheron" / ct.CODEX_RECORD).read_text(encoding="utf8"))["appended"] == text[len(original):]
    again = []
    assert ct.connect_codex(URL, KEY, home=tmp_path, out=quiet(again)) == 0 and "Already connected" in again[0]
    assert ct.undo_codex(home=tmp_path, out=quiet()) == 0
    assert ct.codex_path(tmp_path).read_bytes().decode("utf8") == original
    assert not (tmp_path / ".tokenheron" / ct.CODEX_RECORD).exists()


def test_codex_creates_and_removes_its_own_file_and_dry_run_writes_nothing(tmp_path):
    assert ct.connect_codex(URL, KEY, home=tmp_path, dry_run=True, out=quiet()) == 0 and not ct.codex_path(tmp_path).exists()
    assert ct.connect_codex(URL, KEY, home=tmp_path, out=quiet()) == 0 and ct.codex_path(tmp_path).exists()
    assert ct.undo_codex(home=tmp_path, out=quiet()) == 0 and not ct.codex_path(tmp_path).exists()
    assert ct.undo_codex(home=tmp_path, out=quiet()) == 0  # nothing to undo is not an error


@pytest.mark.parametrize("existing", ['[otel]\nexporter = "none"\n', 'a = 1\n[otel.exporter]\nx = 1\n', 'otel = { exporter = "none" }\n'])
def test_codex_refuses_when_an_otel_table_exists_and_prints_what_to_add(tmp_path, existing):
    cseed(tmp_path, existing)
    lines = []
    assert ct.connect_codex(URL, KEY, home=tmp_path, force=True, out=quiet(lines)) == 1
    assert ct.codex_path(tmp_path).read_text(encoding="utf8") == existing and not (tmp_path / ".tokenheron").exists()
    shown = "\n".join(lines)
    assert "[otel]" in shown and "otlp-http" in shown and KEY not in shown


def test_codex_undo_will_not_touch_a_block_the_user_edited(tmp_path):
    assert ct.connect_codex(URL, KEY, home=tmp_path, out=quiet()) == 0
    path = ct.codex_path(tmp_path)
    path.write_text(path.read_text(encoding="utf8").replace('"json"', '"binary"'), encoding="utf8")
    assert ct.undo_codex(home=tmp_path, out=quiet()) == 1 and '"binary"' in path.read_text(encoding="utf8")


def _post(url, body, headers):
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status


def test_capture_sink_writes_lines_without_secret_headers_and_decodes_what_it_can(tmp_path):
    from pathlib import Path

    fixtures = Path(__file__).parent / "fixtures"
    out = tmp_path / "cap.jsonl"
    server = capture_otlp.make_server(out, 0)
    assert server.server_address[0] == "127.0.0.1"
    import threading

    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        secret = {"x-api-key": "SECRETVALUE", "authorization": "Bearer SECRETVALUE"}
        email = {"resourceLogs": [{"resource": {"attributes": [{"key": "user.email", "value": {"stringValue": "me@example.com"}}]}, "scopeLogs": []}]}
        assert _post(base + "/v1/logs", json.dumps(email).encode(), {"content-type": "application/json", **secret}) == 200
        assert _post(base + "/v1/logs", gzip.compress((fixtures / "otlp_claude_code_full.bin").read_bytes()),
                     {"content-type": "application/x-protobuf", "content-encoding": "gzip"}) == 200
        assert _post(base + "/v1/metrics", b"\x01\x02\x03", {"content-type": "application/x-protobuf"}) == 200
    finally:
        server.shutdown()
        server.server_close()
    text = out.read_text(encoding="utf8")
    assert "SECRETVALUE" not in text and "me@example.com" not in text and "x-api-key" not in text
    a, b, c = (json.loads(line) for line in text.splitlines())
    assert a["decoded"]["resourceLogs"][0]["resource"]["attributes"][0]["value"] == {"stringValue": "[removed]"}
    assert b["decoded"]["resourceLogs"][0]["scopeLogs"][0]["logRecords"] and "body_base64" not in b
    assert base64.b64decode(c["body_base64"]) == b"\x01\x02\x03" and c["path"] == "/v1/metrics"
