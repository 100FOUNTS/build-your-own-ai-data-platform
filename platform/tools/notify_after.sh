#!/usr/bin/env bash
# Notify after a long-running command and return its original exit status.
if [[ $# -lt 3 || $2 != -- ]]; then
    printf 'Usage: %s <label> -- <command...>\n' "$0" >&2
    exit 2
fi
label=$1
shift 2

start=$SECONDS
"$@"
rc=$?
elapsed=$((SECONDS - start))

minimum=${NOTIFY_MIN_SECONDS:-60}
if [[ ! $minimum =~ ^[0-9]+$ ]]; then
    minimum=60
fi
if [[ ${NOTIFY:-1} != 0 ]] && ((elapsed >= 10#$minimum)); then
    result='done ✅'
    if ((rc != 0)); then
        result='failed ❌'
    fi
    message="$label: $result ($((elapsed / 60))m $((elapsed % 60))s)"
    case ${OSTYPE:-} in
        darwin*)
            osascript -e 'on run argv' -e 'display notification (item 1 of argv)' -e 'end run' \
                "$message" >/dev/null 2>&1 || printf '\a' >&2
            ;;
        linux*)
            notify-send "$message" >/dev/null 2>&1 || printf '\a' >&2
            ;;
        *) printf '\a' >&2 ;;
    esac
fi
exit "$rc"
