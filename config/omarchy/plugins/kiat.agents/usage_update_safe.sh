#!/bin/bash
# Safe wrapper for omarchy-agent-usage-update (2026-12-06): every agent as usual,
# except Antigravity, whose record comes from agy_usage_safe.py so nothing calls
# Google's backend directly with the agy sign-in (Antigravity terms).
here=$(cd "$(dirname "$0")" && pwd)
flags=(); only=(); passthru=()
while (( $# > 0 )); do
  case "$1" in
  --force | --limits-only) flags+=("$1"); passthru+=("$1") ;;
  --except) passthru+=("$1" "$2"); [[ $2 == agy ]] && skip_agy=1; shift ;;
  *) only+=("$1") ;;
  esac
  shift
done
want_agy=1
[[ -n $skip_agy ]] && want_agy=
if (( ${#only[@]} > 0 )); then
  want_agy=; others=()
  for a in "${only[@]}"; do [[ $a == agy ]] && want_agy=1 || others+=("$a"); done
  (( ${#others[@]} > 0 )) && omarchy-agent-usage-update "${passthru[@]}" --except agy "${others[@]}"
else
  omarchy-agent-usage-update "${passthru[@]}" --except agy
fi
status=$?
if [[ -n $want_agy ]]; then
  dir="${XDG_STATE_HOME:-$HOME/.local/state}/omarchy/agents/usage"; mkdir -p "$dir"
  tmp=$(mktemp "$dir/.agy.XXXXXX")
  if python3 "$here/agy_usage_safe.py" "${flags[@]}" >"$tmp" && jq -e . "$tmp" >/dev/null 2>&1; then
    mv "$tmp" "$dir/agy.json"
  else
    rm -f "$tmp"; status=1
  fi
fi
exit $status
