# Velet Penetration

## Purpose

Make the stock sniper-view armor indicator readable on different displays while preserving the game's penetration assessment.

## Development

Brightness changes preserve each configured color's hue and alpha. Radius changes the area covered at a given range. Distance changes where the overlay fades. Keep these independent in `ArmorFlashlightBattleController._setSettings` and pass stock settings through when the mod is disabled.

Wargaming prohibits changes to the Armor Flashlight feature on its service. Use an offline or otherwise authorized environment for functional checks. [World of Tanks Fair Play Policy](https://worldoftanks.eu/en/content/guide/fair-play/prohibited-mods/)

## Acceptance

- At a fixed target and range, change brightness and confirm the color still reports the same penetration result. Change radius and confirm the affected area changes. Move through fade range with different distance settings and check the fade moves independently.
- Disable the mod and verify stock brightness, size and fade. Switch out of sniper view and verify stock visibility rules. Load legacy settings with a missing or invalid value and check the corresponding fallback.
