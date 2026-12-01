#!/usr/bin/env bash
set -euo pipefail

exec 9>"${XDG_RUNTIME_DIR:?}/omarchy-google-workspace.lock"
flock -n 9 || exit 0

target_monitor=${1:-}
workspace='Google Workspace'
selector="name:$workspace"

notify_failure() {
  notify-send 'Gmail and Google Calendar' 'Could not open the vertical split.'
}
trap notify_failure ERR

find_window() {
  hyprctl -j clients | jq -c --arg workspace "$workspace" --arg prefix "$1" '
    first(.[] | select(.workspace.name == $workspace and
      (.initialClass | startswith($prefix)))) // empty'
}

open_window() {
  local prefix=$1 url=$2 window
  window=$(find_window "$prefix")
  if [[ -z $window ]]; then
    omarchy launch webapp "$url" 9>&-
    for ((attempt=0; attempt<125; attempt++)); do
      window=$(find_window "$prefix")
      [[ -z $window ]] || break
      sleep 0.08
    done
  fi
  [[ -n $window ]] || return 1
  printf '%s\n' "$window"
}

if [[ -z $target_monitor ]]; then
  read -r cx cy < <(hyprctl -j cursorpos | jq -r '[.x, .y] | @tsv')
  target_monitor=$(hyprctl -j monitors | jq -r --argjson cx "$cx" --argjson cy "$cy" '
    first(.[] | select($cx >= .x and $cx < (.x + .width) and $cy >= .y and $cy < (.y + .height)) | .name) // empty')
fi

if [[ -n $target_monitor ]]; then
  if [[ ! $target_monitor =~ ^[A-Za-z0-9._-]+$ ]]; then
    exit 1
  fi
  current_monitor=$(hyprctl -j workspaces | jq -r --arg workspace "$workspace" '
    first(.[] | select(.name == $workspace) | .monitor) // empty')
  if [[ -n $current_monitor && $current_monitor != "$target_monitor" ]]; then
    hyprctl dispatch "hl.dsp.workspace.move({ workspace = '$selector', monitor = '$target_monitor' })" >/dev/null
  fi
  hyprctl dispatch "hl.dsp.focus({ monitor = '$target_monitor' })" >/dev/null
fi

hyprctl eval "o.workspace_mode({ workspace = '$selector', mode = 'dwindle' })" >/dev/null
hyprctl dispatch "hl.dsp.focus({ workspace = '$selector' })" >/dev/null

mail=$(open_window 'chrome-mail.google.com__' 'https://mail.google.com/')
calendar=$(open_window 'chrome-calendar.google.com__' 'https://calendar.google.com/')

# Wait for both windows to take their tile geometry.
for ((attempt=0; attempt<20; attempt++)); do
  mail=$(find_window 'chrome-mail.google.com__')
  calendar=$(find_window 'chrome-calendar.google.com__')
  read -r mail_x mail_y < <(jq -r '.at | @tsv' <<<"$mail")
  read -r calendar_x calendar_y < <(jq -r '.at | @tsv' <<<"$calendar")
  [[ $mail_x != "$calendar_x" || $mail_y != "$calendar_y" ]] && break
  sleep 0.05
done

mail_address=$(jq -er '.address | select(test("^0x[0-9a-f]+$"))' <<<"$mail")
hyprctl dispatch "hl.dsp.focus({ window = 'address:$mail_address' })" >/dev/null
if [[ $mail_x == "$calendar_x" && $mail_y != "$calendar_y" ]]; then
  hyprctl dispatch 'hl.dsp.layout("togglesplit")' >/dev/null
  mail=$(find_window 'chrome-mail.google.com__')
  calendar=$(find_window 'chrome-calendar.google.com__')
  mail_x=$(jq -er '.at[0]' <<<"$mail")
  calendar_x=$(jq -er '.at[0]' <<<"$calendar")
fi
if (( mail_x > calendar_x )); then
  hyprctl dispatch 'hl.dsp.window.swap({ direction = "l" })' >/dev/null
fi
