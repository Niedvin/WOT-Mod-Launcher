# Intel XeSS

## Purpose

Add Intel XeSS as a usable Super Resolution backend in OpenWG GPU Upscalers.

## Development

This is a separately switchable native extension. Match its release to [OpenWG Common](README.md) and [GPU Upscalers](upscalers.md), and apply package changes at restart. A saved `xess` selection is only a preference. Check backend capability and frame processing before treating it as active.

## Acceptance

- Enable XeSS with its dependencies, restart and select it in the client. Run a scene and verify the renderer reports active XeSS, a lower input than output resolution in a scaling preset, an increasing processed-frame counter and zero failures.
- Disable only the XeSS extension and restart. Check that XeSS becomes unavailable and that Off or another supported technology still renders correctly.
