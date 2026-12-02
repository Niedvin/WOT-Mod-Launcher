# BUI Customizer

## Purpose

Let players place, size and crop battle HUD panels while retaining a usable native layout for panels they leave alone.

## Development

`layout.json` stores normalized placement and crop separately from settings. Stock panels can reposition themselves after a resize or Flash relayout. Track the latest native transform so resetting a preset returns to the current stock anchor. `scrollRect` also shifts the visible origin, so compensate when cropping and keep a visible edge available for dragging the panel back.

Equipment and the situation indicators yield to [Spectator+](../spectator_teammate_hud/README.md) while it owns their layout. A player's own equipment uses the stock centered position unless they saved a custom preset.

## Acceptance

- In battle, hold the assigned edit key and move and resize a panel. Hold Shift with the edit key to crop an edge. Change interface scale, exercise a stock relayout and enter another battle. Check that the preset remains usable and an untouched panel follows its native anchor.
- Reset the cropped minimap alone. Confirm its native lower-right placement and full content, then check another saved panel still uses its preset. Exercise both roster sides with and without top docking.
- Compare own-vehicle equipment and indicators with their positions while watching a teammate after death. Switch back to a stock view and verify the native layout or the deliberately saved BUI preset resumes.
- Press Shift before clicking a panel edge and then just after clicking it. Release the edit key before releasing the mouse. Confirm the edge stays cropped and the panel retains its scale.
