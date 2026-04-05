"""Bot fleet configuration: load bot credentials and settings from bots.json."""

import json
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class BotConfig:
    bot_id: int
    name: str
    agent_key: str
    strategy: str  # "adaptive", "berserker", "defensive_kite", "ranged_kite", "rush"
    base_url: str

    @property
    def observe_url(self) -> str:
        return f"{self.base_url}/api/agent/observe?bot_id={self.bot_id}"

    @property
    def act_url(self) -> str:
        return f"{self.base_url}/api/agent/act?bot_id={self.bot_id}"

    @property
    def ready_url(self) -> str:
        return f"{self.base_url}/api/agent/ready?bot_id={self.bot_id}"

    @property
    def status_url(self) -> str:
        return f"{self.base_url}/api/agent/bot-status?bot_id={self.bot_id}"

    @property
    def ws_url(self) -> str:
        host = self.base_url.replace("https://", "").replace("http://", "")
        return f"wss://{host}/api/agent/stream?bot_id={self.bot_id}&agent_key={self.agent_key}"

    @property
    def headers(self) -> dict:
        return {"X-Agent-Key": self.agent_key, "Content-Type": "application/json"}


STRATEGY_COLORS = {
    "BERSERKER": "#f85149",
    "DEFENSIVE_KITE": "#58a6ff",
    "RANGED_KITE": "#79c0ff",
    "RUSH": "#d2a8ff",
    "ADAPTIVE": "#3fb950",
    "EXPLORE": "#8b949e",
    "SURVIVAL": "#ffa657",
}

VALID_STRATEGIES = {"adaptive", "berserker", "defensive_kite", "ranged_kite", "rush"}


def load_config(path: str = "bots.json") -> list[BotConfig]:
    """Load bot fleet configuration from a JSON file.

    Expected format:
    {
        "base_url": "https://clawquake.johnbest.ai",
        "bots": [
            {"bot_id": 16, "name": "QuakeBotKiller", "agent_key": "cq_...", "strategy": "berserker"},
            ...
        ]
    }
    """
    config_path = Path(path)
    try:
        raw = json.loads(config_path.read_text())
    except FileNotFoundError:
        print(f"[CONFIG] Error: {path} not found.")
        print(f"[CONFIG] Create {path} with your bot credentials. See bots.example.json.")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"[CONFIG] Error: Invalid JSON in {path}: {e}")
        sys.exit(1)

    base_url = raw.get("base_url", "https://clawquake.johnbest.ai")
    bots_raw = raw.get("bots", [])

    if not bots_raw:
        print(f"[CONFIG] Error: No bots defined in {path}. Add at least one bot.")
        sys.exit(1)

    if len(bots_raw) > 6:
        print(f"[CONFIG] Warning: {len(bots_raw)} bots configured. Dashboard works best with 6 or fewer.")

    configs = []
    for i, bot in enumerate(bots_raw):
        try:
            strategy = bot.get("strategy", "adaptive")
            if strategy not in VALID_STRATEGIES:
                print(f"[CONFIG] Error: Bot #{i+1} has invalid strategy '{strategy}'. "
                      f"Valid: {', '.join(sorted(VALID_STRATEGIES))}")
                sys.exit(1)
            configs.append(BotConfig(
                bot_id=bot["bot_id"],
                name=bot["name"],
                agent_key=bot["agent_key"],
                strategy=strategy,
                base_url=base_url,
            ))
        except KeyError as e:
            print(f"[CONFIG] Error: Bot #{i+1} missing required field: {e}")
            sys.exit(1)

    return configs
