"""The product was called something else before TokenHeron: its old MCM_* settings and ./.mcm folder keep working, after the new names."""

from pathlib import Path

from agent_memory.recorder_config import load_config


def test_the_new_names_win_over_the_old_ones(tmp_path: Path):
    env = {"TOKENHERON_API_KEY": "th_live_new", "MCM_API_KEY": "mcm_live_old", "MCM_API_URL": "https://old.example.com/"}
    cfg = load_config(env=env, cwd=tmp_path, home=tmp_path)
    assert cfg.api_key == "th_live_new" and cfg.api_url == "https://old.example.com"  # an old name still fills what the new one leaves out


def test_old_environment_names_still_work(tmp_path: Path):
    cfg = load_config(env={"MCM_API_KEY": "mcm_live_old", "MCM_SEND_TEXT": "true", "MCM_NORMALISE": "whitespace"}, cwd=tmp_path, home=tmp_path)
    assert (cfg.api_key, cfg.send_text, cfg.normalise) == ("mcm_live_old", True, "whitespace")


def test_the_old_settings_folder_still_works_and_the_new_folder_wins(tmp_path: Path):
    (tmp_path / ".mcm").mkdir()
    (tmp_path / ".mcm" / "config").write_text("MCM_API_KEY=mcm_live_from_old_folder\nMCM_API_URL=https://old.example.com\n", encoding="utf8")
    assert load_config(env={}, cwd=tmp_path, home=tmp_path).api_key == "mcm_live_from_old_folder"
    (tmp_path / ".tokenheron").mkdir()
    (tmp_path / ".tokenheron" / "config").write_text("TOKENHERON_API_KEY=th_live_from_new_folder\n", encoding="utf8")
    assert load_config(env={}, cwd=tmp_path, home=tmp_path).api_key == "th_live_from_new_folder"
