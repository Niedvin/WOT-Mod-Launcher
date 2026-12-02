# OpenWG Gameface

## Purpose

Let other mods register Gameface views and load their resources inside the client.

## Development

Keep the upstream artifact pinned in [`mod.json`](mod.json). The library generates the mod entries in the client's `res_map.json` and provides a separate injector for the view resources. On a client upgrade check both stages. A registered view can still fail when its own scripts or styles are missing. [OpenWG upstream project](https://gitlab.com/openwg/wot.gameface)

## Acceptance

- Launch a matching client with an actual consumer of the library. Open its view and exercise a control that needs its script and style resources. Close it and open it again. Confirm one instance is attached and inspect the log for missing resources.
- Remove the test consumer and restart. Verify its view is absent and a stock screen still opens with the library installed.
