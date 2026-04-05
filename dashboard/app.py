"""CillPill Fleet Commander Dashboard — F1 Race Control View."""

import json
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.responses import StreamingResponse

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from storage import db
from config import STRATEGY_COLORS, load_config

# Load bot config so dashboard knows all configured bots
try:
    BOT_CONFIGS = load_config()
except SystemExit:
    BOT_CONFIGS = []

app = FastAPI(title="CillPill Fleet Commander")
TEMPLATES = Path(__file__).parent / "templates"


@app.on_event("startup")
def startup():
    db.init_db()


@app.get("/", response_class=HTMLResponse)
def index():
    matches = db.get_matches(50)
    kd_data = db.get_kd_over_time()
    profiles = db.load_all_profiles()
    fleet_status = db.get_fleet_status()

    # Fleet-wide stats
    total_kills = sum(m.get("our_kills", 0) or 0 for m in matches)
    total_deaths = sum(m.get("our_deaths", 0) or 0 for m in matches)
    wins = sum(1 for m in matches if m.get("result") == "win")
    losses = sum(1 for m in matches if m.get("result") == "loss")

    # Per-bot K/D data for comparative chart
    kd_by_bot = db.get_kd_over_time_by_bot()
    bot_names = list(set(s.get("bot_name", "?") for s in fleet_status)) if fleet_status else []

    # Build chart datasets (one line per bot)
    chart_datasets = []
    colors = list(STRATEGY_COLORS.values())
    for i, (bot_id, bot_matches) in enumerate(kd_by_bot.items()):
        # Rolling 50 matches max
        recent = bot_matches[-50:]
        bname = recent[0]["bot_name"] if recent else f"Bot {bot_id}"
        color = colors[i % len(colors)]
        chart_datasets.append({
            "label": bname,
            "data": [m["cumulative_kd"] for m in recent],
            "borderColor": color,
            "backgroundColor": color + "22",
            "fill": False,
            "tension": 0.3,
        })
    max_labels = max((len(d["data"]) for d in chart_datasets), default=0)
    chart_labels = [f"M{i+1}" for i in range(max_labels)]

    # Head-to-head data
    h2h_data = db.get_head_to_head(bot_names) if bot_names else []

    # Strategy performance heatmap
    strat_perf = db.get_strategy_performance()
    heatmap = _build_heatmap(strat_perf)

    # Build fleet status cards JSON for JS
    fleet_json = json.dumps(fleet_status)

    html = TEMPLATES.joinpath("index.html").read_text()
    html = html.replace("{{TOTAL_MATCHES}}", str(len(matches)))
    html = html.replace("{{TOTAL_KILLS}}", str(total_kills))
    html = html.replace("{{TOTAL_DEATHS}}", str(total_deaths))
    html = html.replace("{{WINS}}", str(wins))
    html = html.replace("{{LOSSES}}", str(losses))
    html = html.replace("{{KD_RATIO}}", f"{total_kills / max(total_deaths, 1):.2f}")
    html = html.replace("{{NUM_OPPONENTS}}", str(len(profiles)))
    html = html.replace("{{BOT_COUNT}}", str(len(BOT_CONFIGS) or len(fleet_status)))
    html = html.replace("{{CHART_LABELS}}", json.dumps(chart_labels))
    html = html.replace("{{CHART_DATASETS}}", json.dumps(chart_datasets))
    html = html.replace("{{FLEET_STATUS}}", fleet_json)
    html = html.replace("{{STRATEGY_COLORS}}", json.dumps(STRATEGY_COLORS))

    # Build configured bots list (always shows all bots, even before matches)
    configured_bots = []
    fleet_by_id = {s["bot_id"]: s for s in fleet_status} if fleet_status else {}
    for cfg in BOT_CONFIGS:
        fs = fleet_by_id.get(cfg.bot_id, {})
        configured_bots.append({
            "bot_id": cfg.bot_id,
            "bot_name": cfg.name,
            "strategy": cfg.strategy.upper(),
            "total_kills": fs.get("total_kills", 0) or 0,
            "total_deaths": fs.get("total_deaths", 0) or 0,
            "wins": fs.get("wins", 0) or 0,
            "match_count": fs.get("match_count", 0) or 0,
            "last_strategy": fs.get("last_strategy") or cfg.strategy.upper(),
        })
    html = html.replace("{{CONFIGURED_BOTS}}", json.dumps(configured_bots))

    # Build fleet leaderboard rows
    lb_rows = ""
    for i, fs in enumerate(fleet_status):
        tk = fs.get("total_kills", 0) or 0
        td = fs.get("total_deaths", 0) or 0
        kd = f"{tk}/{td}"
        wr = fs.get("wins", 0) / max(fs.get("match_count", 1), 1)
        lb_rows += (
            f'<tr><td>{i+1}</td><td>{fs.get("bot_name", "?")}</td>'
            f'<td>{kd}</td><td>{wr:.0%}</td>'
            f'<td>{fs.get("match_count", 0)}</td></tr>\n'
        )
    html = html.replace("{{LEADERBOARD_ROWS}}", lb_rows)

    # Build head-to-head rows
    h2h_rows = ""
    for h in h2h_data:
        opps = ", ".join(h.get("own_opponents", []))
        h2h_rows += (
            f'<tr><td>{h.get("bot_name", "?")}</td><td>{opps}</td>'
            f'<td>{h.get("our_kills", 0)}/{h.get("our_deaths", 0)}</td>'
            f'<td>{(h.get("result") or "?").upper()}</td></tr>\n'
        )
    html = html.replace("{{H2H_ROWS}}", h2h_rows)

    # Build heatmap HTML
    html = html.replace("{{HEATMAP_HTML}}", _render_heatmap(heatmap))

    # Build opponent cards
    cards = ""
    for p in profiles:
        wr = p["deaths_to_us"] / max(p["kills_on_us"] + p["deaths_to_us"], 1)
        top_wpn = max(p["weapon_kills"], key=p["weapon_kills"].get) if p["weapon_kills"] else "?"
        cards += (
            f'<div class="card">'
            f'<h3>{p["name"]}</h3>'
            f'<div class="stat">Matches: {p["matches_seen"]}</div>'
            f'<div class="stat">Our WR: {wr:.0%}</div>'
            f'<div class="stat">Aggression: {p["aggression_score"]:.2f}</div>'
            f'<div class="stat">Fav weapon: {top_wpn}</div>'
            f'<div class="stat">Avg distance: {p["avg_engagement_distance"]:.0f}u</div>'
            f'</div>\n'
        )
    html = html.replace("{{OPPONENT_CARDS}}", cards)

    # Build match history rows
    rows = ""
    for m in matches[:20]:
        result_class = ("win" if m.get("result") == "win"
                        else "loss" if m.get("result") == "loss" else "inc")
        opps = json.loads(m.get("opponents", "[]")) if m.get("opponents") else []
        rows += (
            f'<tr class="{result_class}">'
            f'<td>#{m["match_id"]}</td>'
            f'<td>{m.get("bot_name", "?")}</td>'
            f'<td>{m.get("map_name", "?")}</td>'
            f'<td>{", ".join(opps)}</td>'
            f'<td>{m.get("our_kills", 0)}/{m.get("our_deaths", 0)}</td>'
            f'<td>{(m.get("result") or "?").upper()}</td>'
            f'</tr>\n'
        )
    html = html.replace("{{MATCH_ROWS}}", rows)

    return HTMLResponse(html)


