"""
PillBot Rusher: Sprint to enemy, overwhelm at point-blank range.

Closes distance with zigzag movement to dodge. At close range,
rapid circle-strafes while spamming attack for maximum DPS.
"""

import math
import random

STRATEGY_NAME = "PillBot Rusher"
STRATEGY_VERSION = "1.1"


def on_spawn(ctx):
    ctx.strafe_dir = 1
    ctx.strafe_timer = 0
    ctx.zigzag_timer = 0
    ctx.zigzag_dir = 1


async def tick(bot, game, ctx):
    actions = []
    nearest = game.nearest_player()
    health = game.my_health or 100

    if not nearest:
        # Sprint and explore
        actions.append("move_forward")
        if random.random() < 0.1:
            actions.append(f"turn_right {random.randint(-50, 50)}")
        if random.random() < 0.05:
            actions.append("jump")
        return actions

    pos = nearest["position"]
    dist = game.distance_to(pos)

    # Aim and attack always
    actions.append(f"aim_at {pos[0]} {pos[1]} {pos[2]}")
    actions.append("attack")

    if dist > 400:
        # Far: sprint with zigzag to dodge rails
        actions.append("move_forward")
        ctx.zigzag_timer += 1
        if ctx.zigzag_timer > random.randint(5, 15):
            ctx.zigzag_dir *= -1
            ctx.zigzag_timer = 0
        if ctx.zigzag_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
        if random.random() < 0.1:
            actions.append("jump")

    elif dist > 150:
        # Closing: forward + strafe
        actions.append("move_forward")
        if ctx.strafe_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
        ctx.strafe_timer += 1
        if ctx.strafe_timer > random.randint(8, 20):
            ctx.strafe_dir *= -1
            ctx.strafe_timer = 0

    else:
        # Point blank: rapid circle-strafe, maximum DPS
        if ctx.strafe_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
        ctx.strafe_timer += 1
        if ctx.strafe_timer > random.randint(4, 12):
            ctx.strafe_dir *= -1
            ctx.strafe_timer = 0
        # Spam attack at close range
        actions.append("attack")
        actions.append("attack")
        if random.random() < 0.1:
            actions.append("jump")

    # Low health: add jumps for evasion, grab nearby items
    if health < 30:
        actions.append("jump")
        items = game.items or []
        if items:
            nearby = [i for i in items if game.distance_to(i["position"]) < 200]
            if nearby:
                ip = nearby[0]["position"]
                actions.append(f"aim_at {ip[0]} {ip[1]} {ip[2]}")
                actions.append("move_forward")
                # Re-aim at enemy after grabbing item
                actions.append(f"aim_at {pos[0]} {pos[1]} {pos[2]}")

    return actions
