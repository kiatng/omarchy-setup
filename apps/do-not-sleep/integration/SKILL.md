---
name: do-not-sleep
description: Keep this PC awake for prolonged local tasks using Do Not Sleep; release the hold when work ends.
---
Use `do-not-sleep run --name "Task" -- <command>` for supervised work. For multi-command work, use `do-not-sleep task begin --name "Task" --json`, renew its returned token every 5 minutes with `do-not-sleep task renew <token> --json`, and finish with `do-not-sleep task finish <token> --json`. Do not finish while background work remains.
If requests are disabled, tell the user; never enable them yourself. Release only your token. Never change power policy or force sleep to finish a task. Use `do-not-sleep status --json` or `do-not-sleep --help` when needed. Other PC controls: `omarchy <group> --help`.
