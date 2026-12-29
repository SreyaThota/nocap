#!/bin/sh
# Downloads the newest backup from the bucket into FILE (default ./nocap.dump), chmod 600:
#
#   sh scripts/backup-get.sh [FILE]
#
# For a real restore (docs/DEPLOY.md, "Restore for real"). Delete the file when you are done:
# it holds invoice data.
set -eu
cd "$(dirname "$0")/.."
. scripts/s3.sh
target=${1:-nocap.dump}
newest=$(s3_list backups/ | sort -t / -k 2 -n | tail -n 1)
[ -n "$newest" ] || { echo "no backup in the bucket"; exit 1; }
umask 077
s3_get "$newest" "$target"
echo "downloaded $newest to $target ($(wc -c <"$target" | tr -d ' ') bytes)"
