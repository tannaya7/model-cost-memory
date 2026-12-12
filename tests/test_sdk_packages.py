"""The standalone recorders in sdk/: they are in step with the real recorder, they pass their own tests without the server installed,
the JavaScript one reads usage like the Python one, and neither can be published by accident. No network is used."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / "sdk"


def clean_env():
    """The environment without the developer's TOKENHERON_ settings. The app reads the repo's .env into this process when other tests load it, and a
    package test must never pick up a real key or URL from there (it made one raw-capture test fail only after the end-to-end test ran)."""
    return {k: v for k, v in os.environ.items() if not k.startswith("TOKENHERON_")}


def run(args, cwd=ROOT, env=None, timeout=240):
    return subprocess.run(args, cwd=cwd, env=clean_env() if env is None else env, capture_output=True, text=True, timeout=timeout)


def test_the_small_python_package_is_exactly_what_the_real_recorder_makes():
    got = run([sys.executable, "scripts/build_recorder_package.py", "--check"])
    assert got.returncode == 0, got.stdout + got.stderr


def test_the_shared_usage_cases_are_in_step_with_the_python_reader():
    got = run([sys.executable, "scripts/build_usage_fixtures.py", "--check"])
    assert got.returncode == 0, got.stdout + got.stderr


def test_the_small_python_package_works_without_the_server_installed_and_passes_the_recorders_own_tests():
    env = {**os.environ, "PYTHONPATH": str(SDK / "python" / "src")}
    imported = run([sys.executable, "-c", "import sys, tokenheron; assert 'agent_memory' not in sys.modules; print('independent')"], env=env)
    assert imported.returncode == 0 and "independent" in imported.stdout, imported.stderr
    tests = run([sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"], cwd=SDK / "python", env=env)
    assert tests.returncode == 0, tests.stdout[-1500:] + tests.stderr[-500:]


def test_the_python_package_imports_only_httpx_from_outside_the_standard_library():
    allowed = {"httpx"}
    found = set()
    for path in (SDK / "python" / "src" / "tokenheron").glob("*.py"):
        for line in path.read_text(encoding="utf8").splitlines():
            if line.startswith(("import ", "from ")) and not line.startswith("from ."):
                top = line.split()[1].split(".")[0]
                if top not in sys.stdlib_module_names and top != "__future__":
                    found.add(top)
    assert found <= allowed, found


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")
def test_the_javascript_recorder_passes_its_tests_including_the_python_parity_cases():
    got = run(["node", "--test"], cwd=SDK / "js")
    assert got.returncode == 0, got.stdout[-2000:] + got.stderr[-500:]
    assert "fail 0" in got.stdout


def test_the_parity_cases_cover_every_provider_shape_the_server_knows():
    cases = json.loads((SDK / "fixtures" / "usage_cases.json").read_text(encoding="utf8"))
    shapes = {c["expected"]["shape"] for c in cases}
    assert {"anthropic_messages", "openai_responses", "openai_chat", "deepseek_chat", "gemini", "none"} <= shapes
    assert len(cases) >= 15


def test_both_packages_are_ready_to_publish_as_a_beta_and_say_nothing_private():
    pyproject = (SDK / "python" / "pyproject.toml").read_text(encoding="utf8")
    assert "Private :: Do Not Upload" not in pyproject
    assert 'license = { text = "MIT" }' in pyproject and 'version = "0.0.1b1"' in pyproject
    package = json.loads((SDK / "js" / "package.json").read_text(encoding="utf8"))
    assert "private" not in package and package["license"] == "MIT" and package["version"] == "0.0.1-beta.1"
    assert package["files"] == ["src", "README.md", "LICENSE"]
    # no author, repository, homepage or publish hooks: nothing personal goes into the public listing
    for key in ("author", "repository", "homepage", "bugs", "publishConfig"):
        assert key not in package, key
    assert "publish" not in package.get("scripts", {}) and "prepublishOnly" not in package.get("scripts", {})
    for key in ("authors", "urls"):
        assert key not in pyproject
    for path in (SDK / "js" / "README.md", SDK / "python" / "README.md"):
        text = path.read_text(encoding="utf8").lower()
        assert "working name" not in text and "not published" not in text and "mcm" not in text, path
    assert (SDK / "js" / "LICENSE").read_text(encoding="utf8").startswith("MIT License")
    assert (SDK / "python" / "LICENSE").read_text(encoding="utf8").startswith("MIT License")


def test_the_website_only_promises_what_the_setup_commands_really_do():
    guide = (ROOT / "frontend" / "src" / "features" / "jobs" / "snippets" / "package.ts").read_text(encoding="utf8")
    js = (SDK / "js" / "src" / "init.js").read_text(encoding="utf8")
    cli = (SDK / "js" / "src" / "cli.js").read_text(encoding="utf8")
    py = (ROOT / "src" / "agent_memory" / "init_app.py").read_text(encoding="utf8")
    # the two commands the guide shows exist, with the three safety flags it describes
    assert "npx tokenheron add-to-app" in guide and "python -m tokenheron add-to-app" in guide
    connect_py = (ROOT / "src" / "agent_memory" / "connect.py").read_text(encoding="utf8")
    for flag in ("--look-only", "--undo", "--yes"):
        assert flag in cli and (flag in py or flag in connect_py), flag
    assert "doctor" in cli and "doctor_main" in py and "doctorMain" in js
    # the key step: both languages have `login`, the key is asked for hidden, and the guide shows the commands it really has
    login_js = (SDK / "js" / "src" / "login.js").read_text(encoding="utf8")
    assert "login" in cli and "login_main" in py and "getpass" in py and "askHidden" in login_js
    for command in ("npx tokenheron login", "python -m tokenheron login", "npx wrangler secret put TOKENHERON_API_KEY", "npx tokenheron login --for-worker"):
        assert command in guide, command
    assert "--dev-vars" in cli and "devVars" in login_js
    # the cases the guide lists as "by hand" or "not supported" are refused by the code, not silently edited
    for text in ("addEventListener", "CommonJS", "wrapWorker", "will not guess"):
        assert text in js, text
    # the promise "your own code is not touched" is what the Worker path does: it creates one file and edits one config line
    assert "tokenheron.worker.js" in js and "Your own code stays as it is" in (SDK / "js" / "src" / "init.js").read_text(encoding="utf8")
    assert "will not guess" in py
    # nothing the guide lists as untested is claimed as working
    assert "not tested yet" in guide and "Next.js" in guide
    # no command ever takes or writes a key
    assert "apiKey" not in js.split("export function plan")[1].split("export async function doctorMain")[0]


def test_the_javascript_recorder_has_no_dependencies():
    package = json.loads((SDK / "js" / "package.json").read_text(encoding="utf8"))
    assert not package.get("dependencies") and not package.get("devDependencies")
    imports = [line for line in (SDK / "js" / "src" / "index.js").read_text(encoding="utf8").splitlines() if line.startswith("import ")]
    assert imports == ['import { randomUUID } from "node:crypto";', 'import { legacyColumns, readOutput, readUsage } from "./usage.js";']


def test_the_javascript_package_exposes_the_zero_code_entry_points_and_the_edge_files_need_no_node_modules():
    package = json.loads((SDK / "js" / "package.json").read_text(encoding="utf8"))
    assert set(package["exports"]) == {".", "./auto", "./edge", "./register"}
    for target in package["exports"].values():
        for path in ([target] if isinstance(target, str) else target.values()):  # every entry point has code and a type file
            assert (SDK / "js" / path).exists(), path
    for name in ("edge.js", "core.js", "fingerprint.js", "usage.js"):
        text = (SDK / "js" / "src" / name).read_text(encoding="utf8")
        assert 'from "node:' not in text and "process.env" not in text.replace("process environment", ""), name


def test_both_languages_share_one_fingerprint_cases_file():
    cases = json.loads((SDK / "fixtures" / "fingerprint_cases.json").read_text(encoding="utf8"))
    assert len(cases["cases"]) >= 12
    assert any(c["sha256"] is None for c in cases["cases"]) and any(c.get("mode") == "whitespace" for c in cases["cases"])
    assert (SDK / "python" / "tests" / "test_autocapture.py").exists()  # the same tests run against the small package
