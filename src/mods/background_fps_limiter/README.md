# Background FPS Limiter

## Purpose

Reduce rendering load while the game is in the background and restore responsive rendering when it regains focus.

## Development

A window can be visible behind another app. Use the x64 Python 2.7 Win32 probe (`window_focus.c`) to distinguish foreground ownership from visibility. The fallback can detect visibility only. The client can overwrite its FPS cap during transitions, so reapply the active cap and release it once when leaving an enabled context. Keep cap ownership with this mod when OpenWG Common is also enabled.

## Acceptance

- Choose clearly different caps. Use the frame counter while focused, while an overlapping application holds focus and after minimizing and restoring the client. Test with a scene that can reach the selected cap.
- Repeat across hangar and battle loading with each context toggle off in turn. In the disabled context verify native behavior, then return to the enabled context and confirm the configured cap resumes. With OpenWG Common present, use distinct caps to identify which actually takes effect.
- Check the independent OpenWG battle and inactive-window caps when diagnosing a remaining limit. The battle switch releases this mod’s cap as soon as the server creates the arena.
