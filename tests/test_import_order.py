"""Every portal entry point must import in a fresh process, whatever is imported first.

A circular import once worked in the web API (which happened to load the modules in a safe order) and would have broken any other
process that loaded the story module first."""

import subprocess
import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parents[1] / "src")
MODULES = ["insights.portal_story", "insights.portal_trends", "insights.advisor_data", "auth.portal_analytics",
           "auth.portal_advisor", "auth.portal_chat_alerts", "auth.portal_alert_controls", "scheduler", "api"]


@pytest.mark.parametrize("module", MODULES)
def test_the_module_imports_first_in_a_fresh_process(module):
    code = f"import sys; sys.path.insert(0, {SRC!r}); import agent_memory.{module}"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-1500:]
