"""The finished command line (sdk/js/src/join.js) against the REAL server: a local uvicorn on a throwaway port, the real database, a fake
home folder. The whole conversation must complete, the seat project must exist afterwards, `undo` must put the settings back byte for
byte, and a used or wrong code must be explained in plain words. Skipped when Node is not installed."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from sqlalchemy import text

from agent_memory.security import hash_key

from ._join_helpers import mint, world

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "sdk" / "js" / "src" / "cli.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")

OLD_SETTINGS = '{\n  "theme": "dark",\n  "env": {"KEEP_ME": "1"}\n}\n'


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


@pytest.fixture
def server(migrated_url, tmp_path):
    """The real app on 127.0.0.1 on a free port, using the test database."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("TOKENHERON_")}
    env.update(DATABASE_URL=migrated_url, PUBLIC_URL=f"http://127.0.0.1:{port}", DEV_LOGIN="false")
    log = open(tmp_path / "server.log", "wb")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "agent_memory.api:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(240):
            try:
                if urllib.request.urlopen(base + "/healthz", timeout=1).status == 200:
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        else:
            pytest.fail("the local server did not start: " + (tmp_path / "server.log").read_text(errors="replace")[-1500:])
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


def run_cli(home: Path, *args: str):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TOKENHERON_")}
    env.update(HOME=str(home), USERPROFILE=str(home))
    done = subprocess.run(["node", str(CLI), *args], cwd=home, env=env, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    return done.returncode, done.stdout + done.stderr


async def test_the_command_line_joins_a_real_server_and_undo_puts_everything_back(client, session, server, tmp_path):
    org, ids, g = await world(client, session)
    code = await mint(client, org, "member")
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    settings = home / ".claude" / "settings.json"
    settings.write_text(OLD_SETTINGS, encoding="utf8", newline="")
    before = settings.read_bytes()

    # look only: it talks to the server (check) but changes nothing, here or there
    rc, out = run_cli(home, "join", code, "--look-only", "--address", server)
    assert rc == 0, out
    assert "Good: this code is for Acme" in out and "That was a preview. Nothing was changed." in out
    assert settings.read_bytes() == before and not (home / ".tokenheron").exists()
    assert (await session.execute(text("SELECT used_at IS NULL FROM join_codes"))).scalar_one() is True  # the preview did not use the code

    rc, out = run_cli(home, "join", code, "--yes", "--address", server)
    assert rc == 0, out
    assert "Good: this code is for Acme" in out and "Step 1 of 3: signing in" in out and "Done: signed in as member@example.com." in out
    assert "Found: Claude Code" in out and "joined Acme" in out
    record = json.loads((home / ".tokenheron" / "join.json").read_text(encoding="utf8"))
    key = record["key"]
    assert key.startswith("th_live_") and key not in out  # the key is written for the tool, never printed
    assert key in settings.read_text(encoding="utf8") and "KEEP_ME" in settings.read_text(encoding="utf8")
    assert not list(Path(tmp_path).glob("*.json"))  # nothing written next to the test; only the home folder changed

    await session.rollback()
    seat = (await session.execute(text("SELECT api_key_hash, contributes_to_team_id::text, organisation_id IS NULL, kind FROM projects WHERE kind = 'seat'"))).one()
    assert seat == (hash_key(key), g["platform"], True, "seat")  # counted toward the member's group only, a private project
    assert (await session.execute(text("SELECT count(*) FROM org_events WHERE action = 'usage_counted_via_join'"))).scalar_one() == 1

    rc, out = run_cli(home, "join", code, "--yes", "--address", server)  # the same code again
    assert rc == 1 and "This code did not work: it was already used." in out and "ask your admin for a new code" in out
    rc, out = run_cli(home, "join", "ZZZZ-ZZZZ-ZZZZ", "--yes", "--address", server)
    assert rc == 1 and "This code did not work: it is not valid." in out

    rc, out = run_cli(home, "undo", "--yes")
    assert rc == 0, out
    assert "Done: counting is off." in out
    assert settings.read_bytes() == before  # byte for byte
    assert not (home / ".tokenheron" / "join.json").exists()


async def test_the_command_line_says_so_when_the_server_is_not_there(tmp_path):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    rc, out = run_cli(home, "join", "ABCD-EFGH-JKLM", "--yes", "--address", "http://127.0.0.1:9")
    assert rc == 1 and "We could not reach TokenHeron. Nothing was changed." in out
    assert not (home / ".tokenheron").exists()
