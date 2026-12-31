#!/bin/bash
# Writes pending updates to a file twice a day, so that GiggleScope can show them. For dnf, zypper and pacman.
# Debian and Ubuntu do not need it, there compose.apt.yml is enough.
#   updates-report.sh on       set up a systemd timer and write the first report
#   updates-report.sh off      remove the timer, its copy of this script and the report
#   updates-report.sh run      write the report once
#   updates-report.sh status   show the current state
# It only looks for updates and installs nothing.
set -euo pipefail
DIR=${DIR:-/var/lib/gigglescope}
UNIT=/etc/systemd/system/gigglescope-updates
SELF=/usr/local/sbin/gigglescope-updates-report

fail() { echo "Stopped: $*" >&2; exit 1; }
root() { [ "$(id -u)" = 0 ] || fail "please run it with sudo."; }

# Each reader prints: name, old version, new version, 1 for security or 0, separated by tabs. dnf adds the vulnerabilities

# "package.arch CVE" for every advisory about a pending update, for dnf 4 and dnf 5
dnf_cves() {
  { dnf -q updateinfo list --updates cves 2>/dev/null | awk '$1 ~ /^CVE-/ && NF == 3 {print $3, $1}'
    dnf -q advisory info --updates --security 2>/dev/null | awk '
      function flush(  p, c) {for (p in pkg) for (c in cve) print p, c; split("", pkg); split("", cve)}
      /^Name +: / {flush()} /^ *Packages +: / {on = 1} /^ *(Modules|Collection|Title|Id|Type|Url) +: / {on = 0}
      on && $NF ~ /-[^-]+-[^-]+\.[a-z0-9_]+$/ {pkg[$NF] = 1}
      {s = $0; while (match(s, /CVE-[0-9]+-[0-9]+/)) {cve[substr(s, RSTART, RLENGTH)] = 1; s = substr(s, RSTART + RLENGTH)}}
      END {flush()}'
  } | awk '{arch = $1; sub(/.*\./, "", arch); name = $1; sub(/-[^-]+-[^-]+$/, "", name); print name "." arch, $2}' | sort -u
}
from_dnf() {
  local all sec=0 cves
  # 100 means that there are updates, 0 that there are none
  all=$(dnf -q check-update --refresh) || [ $? = 100 ] || fail "dnf check-update failed."
  sec=$(dnf -q check-update --security) || [ $? = 100 ] || fail "dnf check-update --security failed."
  cves=$(dnf_cves) || true
  echo "# security yes"
  # Whatever follows "Obsoleting Packages" is no update
  awk 'FNR == 1 {part++} /^Obsoleting/ {skip[part] = 1} skip[part] || NF != 3 || $1 !~ /\.[a-z0-9_]+$/ {next}
       part == 1 {s[$1] = 1; next} {print $1 "\t" $2 "\t" (($1 in s) ? 1 : 0)}' <(echo "$sec") <(echo "$all") |
  while IFS=$'\t' read -r name new flag; do
    printf '%s\t%s\t%s\t%s\t%s\n' "${name%.*}" "$(rpm -q --qf '%{VERSION}-%{RELEASE}\n' "$name" 2>/dev/null | tail -1 | grep -v ' ' || true)" "$new" "$flag" "$(awk -v n="$name" '$1 == n {printf "%s%s", c++ ? "," : "", $2}' <<< "$cves")"
  done
}
from_zypper() {
  zypper -q --non-interactive refresh >/dev/null || fail "zypper refresh failed."
  echo "# security no"
  zypper -q --non-interactive list-updates | awk -F' *[|] *' '$1 ~ /^v/ {print $3 "\t" $4 "\t" $5 "\t-"}'
}
from_pacman() {
  command -v checkupdates >/dev/null || fail "checkupdates is missing, it belongs to the package pacman-contrib."
  local all
  # 2 means that there are no updates
  all=$(checkupdates --nocolor) || [ $? = 2 ] || fail "checkupdates failed."
  echo "# security no"
  awk 'NF == 4 {print $1 "\t" $2 "\t" $4 "\t-"}' <<< "$all"
}

run() {
  local tool t
  for tool in dnf zypper pacman; do
    command -v "$tool" >/dev/null || continue
    mkdir -p "$DIR"
    t=$(mktemp "$DIR/.updates.XXXXXX")
    # The old report stays if the search fails, its age then shows on the page
    if ! ("from_$tool") > "$t"; then rm -f "$t"; exit 1; fi
    chmod 644 "$t"
    mv "$t" "$DIR/updates.tsv"
    return
  done
  fail "Found neither dnf nor zypper nor pacman."
}

case "${1:-status}" in
  run) root; run ;;
  on)
    root
    run
    install -m 755 "$0" "$SELF"
    printf '[Unit]\nDescription=Report pending updates to GiggleScope\nAfter=network-online.target\nWants=network-online.target\n\n[Service]\nType=oneshot\nExecStart=%s run\n' "$SELF" > "$UNIT.service"
    printf '[Unit]\nDescription=Report pending updates to GiggleScope\n\n[Timer]\nOnCalendar=*-*-* 06,18:00\nRandomizedDelaySec=30m\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n' > "$UNIT.timer"
    systemctl daemon-reload
    systemctl enable --now gigglescope-updates.timer
    echo "Switched on. Restart GiggleScope once so that it finds the report." ;;
  off)
    root
    systemctl disable --now gigglescope-updates.timer 2>/dev/null || true
    rm -f "$UNIT.service" "$UNIT.timer" "$SELF" "$DIR/updates.tsv"
    systemctl daemon-reload
    echo "Switched off." ;;
  status)
    if [ -e "$UNIT.timer" ]; then echo "Switched on, $(grep -vc '^#' "$DIR/updates.tsv" 2>/dev/null || true) updates in the last report."; else echo "Switched off."; fi ;;
  *) fail "on, off, run or status." ;;
esac
