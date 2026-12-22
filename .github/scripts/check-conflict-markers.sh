#!/usr/bin/env bash
# Fails when a tracked file contains Git merge conflict markers.
#
# Usage: check-conflict-markers.sh [commit or branch]
# Without an argument it checks the files in the current checkout.
#
# Only the opening and closing markers count. The middle marker is a plain row
# of equals signs, which is also how Markdown underlines a heading.
set -uo pipefail

git grep --line-number --extended-regexp '^(<{7}|>{7})( |$)' "$@"

# git grep exits with 0 for a match, 1 for no match, and more for a real error.
case $? in
  0) echo "Merge conflict markers found in the lines above." >&2; exit 1 ;;
  1) echo "No merge conflict markers." ;;
  *) echo "Could not search the repository." >&2; exit 2 ;;
esac
