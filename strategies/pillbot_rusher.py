"""
PillBot Rusher v2: Sprint to enemy, overwhelm at point-blank.
Based on the proven circlestrafe pattern with rush behavior.
"""

import random

STRATEGY_NAME = "PillBot Rusher"
STRATEGY_VERSION = "2.0"


def on_spawn(ctx):
    ctx.strafe_dir = 1
    ctx.strafe_timer = 0
    ctx.zigzag_timer = 0
    ctx.zigzag_dir = 1


async def tick(bot, game, ctx):
    actions = []
    nearest = game.nearest_player()

    if not nearest:
        actions.append("move_forward")
        if random.random() < 0.1:
            angle = random.randint(-50, 50)
            actions.append(f"turn_right {angle}")
        if random.random() < 0.05:
            actions.append("jump")
        return actions

    pos = nearest["position"]
    dist = game.distance_to(pos)

    # Aim and fire
    actions.append(f"aim_at {pos[0]} {pos[1]} {pos[2]}")
    actions.append("attack")

    if dist > 400:
        # Far: sprint with zigzag
        actions.append("move_forward")
        ctx.zigzag_timer += 1
        if ctx.zigzag_timer > random.randint(5, 15):
            ctx.zigzag_dir *= -1
            ctx.zigzag_timer = 0
        if ctx.zigzag_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
        if random.random() < 0.08:
            actions.append("jump")

    elif dist > 150:
        # Closing: forward + strafe
        actions.append("move_forward")
        if ctx.strafe_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
        ctx.strafe_timer += 1
        if ctx.strafe_timer > random.randint(8, 18):
            ctx.strafe_dir *= -1
            ctx.strafe_timer = 0

    else:
        # Point blank: rapid circle-strafe, max DPS
        if ctx.strafe_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
        ctx.strafe_timer += 1
        if ctx.strafe_timer > random.randint(4, 10):
            ctx.strafe_dir *= -1
            ctx.strafe_timer = 0
        actions.append("attack")
        actions.append("attack")
        if random.random() < 0.1:
            actions.append("jump")

    return actions
