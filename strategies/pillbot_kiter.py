"""
PillBot Kiter: Maintain distance, circle-strafe, punish approaches.

Keeps 350-500u range. Retreats when enemy closes, advances when they flee.
Unpredictable strafe direction changes. Seeks items when hurt.
"""

import math
import random

STRATEGY_NAME = "PillBot Kiter"
STRATEGY_VERSION = "1.1"

IDEAL_DIST = 400
CLOSE_THRESHOLD = 250
FAR_THRESHOLD = 600


def on_spawn(ctx):
    ctx.strafe_dir = 1
    ctx.strafe_timer = 0
    ctx.strafe_switch = random.randint(15, 45)
    ctx.retreat_urgency = 0


async def tick(bot, game, ctx):
    actions = []
    nearest = game.nearest_player()
    health = game.my_health or 100

    if not nearest:
        # Roam and collect items
        actions.append("move_forward")
        if random.random() < 0.12:
            actions.append(f"turn_right {random.randint(-40, 40)}")
        items = game.items or []
        if items and random.random() < 0.3:
            closest = min(items, key=lambda i: game.distance_to(i["position"]))
            ip = closest["position"]
            actions.append(f"aim_at {ip[0]} {ip[1]} {ip[2]}")
            actions.append("move_forward")
        return actions

    pos = nearest["position"]
    dist = game.distance_to(pos)

    # Always aim and attack
    actions.append(f"aim_at {pos[0]} {pos[1]} {pos[2]}")
    actions.append("attack")

    # Distance management
    if dist < CLOSE_THRESHOLD:
        # Too close: retreat urgently
        actions.append("move_back")
        ctx.retreat_urgency = min(ctx.retreat_urgency + 1, 10)
        if random.random() < 0.3:
            actions.append("jump")
    elif dist < IDEAL_DIST:
        # Slightly close: backpedal sometimes
        if random.random() < 0.5:
            actions.append("move_back")
        ctx.retreat_urgency = max(ctx.retreat_urgency - 1, 0)
    elif dist > FAR_THRESHOLD:
        # Too far: advance
        actions.append("move_forward")
        ctx.retreat_urgency = 0
    else:
        # Ideal range: pure strafe
        ctx.retreat_urgency = 0

    # Circle strafe (always)
    if ctx.strafe_dir > 0:
        actions.append("move_left")
    else:
        actions.append("move_right")

    # Direction switching: more frequent when pressured
    ctx.strafe_timer += 1
    switch_at = ctx.strafe_switch - ctx.retreat_urgency * 2
    if ctx.strafe_timer > max(switch_at, 5):
        ctx.strafe_dir *= -1
        ctx.strafe_timer = 0
        ctx.strafe_switch = random.randint(12, 40)

    # Dodge jump
    if random.random() < 0.06:
        actions.append("jump")

    # Seek health items when hurt
    if health < 50:
        items = game.items or []
        if items:
            closest = min(items, key=lambda i: game.distance_to(i["position"]))
            item_dist = game.distance_to(closest["position"])
            if item_dist < 500:
                ip = closest["position"]
                actions.append(f"aim_at {ip[0]} {ip[1]} {ip[2]}")
                actions.append("move_forward")

    # Second shot for pressure
    actions.append("attack")

    return actions
