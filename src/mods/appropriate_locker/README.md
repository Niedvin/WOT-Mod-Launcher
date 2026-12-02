# Appropriate Locker

## Purpose

Track the visible point the player chose on an enemy tank, including when the part beneath it moves. The native tracking command selects the target and the player still aims and fires.

## Development

Start each battle in standard mode. With a precise lock active, switching to standard hands the same target to native center lock. Switching back can capture the point only when the reticle still hits that tank. Yield the brief mode hint to native battle hints.

Use the raw `BigWorld.wg_collideDynamicStatic` result. `ProjectileMover.EntityCollisionData` discards its part index. Resolve a moving collider to its parent collision part before storing the local point. Keep the sway around that point bounded to 7 cm in motion and 1.4 cm once settled. Identical idle holds allow native shot-point packet deduplication.

A magnetic prompt immediately after explicit release can snap the reticle to center. Keep the release guard and clear target lock across camera modes when the target or eligible own-vehicle view is lost.

Wargaming prohibits auto-aim mods that add functionality to native aim lock. Verify the behavior in an offline or otherwise authorized environment. [World of Tanks Fair Play Policy](https://worldoftanks.eu/en/content/guide/fair-play/prohibited-mods/)

## Acceptance

- Use the normal tracking command while aimed at a visible off-center point on an enemy. Move the enemy hull and turret independently and verify the reticle stays on the chosen part. Check that idle movement settles and firing still follows the player's input.
- Toggle the assigned key between precise and standard with a lock active. Verify center-lock handoff, no snap on release, and stock hint priority. Exercise target loss, own death and battle exit, then confirm the next battle begins in standard mode.
- From a matching game root run `python -B "<repo>/src/mods/appropriate_locker/build.py" --run-tests` to test source and packaged bytecode against `res/packages/scripts.pkg`. `validation.json` and `native-validation.json` identify the package and validated client code.
