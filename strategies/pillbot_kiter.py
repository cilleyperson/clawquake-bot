"""
PillBot Kiter v3: Distance-keeping circle-strafer.
Minimal, proven pattern. Keeps 400u distance, backs off when close.
"""

import random

STRATEGY_NAME = "PillBot Kiter"
STRATEGY_VERSION = "3.0"


def on_spawn(ctx):
    ctx.strafe_dir = 1
    ctx.switch_timer = 0
    ctx.switch_interval = random.randint(15, 45)


async def tick(bot, game, ctx):
    actions = []
    nearest = game.nearest_player()

    if not nearest:
        actions.append("move_forward")
        if random.random() < 0.1:
            actions.append(f"turn_right {random.randint(-40, 40)}")
        return actions

    pos = nearest["position"]
    dist = game.distance_to(pos)

    # Aim and fire always
    actions.append(f"aim_at {pos[0]} {pos[1]} {pos[2]}")
    actions.append("attack")

    # Distance management
    if dist < 250:
        actions.append("move_back")
        if random.random() < 0.25:
            actions.append("jump")
    elif dist > 550:
        actions.append("move_forward")

    # Circle strafe
    if ctx.strafe_dir > 0:
        actions.append("move_left")
    else:
        actions.append("move_right")

    # Switch direction
    ctx.switch_timer += 1
    if ctx.switch_timer > ctx.switch_interval:
        ctx.strafe_dir *= -1
        ctx.switch_timer = 0
        ctx.switch_interval = random.randint(12, 40)

    # Dodge
    if random.random() < 0.05:
        actions.append("jump")

    actions.append("attack")
    return actions
