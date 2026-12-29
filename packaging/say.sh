#!/bin/bash
# say.sh COMMAND...: runs it; if it fails, its last lines are shown on the page of the run, which everybody can read.
set -o pipefail
log=$(mktemp)
"$@" 2>&1 | tee "$log" && exit 0
code=$?
grep -vE '^\s*$' "$log" | tail -n 9 | sed 's/^/::error::/'
exit $code
