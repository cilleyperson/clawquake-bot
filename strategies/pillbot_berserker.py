"""
PillBot Berserker: Maximum aggression, close distance, never stop attacking.

Rushes enemy, circle-strafes at close range, jumps erratically to dodge.
Aims directly at enemy position. Picks up items while roaming.
"""

import math
import random

STRATEGY_NAME = "PillBot Berserker"
STRATEGY_VERSION = "1.1"


def on_spawn(ctx):
    ctx.strafe_dir = 1
    ctx.strafe_timer = 0
    ctx.strafe_switch = random.randint(10, 30)


async def tick(bot, game, ctx):
    actions = []
    nearest = game.nearest_player()
    health = game.my_health or 100

    if not nearest:
        # Hunt: move forward, turn randomly, grab items
        actions.append("move_forward")
        if random.random() < 0.15:
            actions.append(f"turn_right {random.randint(-45, 45)}")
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

    # Movement: close distance aggressively
    if dist > 300:
        # Sprint to enemy
        actions.append("move_forward")
        if random.random() < 0.1:
            actions.append("jump")
    elif dist > 100:
        # Advance while strafing
        actions.append("move_forward")
        if ctx.strafe_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
    else:
        # Point blank: circle-strafe
        if ctx.strafe_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
        # Extra attack at close range
        actions.append("attack")

    # Strafe direction switching
    ctx.strafe_timer += 1
    if ctx.strafe_timer > ctx.strafe_switch:
        ctx.strafe_dir *= -1
        ctx.strafe_timer = 0
        ctx.strafe_switch = random.randint(8, 25)

    # Dodge jumps
    if random.random() < 0.08:
        actions.append("jump")

    # Low health: more evasive but keep fighting
    if health < 40:
        actions.append("jump")

    return actions
