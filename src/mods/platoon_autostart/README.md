# Squad+

## Purpose

Make platoon readiness, invitations and battle entry easier to reach while retaining the native rules for joining a queue.

## Development

The Gameface bootstrap loads stock and Squad+ variants under the original view model for each window. Preserve the model closure for both the Members window and dropdown when updating client assets. For an already selected tank, the stock selection path discards the ready flag. Use the native `SetReadyUnitCtx` request in that case.

Auto-start belongs to the commander of an eligible hangar platoon with at least 2 active ready members. Recheck at dispatch because readiness and queue state can change after scheduling. For solo invitations in battle, take platoon capacity and eligible allies from the game state.

## Acceptance

- Click **New Platoon** and use the window and dropdown with another member. Verify move, lock and reopen behavior, button visibility and the ready state for the tank already selected. Disable Squad+ or enter an unsupported mode and verify native controls.
- In an eligible platoon, toggle readiness with auto-start on and off. Confirm a single queue entry when all conditions are met, and no automatic entry when a member is unready or the local player is not commander. With auto-start off, exercise the extra Battle button when shown.
- In a supported solo battle, exercise eligible teammate invitations. Check that full or unavailable platoons and unsupported modes suppress the feature. Use `test_bootstrap.js` and `test_modes.py` for model and mode regressions.
- Confirm the welcome window and the members window appear after returning from a battle, loading the hangar, and dismissing a modal. Minimize the members window manually and check it stays closed until requested.
