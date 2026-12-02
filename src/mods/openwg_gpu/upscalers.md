# OpenWG GPU Upscalers

## Purpose

Render the scene below display resolution and reconstruct it to display resolution with a backend supported by the current client and GPU.

## Development

Use the running module's capabilities and graphics journal to determine available technology, quality and neural rendering controls. Disable blocked controls when the journal reports a graphics-blocking error. The package requires a matching version of [OpenWG Common](README.md).

## Acceptance

- Enable the package and restart. Select a supported technology and quality level in the client and run a scene. Verify the input and output resolutions and processed-frame counter. Compare with Off and check native resolution and a stationary processed-frame counter.
- Check behavior with a missing backend, unsupported neural rendering or a blocked graphics journal. Unavailable changes should be absent or disabled. Where neural rendering is available, switch it on and off and check its running state independently of the upscaler.
