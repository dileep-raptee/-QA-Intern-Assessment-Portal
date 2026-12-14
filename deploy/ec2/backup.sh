#!/usr/bin/env bash
set -euo pipefail
umask 077
cd /var/backups/qa-portal
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
sqlite3 /var/lib/qa-portal/qa_portal.db ".backup '$stage/qa_portal.db'"
[[ $(sqlite3 "$stage/qa_portal.db" 'pragma integrity_check;') == ok ]]
cp -a /var/lib/qa-portal/submissions "$stage/"
tar -C "$stage" -czf "$stage/archive.tgz" qa_portal.db submissions
mv "$stage/archive.tgz" "qa-$(date -u +%F).tgz"
find . -maxdepth 1 -type f -name 'qa-????-??-??.tgz' -mtime +7 -delete
