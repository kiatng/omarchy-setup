# Privacy boundaries

Public source contains no account stores, passwords, API keys, saved networks, personal locations, histories, caches, or desktop screenshots. Runtime data and private backups stay outside this repository.

- Home clock: UTC. Set `HOME_ZONE` in your installed `kiat.clock/clock.py` for your own home timezone.
- Afterglow: weather and Wi-Fi positioning start **off**. Opt in through `~/.config/omarchy/ambient/settings.json`. Weather contacts Omarchy GeoIP and Open-Meteo. The clock, Afterglow and the weather widget share location detection and a local location cache. With Wi-Fi positioning off, they use IP location only.
- With `wifi_positioning` on, they also check nearby Wi-Fi and may send access-point identifiers to BeaconDB. Coordinates that come back are sent, rounded to about 1 km, to [Photon](https://photon.komoot.io) (komoot, OpenStreetMap data) to name the town. Routers positioned this way are remembered locally with the place.
- `apple_positioning` is a separate opt-in, also **off**: access-point identifiers BeaconDB cannot place go to Apple's unofficial location service.
- The clock detects location on startup and when clicked. The weather widget detects on startup, on refresh and on network changes; without Afterglow installed it uses IP location only. These features can disclose the destination machine's location when used.
- No blanket export of `~/.config`, `~/.codex`, or `~/.claude`; no system-wide files are overwritten.


My Agents uses locally configured credentials to query provider usage. Optional synced aggregation writes usage snapshots to a user-selected folder; leave it off unless intentionally configured. Never commit those snapshots. Relay cloud providers receive captured audio when enabled; configure keys through its keyring integration. No recordings, transcripts, or model weights are bundled.
