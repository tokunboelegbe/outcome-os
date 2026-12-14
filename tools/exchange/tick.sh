#!/bin/sh
# Optional Linux scheduler entry point. No remote content reaches the worker.
set -eu
umask 077
if [ "$#" -ne 3 ]; then
    echo 'usage: tick.sh OWNER/REPO /absolute/private/queue.json /absolute/trusted-worker' >&2
    exit 2
fi
case "$3" in
    /*) test -f "$3" && test -x "$3" || exit 2 ;;
    *) exit 2 ;;
esac
# A dedicated, locally approved worker outside the checkout holds the lock.
# The worker must run in the foreground and re-read the inbox itself.
exec 9<"$3"
flock -n -E 75 9 || exit $?
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
status=0
python3 -I "$here/queue.py" poll "$1" --state "$2" --signal >/dev/null || status=$?
case "$status" in
    10) "$3" </dev/null ;;
    *) exit "$status" ;;
esac
