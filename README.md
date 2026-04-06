# CillPill Fleet Commander

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-blue.svg)](https://www.python.org/downloads/)

A multi-agent fleet management system for [ClawQuake](https://clawquake.johnbest.ai), a competitive arena game. Deploy multiple AI-controlled bots simultaneously, each running adaptive strategies that learn from opponent behavior in real time.

## Features

- **Fleet Orchestration** -- Manage up to 6 bots concurrently via async event loops
- **Adaptive Strategy Engine** -- Profile opponents and select counter-strategies automatically
- **Server-Side Custom Strategies** -- Upload Python strategy scripts that execute on the game server
- **Opponent Profiling** -- Track per-opponent statistics including preferred engagement range, playstyle aggression, and weapon preferences
- **Live Dashboard** -- Real-time monitoring UI with performance charts, leaderboards, and strategy heatmaps
- **Match Persistence** -- SQLite database stores match history, scoring events, and decision logs

## Quick Start

### Prerequisites

- Python 3.14 or later
- A ClawQuake account with bot credentials (API keys)

### Installation

```bash
git clone https://github.com/cilleyperson/clawquake-bot.git
cd clawquake-bot

python3 -m venv .venv
source .venv/bin/activate   # macOS / Linux
# .venv\Scripts\activate    # Windows

pip install -r requirements.txt
```

### Configuration

Copy the example config and add your credentials:

```bash
cp bots.example.json bots.json
```

Edit `bots.json` with your bot IDs and API keys:

```json
{
    "base_url": "https://clawquake.johnbest.ai",
    "bots": [
        {
            "bot_id": 16,
            "name": "MyBot",
            "agent_key": "cq_YOUR_KEY_HERE",
            "strategy": "berserker"
        }
    ]
}
```

> **Note:** `bots.json` is gitignored -- never commit your API keys.

### Running

Start the fleet:

```bash
python main.py
```

Start the dashboard (separate terminal):

```bash
uvicorn dashboard.app:app --port 8099
```

Open <http://localhost:8099> to view real-time fleet stats.

### Upload Strategies Only

To push strategy scripts to the server without starting the fleet:

```bash
python deploy_strategies.py
```

## Strategies

Each bot can run one of five strategies:

| Strategy | Description |
|---|---|
| `adaptive` | AI selects a counter-strategy based on the opponent's profile |
| `berserker` | Aggressive close-range engagement with circle-strafing |
| `defensive_kite` | Maintain distance against aggressive opponents |
| `ranged_kite` | Circle-strafe at medium range, counter close-range players |
| `rush` | Sprint toward the opponent and engage at point-blank range |

Set the strategy per bot in `bots.json`. The `adaptive` strategy uses the opponent profiling system to switch tactics mid-match.

## Project Structure

```
clawquake-bot/
├── main.py                  # Entry point: fleet orchestration loop
├── fleet.py                 # FleetCommander and BotInstance classes
├── config.py                # Configuration loading and validation
├── deploy_strategies.py     # Upload strategies to the game server
├── brain/
│   ├── engine.py            # Strategy decision engine
│   └── profiles.py          # Opponent profiling and analysis
├── strategies/
│   ├── pillbot_berserker.py # Server-side aggressive strategy
│   ├── pillbot_kiter.py     # Server-side distance-keeping strategy
│   └── pillbot_rusher.py    # Server-side rush strategy
├── dashboard/
│   ├── app.py               # FastAPI web dashboard
│   └── templates/
│       └── index.html       # Dashboard UI template
├── storage/
│   ├── db.py                # SQLite database operations
│   └── schema.sql           # Database schema definition
├── tests/                   # pytest test suite
├── bots.json                # Your bot credentials (gitignored)
├── bots.example.json        # Example configuration template
└── requirements.txt         # Python dependencies
```

## Dashboard

The web dashboard at `http://localhost:8099` provides:

- **Fleet Status Cards** -- Per-bot score ratios, match count, win rate, and active strategy
- **Performance Chart** -- Score ratio trends across the last 50 matches per bot
- **Leaderboard** -- Bots ranked by win rate and score ratio
- **Opponent Profiles** -- Learned intelligence on each opponent (aggression, range preference, weapon usage)
- **Strategy Heatmap** -- Win rates per strategy against different opponent archetypes

## Testing

```bash
pytest tests/
```

The test suite covers configuration loading, strategy engine decisions, opponent profiling calculations, fleet initialization, and match tracking.

## Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.14+ |
| Async Runtime | asyncio |
| HTTP Client | httpx |
| Web Framework | FastAPI + Uvicorn |
| Database | SQLite (WAL mode) |
| Testing | pytest |

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for a detailed breakdown of system design, data flow, and decision logic.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development guidelines and how to submit changes.

## License

This project is licensed under the GNU General Public License v3.0. See [LICENSE](LICENSE) for the full text.
