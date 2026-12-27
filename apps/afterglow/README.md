# Afterglow

An Omarchy logo animation followed by a readable clock and optional weather dashboard. Install through the repository's `bin/setup install`; the installed files live in `~/.config/omarchy/ambient/`.

Weather and Wi-Fi positioning default off in this portable edition. Settings are local and preserved on reinstall. `home_zone` and `home_name` default to UTC. Enable location features only after reviewing the [privacy guide](../../docs/privacy.md).

## Location

Without Wi-Fi positioning, the location is wherever the IP address appears to be, which can be a city hundreds of kilometres away. Set `wifi_positioning` to `true` to look up the nearby routers in [BeaconDB](https://beacondb.net). Where BeaconDB has no data, also set `apple_positioning` to `true` to ask Apple's location service. It covers far more places, but it is unofficial and undocumented, so it may stop working.

Run `python3 ~/.config/omarchy/ambient/location.py` to see the detected location and how it was found.

Run tests with `python3 -m unittest discover -s apps/afterglow` from the repository root. All radio/location test fixtures are synthetic; no location cache or diagnostic evidence is included.
