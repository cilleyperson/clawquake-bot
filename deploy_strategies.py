#!/usr/bin/env python3
"""Upload custom strategies to ClawQuake server and assign to bots."""

import json
import sys
from pathlib import Path

import httpx

from config import load_config


def main():
    configs = load_config()
    base_url = configs[0].base_url

    # Strategy files mapped to bot config strategy names
    strategy_files = {
        "berserker": "strategies/pillbot_berserker.py",
        "defensive_kite": "strategies/pillbot_kiter.py",
        "rush": "strategies/pillbot_rusher.py",
    }

    # Upload each strategy
    print("Uploading strategies...")
    for name, path in strategy_files.items():
        source = Path(path).read_text()
        custom_name = f"pillbot_{name}"

        # Use first bot's key for auth
        headers = {
            "X-Agent-Key": configs[0].agent_key,
            "Content-Type": "application/json",
        }
        resp = httpx.put(
            f"{base_url}/api/strategies/custom/{custom_name}",
            json={"source": source},
            headers=headers,
            verify=False,
        )
        if resp.status_code in (200, 201):
            print(f"  Uploaded custom:{custom_name}")
        else:
            print(f"  FAILED {custom_name}: {resp.status_code} {resp.text[:200]}")

    # Assign strategies to bots
    print("\nAssigning strategies to bots...")
    strategy_map = {
        "berserker": "custom:pillbot_berserker",
        "defensive_kite": "custom:pillbot_defensive_kite",
        "ranged_kite": "custom:pillbot_kiter",  # kiter works for both kite styles
        "rush": "custom:pillbot_rush",
        "adaptive": "custom:pillbot_berserker",  # default to berserker
    }

    for cfg in configs:
        server_strategy = strategy_map.get(cfg.strategy, "custom:pillbot_berserker")
        headers = {
            "X-Agent-Key": cfg.agent_key,
            "Content-Type": "application/json",
        }
        resp = httpx.patch(
            f"{base_url}/api/bots/{cfg.bot_id}",
            json={"strategy": server_strategy},
            headers=headers,
            verify=False,
        )
        if resp.status_code == 200:
            data = resp.json()
            print(f"  Bot #{cfg.bot_id} {cfg.name}: strategy={data['strategy']}")
        else:
            print(f"  FAILED Bot #{cfg.bot_id}: {resp.status_code} {resp.text[:200]}")

    # Verify
    print("\nVerifying...")
    resp = httpx.get(
        f"{base_url}/api/strategies",
        headers={"X-Agent-Key": configs[0].agent_key},
        verify=False,
    )
    data = resp.json()
    print(f"  Custom strategies: {data.get('custom', [])}")

    for cfg in configs:
        resp = httpx.get(
            f"{base_url}/api/bots/{cfg.bot_id}",
            headers={"X-Agent-Key": cfg.agent_key},
            verify=False,
        )
        d = resp.json()
        print(f"  Bot #{d['id']} {d['name']}: strategy={d['strategy']}")


if __name__ == "__main__":
    main()
