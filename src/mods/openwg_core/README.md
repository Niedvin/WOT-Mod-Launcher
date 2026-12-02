# OpenWG Battle Results Cache

## Purpose

Make completed battle results available for later reopening and deliver each queued result to the requester once.

## Development

The local OpenWG patch in `mod_battle_results_cache_fix.py` is packaged with its upstream identity and MIT license. Use the client's cache format and account scope. Remove a pending pair before invoking its callback so nested or repeated requests cannot complete that queued entry twice. On account loss, clear the queue and allow requests in the next session. The account base can disappear before the lifecycle event arrives.

## Acceptance

- Open completed battle results from the hangar, close them and reopen the same result from notifications. Check both the report contents and the cache response.
- In a controlled probe, overlap requests for 2 distinct battle IDs and repeat a callback that is already queued. Confirm one completion per queued pair and the correct report for each ID. Interrupt a pending request with account loss and check the next session can retrieve a result.
