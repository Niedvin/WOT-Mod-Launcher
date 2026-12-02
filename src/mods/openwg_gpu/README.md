# OpenWG Common

## Purpose

Provide the shared native graphics layer for the OpenWG GPU packages and expose supported latency and frame-limiting controls.

## Development

Keep Common, [Upscalers](upscalers.md) and [Intel XeSS](intel-xess.md) from the same upstream release. The modpack ships configuration and upstream binaries. Check archive length, SHA-256 and integrity even when the only local copy ends in `.manager-off`. Use runtime capabilities to decide which hardware controls to expose. When [Background FPS Limiter](../background_fps_limiter/README.md) is active, it owns the effective cap. [OpenWG upstream project](https://gitlab.com/openwg/wot.common)

## Acceptance

- On supported Radeon hardware, toggle Anti-Lag 2 and verify the runtime reports the changed state. On unsupported hardware, verify the control is unavailable. Measure input latency separately if validating a latency change.
- Compare foreground and background FPS with different limits in both packages. Verify which cap applies with Background FPS Limiter active and with the OpenWG cap used on its own.
