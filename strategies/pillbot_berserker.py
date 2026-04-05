"""
PillBot Berserker v2: Aggressive hunter-killer.
Based on the proven circlestrafe pattern with more aggression.
"""

import random

STRATEGY_NAME = "PillBot Berserker"
STRATEGY_VERSION = "2.0"


def on_spawn(ctx):
    ctx.strafe_dir = 1
    ctx.strafe_timer = 0
    ctx.strafe_switch = random.randint(8, 25)


async def tick(bot, game, ctx):
    actions = []
    nearest = game.nearest_player()

    if not nearest:
        # Hunt: move forward aggressively, random turns
        actions.append("move_forward")
        if random.random() < 0.15:
            angle = random.randint(-60, 60)
            actions.append(f"turn_right {angle}")
        # Fire randomly in case someone appears
        if random.random() < 0.1:
            actions.append("attack")
        return actions

    pos = nearest["position"]
    dist = game.distance_to(pos)

    # Aim at enemy
    actions.append(f"aim_at {pos[0]} {pos[1]} {pos[2]}")

    # Always attack when enemy visible
    actions.append("attack")

    # Close distance aggressively
    if dist > 400:
        # Far: sprint directly
        actions.append("move_forward")
    elif dist > 150:
        # Mid: advance while strafing
        actions.append("move_forward")
        if ctx.strafe_dir > 0:
            actions.append("move_left")
        else:
            actions.append("move_right")
    else:
        # Close: circle-strafe rapidly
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
        ctx.strafe_switch = random.randint(6, 20)

    # Dodge jumps
    if random.random() < 0.07:
        actions.append("jump")

    return actions
