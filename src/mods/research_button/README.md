# Quick Research

## Purpose

Open the Modules tab for the tank on the clicked carousel card in one action. Keep the selected tank and carousel position available on return.

## Development

`mono_build.py` patches the target client's native Gameface hangar bundle. Keep the injection after the real-vehicle guard and pass the card's vehicle descriptor through to `showVehicleHubModules`. A card click on the shortcut should work even when a different tank is selected.

The visual reference is the native module artwork from the client archives at `gui/maps/icons/vehicle_hub/modules/small/default.png` and `hover.png`. Keep the control centered on the left edge of the card and use native `rem` sizing so the inset scales with the interface.

## Acceptance

- With a different tank selected, click the shortcut and verify the clicked tank's Modules tab opens directly. On return, check the selection and carousel position.
- Compare default and hover states at 100% and 200% interface scale. Check empty, purchase and recovery tiles have no shortcut. Disable the mod and verify the stock Research action still opens Modules.
