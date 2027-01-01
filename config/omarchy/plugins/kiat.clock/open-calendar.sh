#!/usr/bin/env bash
set -euo pipefail

exec 9>"${XDG_RUNTIME_DIR:?}/omarchy-clock-calendar.lock"
flock -n 9 || exit 0

SPECIAL_NAME='calendar'
SPECIAL_WS="special:$SPECIAL_NAME"

notify_failure() {
  notify-send 'Google Calendar' 'Could not open Google Calendar.'
}
trap notify_failure ERR

is_valid_addr() {
  [[ $1 =~ ^0x[0-9a-f]+$ ]]
}

special_visible() {
  hyprctl -j monitors | jq -e --arg ws "$SPECIAL_WS" '
    any(.[]; .focused and .specialWorkspace.name == $ws)' >/dev/null
}

find_special_calendar() {
  hyprctl -j clients | jq -c --arg ws "$SPECIAL_WS" '
    first(.[] | select(.workspace.name == $ws and
      (.initialClass | startswith("chrome-calendar.google.com__")))) // empty'
}

existing_addresses() {
  hyprctl -j clients | jq -r '
    .[] | select(.initialClass | startswith("chrome-calendar.google.com__")) | .address'
}

find_new_calendar() {
  local existing_json=$1
  hyprctl -j clients | jq -r --argjson seen "$existing_json" '
    first(.[] | select((.initialClass | startswith("chrome-calendar.google.com__"))
      and (.address as $a | ($seen | index($a)) == null)) | .address) // empty'
}

if special_visible; then
  hyprctl dispatch "hl.dsp.workspace.toggle_special('$SPECIAL_NAME')" >/dev/null
  exit 0
fi

window=$(find_special_calendar)
if [[ -n $window ]]; then
  address=$(jq -er '.address | select(test("^0x[0-9a-f]+$"))' <<<"$window")
  hyprctl dispatch "hl.dsp.workspace.toggle_special('$SPECIAL_NAME')" >/dev/null
  hyprctl dispatch "hl.dsp.focus({ window = 'address:$address' })" >/dev/null
  exit 0
fi

before_json=$(existing_addresses | jq -R . | jq -sc .)
omarchy launch webapp 'https://calendar.google.com/' 9>&-

new_addr=""
for ((attempt=0; attempt<125; attempt++)); do
  new_addr=$(find_new_calendar "$before_json")
  [[ -z $new_addr ]] || break
  sleep 0.08
done

[[ -n $new_addr ]] && is_valid_addr "$new_addr"

read -r mon_w mon_h < <(hyprctl -j monitors | jq -r '
  first(.[] | select(.focused) // .[0]) |
  [(.width / .scale * 0.80 | floor), (.height / .scale * 0.85 | floor)] | @tsv')

hyprctl dispatch "hl.dsp.window.move({ workspace = '$SPECIAL_WS', follow = false, window = 'address:$new_addr' })" >/dev/null
hyprctl dispatch "hl.dsp.window.float({ action = 'on', window = 'address:$new_addr' })" >/dev/null
hyprctl dispatch "hl.dsp.window.resize({ x = $mon_w, y = $mon_h, window = 'address:$new_addr' })" >/dev/null
hyprctl dispatch "hl.dsp.window.center({ window = 'address:$new_addr' })" >/dev/null
hyprctl dispatch "hl.dsp.workspace.toggle_special('$SPECIAL_NAME')" >/dev/null
hyprctl dispatch "hl.dsp.focus({ window = 'address:$new_addr' })" >/dev/null
