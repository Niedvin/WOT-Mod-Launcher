# Spectator+

## Purpose

After the player's tank dies, show what the teammate being watched can aim and use. Place their equipment and gold situation indicators beside the tank status panel on the left.

## Development

The HUD takeover belongs to a living ally in a supported Random Battle after own-vehicle death. Key observations by vehicle ID and clear old ammo, reload, marker and equipment data on camera changes. Mark unavailable values as unknown. Estimate reload only for supported gun profiles with enough current evidence.

Equipment layout and cooldown display follow the equipment setting. The gold situation indicators have independent placement while spectating. Anchor both to the visible tank panel so stock relayout does not pull them toward center. Restore native placement on exit and yield to newer layout changes made by another owner. [BUI Customizer](../bui_customizer/README.md)

The watched gun's aim uses its current orientation, shell and fresh marker samples when available. Discard ambiguous trajectories and keep reticle geometry bounded through near terrain and camera transitions.

## Acceptance

- With no BUI equipment preset, confirm stock equipment and indicator positions while alive. After death, select 2 living allies with different gear. Check each ally's indicator and equipment next to the left tank panel, the active shell, damage, reload and an observed cooldown. Repeat with the equipment option off and check that the indicators still dock.
- Track ally aim across near and distant terrain and switch cameras and allies. Check the reticle follows the watched gun at usable size and the previous ally's data disappears immediately. Exit to a stock view and check placement and HUD state restore.
- Use matching-client replay playback for repeatable layout and camera checks. Use a live post-death session for server events and cooldown timing.
- Switch among allies with different equipment counts several times. Check that the equipment remains beside the tank status panel without re-centering between allies.
