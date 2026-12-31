#!/bin/bash
# Makes Samba log every sign-in, so that GiggleScope can show the real name.
#   samba-login-names.sh on       switch on
#   samba-login-names.sh off      switch off again
#   samba-login-names.sh status   show the current state
# Samba picks up the change while running, open connections and backups go on.
set -euo pipefail
CONF=${CONF:-/etc/samba/smb.conf}
# Comments need a line of their own in smb.conf, Samba reads them as part of the value otherwise
NOTE='# GiggleScope: log sign-ins'
OLD='# GiggleScope: Anmeldungen protokollieren'   # up to 0.1.3
LINE='log level = 0 auth_json_audit:3'

active() { grep -qxE "[[:space:]]*$LINE" "$CONF"; }
without() { grep -vE "^[[:space:]]*($NOTE|$OLD|$LINE([[:space:]]+($NOTE|$OLD))?)[[:space:]]*\$" "$CONF"; }
fail() { echo "Stopped: $*" >&2; exit 1; }

reload() {
  local pid; pid=$(cat /run/samba/smbd.pid 2>/dev/null || cat /run/smbd.pid 2>/dev/null) || fail "Samba is not running."
  kill -HUP "$pid"
}

# Writes the new version only after it passed the check, permissions and owner stay the same
apply() {
  testparm -s "$1" >/dev/null 2>&1 || fail "The changed configuration of Samba is not valid, nothing changed."
  cp -p "$CONF" "$CONF.before-gigglescope"
  cat "$1" > "$CONF"
  if ! reload; then cat "$CONF.before-gigglescope" > "$CONF"; fail "Reloading did not work, the old version is back."; fi
}

case "${1:-status}" in
  on|off) [ "$(id -u)" = 0 ] || fail "please run it with sudo." ;;
esac
case "${1:-status}" in
  on)
    active && { echo "Already switched on."; exit 0; }
    without | grep -qiE '^[[:space:]]*log[[:space:]]*level[[:space:]]*=' && fail "$CONF already has an entry “log level” of its own."
    grep -qiE '^\[global\]' "$CONF" || fail "Section [global] not found."
    t=$(mktemp); trap 'rm -f "$t"' EXIT
    without | awk -v h="$NOTE" -v z="$LINE" '{print} !f && tolower($0) ~ /^\[global\]/ {print "\t" h "\n\t" z; f=1}' > "$t"
    apply "$t"
    echo "Switched on. Names appear from the next sign-in of a device." ;;
  off)
    without | cmp -s - "$CONF" && { echo "Already switched off."; exit 0; }
    t=$(mktemp); trap 'rm -f "$t"' EXIT
    without > "$t"
    apply "$t"
    echo "Switched off." ;;
  status) active && echo "Switched on." || echo "Switched off." ;;
  *) fail "Usage: $0 on|off|status" ;;
esac
