# Velet Presicion

## Purpose

Make the displayed reticle follow manual aiming and target lock smoothly at the rendered frame rate. Preserve the native shot point, dispersion and timing of server updates.

## Development

The local rotator must use measured frame time. The server update path must keep the stock cadence. Project the display marker to a fixed depth so a depth discontinuity with little screen movement does not sweep the marker across the view. Both native accuracy circles must keep their dispersion and relaxation.

Artillery dots need time to finish the native interpolation between dispersion samples. Preserve that interval while the local aiming point continues updating. The server-reticle switch selects the actual native server marker and its update path. Replay, observer and unsupported aiming states use stock timing. Fine mouse gain applies to small movements and blends back to stock gain for large ones.

## Acceptance

- Pan across a near-to-far edge and reverse direction with each accuracy mode. Check that the marker moves smoothly and shrinks and expands with dispersion. Repeat with target lock and after releasing it.
- Check strategic and artillery aim at different frame rates. Verify the dot ring settles completely. With fine mouse enabled, compare small motions and a rapid sweep. Toggle the assigned server-reticle key in an active battle and check both markers, then confirm stock behavior in replay and observer views.
- From a matching game root, run the suite below. It exercises the client bytecode against a simulated frame clock and checks the separate local and server update paths. Pass a compiled `.pyc` to check that artifact.

```powershell
.\py27_dist\python.exe -B "<repo>/src/mods/velet_presicion/test_velet_presicion.py" "<repo>/src/mods/velet_presicion/mod_velet_presicion.py"
```
