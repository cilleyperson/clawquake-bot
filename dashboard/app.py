"""CillPill live dashboard: learning curve, opponent dossiers, live decisions."""

import json
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from starlette.responses import StreamingResponse

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from storage import db

app = FastAPI(title="CillPill Dashboard")
TEMPLATES = Path(__file__).parent / "templates"


@app.on_event("startup")
def startup():
    db.init_db()


@app.get("/", response_class=HTMLResponse)
def index():
    matches = db.get_matches(50)
    kd_data = db.get_kd_over_time()
    profiles = db.load_all_profiles()
    total_kills = sum(m.get("our_kills", 0) or 0 for m in matches)
    total_deaths = sum(m.get("our_deaths", 0) or 0 for m in matches)
    wins = sum(1 for m in matches if m.get("result") == "win")
    losses = sum(1 for m in matches if m.get("result") == "loss")

    kd_labels = json.dumps([f"M{i+1}" for i in range(len(kd_data))])
    kd_values = json.dumps([d["cumulative_kd"] for d in kd_data])
    kills_values = json.dumps([d["our_kills"] or 0 for d in kd_data])
    deaths_values = json.dumps([d["our_deaths"] or 0 for d in kd_data])

    html = TEMPLATES.joinpath("index.html").read_text()
    html = html.replace("{{TOTAL_MATCHES}}", str(len(matches)))
    html = html.replace("{{TOTAL_KILLS}}", str(total_kills))
    html = html.replace("{{TOTAL_DEATHS}}", str(total_deaths))
    html = html.replace("{{WINS}}", str(wins))
    html = html.replace("{{LOSSES}}", str(losses))
    html = html.replace("{{KD_RATIO}}", f"{total_kills / max(total_deaths, 1):.2f}")
    html = html.replace("{{NUM_OPPONENTS}}", str(len(profiles)))
    html = html.replace("{{KD_LABELS}}", kd_labels)
    html = html.replace("{{KD_VALUES}}", kd_values)
    html = html.replace("{{KILLS_VALUES}}", kills_values)
    html = html.replace("{{DEATHS_VALUES}}", deaths_values)

    # Build matches table
    rows = ""
    for m in matches[:20]:
        result_class = "win" if m.get("result") == "win" else "loss" if m.get("result") == "loss" else "inc"
        opps = json.loads(m.get("opponents", "[]")) if m.get("opponents") else []
        rows += (
            f'<tr class="{result_class}">'
            f'<td>#{m["match_id"]}</td>'
            f'<td>{m.get("map_name", "?")}</td>'
            f'<td>{", ".join(opps)}</td>'
            f'<td>{m.get("our_kills", 0)}/{m.get("our_deaths", 0)}</td>'
            f'<td>{(m.get("result") or "?").upper()}</td>'
            f'</tr>\n'
        )
    html = html.replace("{{MATCH_ROWS}}", rows)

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

    return HTMLResponse(html)


@app.get("/live")
async def live_stream():
    """SSE endpoint for live decision commentary."""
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
                    })
                    yield f"data: {data}\n\n"
            await __import__("asyncio").sleep(1.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
