"""Tests for config loading."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import BotConfig, load_config


def test_load_valid_config(tmp_path):
    config = {
        "base_url": "https://example.com",
        "bots": [
            {"bot_id": 1, "name": "TestBot", "agent_key": "cq_abc", "strategy": "berserker"},
            {"bot_id": 2, "name": "TestBot2", "agent_key": "cq_def"},
        ]
    }
    config_file = tmp_path / "bots.json"
    config_file.write_text(json.dumps(config))

    result = load_config(str(config_file))
    assert len(result) == 2
    assert result[0].bot_id == 1
    assert result[0].name == "TestBot"
    assert result[0].strategy == "berserker"
    assert result[1].strategy == "adaptive"  # default


def test_load_missing_file():
    import pytest
    with pytest.raises(SystemExit):
        load_config("/nonexistent/bots.json")


def test_load_invalid_json(tmp_path):
    import pytest
    config_file = tmp_path / "bots.json"
    config_file.write_text("not json {{{")
    with pytest.raises(SystemExit):
        load_config(str(config_file))


def test_load_missing_field(tmp_path):
    import pytest
    config = {"bots": [{"bot_id": 1}]}  # missing name and agent_key
    config_file = tmp_path / "bots.json"
    config_file.write_text(json.dumps(config))
    with pytest.raises(SystemExit):
        load_config(str(config_file))


def test_load_empty_bots(tmp_path):
    import pytest
    config = {"bots": []}
    config_file = tmp_path / "bots.json"
    config_file.write_text(json.dumps(config))
    with pytest.raises(SystemExit):
        load_config(str(config_file))


def test_bot_config_urls():
    cfg = BotConfig(
        bot_id=16, name="Test", agent_key="cq_abc",
        strategy="berserker", base_url="https://example.com"
    )
    assert "bot_id=16" in cfg.observe_url
    assert "bot_id=16" in cfg.act_url
    assert "bot_id=16" in cfg.ready_url
    assert "bot_id=16" in cfg.status_url
    assert "bot_id=16" in cfg.ws_url
    assert "agent_key=cq_abc" in cfg.ws_url
    assert cfg.ws_url.startswith("wss://")


def test_bot_config_headers():
    cfg = BotConfig(
        bot_id=16, name="Test", agent_key="cq_abc",
        strategy="berserker", base_url="https://example.com"
    )
    assert cfg.headers["X-Agent-Key"] == "cq_abc"
