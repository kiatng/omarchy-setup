# Component reference

Use the matching section only. Commands assume installation; source paths link into this repository. Default components install together; optional flags are listed below. Runtime preferences and account data belong on the destination computer.

## Afterglow

- **Use:** the idle screensaver displays the animation, clock, and optional weather. `omarchy-ambient-status` reports its status.
- **Configure:** `~/.config/omarchy/ambient/settings.json`; home timezone/name default to UTC, weather and Wi-Fi positioning default off. The clock, screensaver and weather widget share location detection. With Wi-Fi positioning off, they use IP location only; [how location is found](../apps/afterglow/README.md#location). Existing settings survive reinstall.
- **Source:** [apps/afterglow](../apps/afterglow). Formerly Colombo; this bundle is the screensaver, not a complete system color theme.

## Do Not Sleep

- **Use:** the bar switch or Do Not Sleep app controls keep-awake. `do-not-sleep status --json` reports state; `do-not-sleep --help` documents CLI operations.
- **Agent tasks:** prefer `do-not-sleep run --name "Task" -- <command>` for supervised work. For multi-command leases, follow the [Do Not Sleep skill](../apps/do-not-sleep/integration/SKILL.md). Respect user-disabled requests and release only your own task.
- **Policy:** default reserve 15%, warning 10 points above reserve, 60-second reserve-sleep countdown. External power cancels that countdown. Normal screen locking remains active; other sleep inhibitors are respected. Startup/resume clear holds and disable task requests.
- **Configure:** app settings; reserve persists in `~/.config/do-not-sleep/settings.json`. `--agent-guidance` installs minimal Do Not Sleep guidance for Codex and Claude.
- **Source:** [apps/do-not-sleep](../apps/do-not-sleep), including the `kiat.do-not-sleep` bar plugin.

## Local and Home Clock

- **Use:** read local/home time in the bar; click to detect local timezone and toggle a floating Google Calendar web app overlay (`special:calendar`) without disturbing the **Google Workspace** split. Location detection uses the same settings as Afterglow.
- **Configure:** `HOME_ZONE` in installed `~/.config/omarchy/plugins/kiat.clock/clock.py`; portable default UTC. Keep personal changes local or in a private backup.
- **Source:** [kiat.clock](../config/omarchy/plugins/kiat.clock).

## Gmail and Google Calendar

- **Use:** click the envelope in the top bar to open the **Google Workspace** workspace. Gmail opens on the left and Google Calendar on the right. Clicking again reuses the open windows.
- **Configure:** Omarchy launches the sites in a Chromium-based browser. Sign in to Google there if needed.
- **Source:** [local.google-workspace](../config/omarchy/plugins/local.google-workspace).

## My Weather

- **Use:** open the bar weather pill for details and its weather settings form. Right-click shows the same report as a notification. Click the place name to search for another city; 󰆤 returns to automatic location. With no place set there, it uses the same detection as the clock and Afterglow (IP location only without Afterglow); review [privacy](privacy.md).
- **Source:** [kiat.weather](../config/omarchy/plugins/kiat.weather). Separate from Afterglow’s optional weather display.

## My Network

- **Use:** open the network panel to select Wi-Fi, inspect connectivity, change DNS/band preferences, or open a captive portal’s sign-in page. Connection actions change the active network.
- **Source:** [kiat.network](../config/omarchy/plugins/kiat.network) and [Wi-Fi sign-in helper](../config/omarchy/wifi-signin). Saved networks and passwords are not bundled or migrated.

## My Notifications

- **Use:** receives desktop notifications and supplies popup stacks, inline actions, codes, copy, history, and Do Not Disturb. Runs as a shell service; no separate launcher.
- **Popups:** grouped stacks in the top-right corner, clear of the bar. Click a card to run the sender's default action (or focus its app), or use its inline buttons. Low-urgency popups last at least 5 seconds, normal ones 8, within a 30-second cap; critical ones stay until dismissed. Hover holds the countdown.
- **Keyboard:** hands the deck to the keyboard: Up/Down (or K/J, Tab) moves, Enter clicks the card, 1-9 presses its buttons, Delete dismisses, and Escape or ten idle seconds leave.
- **Copy:** the footer's Copy all copies every card's summary and body; Select first, then choose cards and Copy selected (or Close selected). Each copied message starts with the notification's arrival time (`[yyyy-MM-dd HH:mm:ss]`), then its summary and body, separated by blank lines. Codes found in a notification get their own Copy button, written to the clipboard as sensitive text that is cleared after a minute if unchanged.
- **Do Not Disturb:** silences popups while still recording non-ephemeral notifications in history. Omarchy's own action confirmations and bare `notify-send` critical alerts bypass it, since chat apps abuse critical urgency.
- **History:** keeps closed notifications for 24 hours, up to 100 entries, and replays the newest 6 on demand. State lives in `~/.local/state/omarchy/notifications/` (`live.json` for cards on screen, `history.json`, `quiet.json` for silenced ones); the directory is private (700) and its files 600. Cards on screen survive a shell restart.
- **IPC (`omarchy-shell notifications <command>`):** `ping`, `isDnd`, `toggleDnd`, `setDnd <value>`, `act`, `dismissOne`, `dismissAll`, `invokeLast`, `invokeAction <n>`, `keyboard`, `showHistory`, `dismiss <summary-substring>`, `dismissWarnings`, `copyAll`, `copyWarnings`, `count`, `expand`, `probe` (JSON state for scripts).
- **Source:** [kiat.notifications](../config/omarchy/plugins/kiat.notifications). Installer replaces the stock notification service. Notification history is not bundled.

## My Idle

- **Use:** background service for screensaver, locking, and display wake. Do Not Sleep supplies the keep-awake control; the installer removes the duplicate stock StayAwake indicator.
- **Configure:** idle timings in `~/.config/omarchy/shell.json`; existing values are preserved, fresh defaults are screensaver 150 seconds and lock 300 seconds. Do not disable locking to keep tasks running.
- **Source:** [kiat.idle](../config/omarchy/plugins/kiat.idle). Replaces the stock idle service.

## My Lock Screen

- **Use:** Calm Night session lock screen styled after Afterglow: shows city/country/date, local time, current temperature and condition (plus a `saved HH:mm` note if the cache is over 2 hours old), home time with UTC offset difference, and a bottom password input.
- **Data:** reads `~/.cache/omarchy/ambient-weather.json` and `~/.config/omarchy/ambient/settings.json` directly in QML with no extra daemon or network calls. Resolves IANA timezone offsets and country names via local `zoneinfo` and `/usr/share/zoneinfo/iso3166.tab`.
- **Preview:** run `omarchy-shell lock preview` to inspect without locking, and `omarchy-shell lock hidePreview` (or click) to close.
- **Source:** [kiat.lock](../config/omarchy/plugins/kiat.lock). Replaces the stock lock service while keeping its PAM, focus, shake, auto-repeat, and fingerprint flows.

## My Agents

- **Install:** `--agents`.
- **Use:** open the bar panel for provider/account usage, limit windows, pace, balances, and available reset credits where supported. It also exposes account selection and agent launching. Provider support and fields vary; missing usage is not proof of an unused quota. Antigravity shows separate `Gemini` and `Claude & GPT` quota groups with both weekly and 5-hour windows.
- **Limit rows:** each limit window is a segmented gas tank showing the allowance left — seven daily cells for weekly windows, five hourly cells for 5-hour windows, and four weekly cells for Copilot's monthly allowance. The fill cools as it drains (green to half, amber by a quarter, then the theme's urgent colour), and unfilled cells are hollow, so an empty tank reads as empty. A white needle above the tank marks where the clock is in the window: fill level with it is on pace, right of it is under-using, left is over-using. Reset days are three letters and reset times are hh:mm, and every tank is the same length. Clock times read in the zone of the location the clock and Afterglow detect, or the computer's zone if none is known.
- **Configure:** widget settings control providers, refresh interval (default 900 seconds), and optional snapshot aggregation (default Off). Sign in locally; the widget reads local credentials at runtime. Reset-credit display reads availability; it does not spend credits.
- **Antigravity:** limits are read only through [quota-axi](https://www.npmjs.com/package/quota-axi) (`npm i -g quota-axi`), which asks Antigravity's own CLI and its local language server. Antigravity's terms forbid calling Google's backend directly with the agy sign-in, so the panel never does: its refresh runs `usage_update_safe.sh`, which skips Omarchy's own Antigravity collector, and `--agents` installs `~/.local/bin/omarchy-agent-usage-agy` to shadow that collector on `PATH`. Without quota-axi the Antigravity card shows its limits as unavailable.
- **Privacy:** never commit account stores or usage snapshots. Enabling aggregation writes snapshots to the configured sync folder.
- **Source:** [kiat.agents](../config/omarchy/plugins/kiat.agents).

## Relay

- **Install:** `--relay`.
- **Use:** open Relay from the launcher or its bar widget; configure microphone and provider on this computer before starting captions.
- **Configure:** provider keys through the app’s system-keyring integration. Cloud providers receive captured audio when enabled; install an offline provider separately if desired.
- **Source:** [apps/relay](../apps/relay), including its shell widget. Credentials, recordings, transcripts, and model weights are excluded.

## Workspace Map

- **Use:** replaces the top-left menu icon in the bar. Click the bar icon (or run `omarchy-shell shell toggle kiat.workspace-map`) to list every monitor, workspace, `Super+N` shortcut, and open window on one line each. Click any workspace row to jump straight to it.
- **Foot terminals:** reads `/proc` for each Foot window when the popup opens so you see the running foreground command alongside short window context (for example `btop`, `herdr`, `amp`, or `copilot`).
- **History:** keeps a cross-monitor back/forward trail of visited numbered and named workspaces (up to 50 steps). Use the `<` and `>` buttons in the popup header, `[` and `]` while the popup is open, or bind `SUPER + bracketleft` and `SUPER + bracketright` in `~/.config/hypr/bindings.lua` to `omarchy-shell -q kiat.workspace-map back` and `forward`.
- **IPC (`omarchy-shell -q kiat.workspace-map <command>`):** `toggle`, `open`, `close`, `show`, `hide`, `refresh`, `back`, `forward`.
- **Source:** [kiat.workspace-map](../config/omarchy/plugins/kiat.workspace-map).
