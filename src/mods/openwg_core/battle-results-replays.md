# OpenWG Battle Results for Replays

## Purpose

Restore missing personal results in a recent replay when the game receives the corresponding battle results.

## Development

Ship the upstream artifact pinned in [`mod.json`](mod.json). This package writes replay metadata while the [Battle Results Cache](README.md) supplies retrieved results. Replay matching and a valid result for the same battle are prerequisites for repair. Preserve the recorded battle stream and the other replay files. [OpenWG upstream project](https://gitlab.com/openwg/wot.fix.battleresultsreplays)

## Acceptance

- Use copies of a recent incomplete replay and a different replay. Deliver the matching result through the client results path. Inspect the repaired metadata for the correct personal result and confirm the recording still plays in the matching client. Compare the recorded stream and the other file against their originals.
- Repeat with a nonmatching result, a corrupt replay and one with personal results already present. Compare hashes and confirm they were skipped.