@app.get("/api/fleet")
def fleet_api():
    """JSON fleet status for real-time polling."""
    fleet = db.get_fleet_status()
    profiles_count = len(db.load_all_profiles())
    return JSONResponse({
        "bots": fleet,
        "opponents_profiled": profiles_count,
        "strategy_colors": STRATEGY_COLORS,
    })


@app.get("/api/head-to-head")
def head_to_head_api():
    """Bot-vs-bot match outcomes."""
    fleet = db.get_fleet_status()
    bot_names = [s.get("bot_name", "") for s in fleet]
    h2h = db.get_head_to_head(bot_names)
    return JSONResponse({"matches": h2h})


@app.get("/api/strategy-heatmap")
def strategy_heatmap_api():
    """Strategy vs opponent archetype win rates."""
    perf = db.get_strategy_performance()
    heatmap = _build_heatmap(perf)
    return JSONResponse(heatmap)


@app.get("/live/{bot_id}")
async def live_stream(bot_id: int):
    """SSE endpoint for per-bot live decision commentary."""
    async def event_generator():
        last_id = 0
        while True:
            decisions = db.get_recent_decisions(10, bot_id=bot_id)
            for d in reversed(decisions):
                if d["id"] > last_id:
                    last_id = d["id"]
                    data = json.dumps({
                        "strategy": d["strategy"],
                        "target": d["target"],
                        "commentary": d["commentary"],
                        "health": d["health"],
                        "timestamp": d["timestamp"],
                        "bot_name": d.get("bot_name", ""),
                    })
                    yield f"data: {data}\n\n"
            await __import__("asyncio").sleep(1.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/live")
async def live_stream_all():
    """SSE endpoint for all bots combined."""
    async def event_generator():
        last_id = 0
        while True:
            decisions = db.get_recent_decisions(10)
            for d in reversed(decisions):
                if d["id"] > last_id:
                    last_id = d["id"]
                    data = json.dumps({
                        "strategy": d["strategy"],
                        "target": d["target"],
                        "commentary": d["commentary"],
                        "health": d["health"],
                        "timestamp": d["timestamp"],
                        "bot_name": d.get("bot_name", ""),
                    })
                    yield f"data: {data}\n\n"
            await __import__("asyncio").sleep(1.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _build_heatmap(perf_data: list[dict]) -> dict:
    """Build strategy vs archetype win rate matrix."""
    from collections import defaultdict
    counts = defaultdict(lambda: {"wins": 0, "total": 0})
    for entry in perf_data:
        key = (entry["strategy"], entry["archetype"])
        counts[key]["total"] += 1
        if entry["result"] == "win":
            counts[key]["wins"] += 1

    strategies = sorted(set(e["strategy"] for e in perf_data)) if perf_data else []
    archetypes = sorted(set(e["archetype"] for e in perf_data)) if perf_data else []

    matrix = {}
    for s in strategies:
        matrix[s] = {}
        for a in archetypes:
            c = counts[(s, a)]
            matrix[s][a] = round(c["wins"] / max(c["total"], 1), 2) if c["total"] > 0 else None

    return {"strategies": strategies, "archetypes": archetypes, "matrix": matrix}


def _render_heatmap(heatmap: dict) -> str:
    """Render the heatmap as HTML table."""
    strategies = heatmap.get("strategies", [])
    archetypes = heatmap.get("archetypes", [])
    matrix = heatmap.get("matrix", {})

    if not strategies or not archetypes:
        return '<div class="empty-state">Play more matches to see strategy patterns</div>'

    html = '<table class="heatmap"><thead><tr><th></th>'
    for a in archetypes:
        html += f'<th>{a}</th>'
    html += '</tr></thead><tbody>'

    for s in strategies:
        html += f'<tr><td class="strat-label">{s}</td>'
        for a in archetypes:
            val = matrix.get(s, {}).get(a)
            if val is None:
                html += '<td class="hm-cell hm-none">?</td>'
            else:
                # Color: green for high win rate, red for low
                if val >= 0.6:
                    color = "var(--green)"
                elif val >= 0.4:
                    color = "var(--dim)"
                else:
                    color = "var(--red)"
                html += (f'<td class="hm-cell" style="color:{color}">'
                         f'{val:.0%}</td>')
        html += '</tr>'
    html += '</tbody></table>'
    return html
