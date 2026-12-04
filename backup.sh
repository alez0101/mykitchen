#!/usr/bin/env sh
# A consistent copy of the database plus the photos. Usage: ./backup.sh <data dir> <backup dir> [days to keep, default 14]
# Not in the backup: the Anthropic key and the photos people sent the Sous Chef.
set -eu
D=$(cd "$1" && pwd); mkdir -p "$2"; B=$(cd "$2" && pwd); umask 077; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
python3 -c 'import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); assert d.execute("PRAGMA integrity_check").fetchone()[0]=="ok"' "$D/kitchen.db" "$T/kitchen.db"
set --  "${3:-14}" ; for x in photos config.toml custom; do [ ! -e "$D/$x" ] || cp -R "$D/$x" "$T/"; done
tar -czf "$B/mykitchen-$(date +%Y%m%d-%H%M%S).tgz" -C "$T" .
find "$B" -name 'mykitchen-*.tgz' -mtime "+$1" -delete
