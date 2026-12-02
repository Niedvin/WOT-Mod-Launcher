# Smart Server

## Purpose

Show EU server populations and optionally connect to a busier eligible server without interrupting matchmaking or overriding a manual choice.

## Development

Automatic Game Center login may wait briefly for a fresh population response. Resolve the pending login once and fall back on failure or timeout. A late response can refresh labels after login but must honor an explicit server choice.

Post-battle reconnect requires a fresh successful response, a known current population, and an eligible different server that meets the configured ratio. Keep it gated on the hangar session being free to change servers. Display options and automatic selection work independently.

## Acceptance

- Compare the dropdown counts, width and naming with the display options on and off. With controlled populations, verify the actual connected server after automatic login, then repeat with manual selection, delayed data and a failed response.
- After a battle, exercise populations on both sides of the reconnect threshold. Confirm the connected server changes only in the eligible case. Repeat with stale data, a queued player or a training room and verify the current connection is retained.
