#!/usr/bin/env bash
# Sets up GiggleScope with Docker Compose: asks two questions, detects the rest, writes .env and starts. Needs no sudo,
# except with Podman, which only shows root the containers of the whole server.
#   setup.sh             first setup
#   setup.sh terminal    adds the terminal in the browser
#   setup.sh update      fetches the newest version and starts it
#   setup.sh uninstall   removes the containers, on request also all data
set -euo pipefail

say() { printf '%s\n' "$*"; }
fail() { printf 'Stopped: %s\n' "$*" >&2; exit 1; }

# ask QUESTION DEFAULT: the answer, or the default after Enter
ask() {
  local a
  read -r -p "$1${2:+ [$2]}: " a || fail "no input."
  printf '%s' "${a:-$2}"
}

# yes QUESTION: Enter means yes
yes() {
  local a
  read -r -p "$1 [Y/n]: " a || fail "no input."
  [[ -z $a || $a =~ ^[JjYy] ]]
}

# sure QUESTION: for what cannot be undone, Enter means no
sure() {
  local a
  read -r -p "$1 [y/N]: " a || fail "no input."
  [[ $a =~ ^[JjYy] ]]
}

# Podman understands the commands of Docker. Without Docker every docker below means Podman
ENGINE=docker
choose_engine() {
  if command -v docker >/dev/null && ! docker --version 2>/dev/null | grep -qi podman; then return; fi
  command -v podman >/dev/null || return 0
  ENGINE=podman
  docker() { podman "$@"; }
}

# Compose with the settings of .env. podman-compose does not take the list of files and the name of the project from there
compose() {
  local files name
  files=$(setting COMPOSE_FILE); name=$(setting COMPOSE_PROJECT_NAME)
  [ "$ENGINE" = docker ] || export COMPOSE_FILE="${files:-compose.yml}" COMPOSE_PROJECT_NAME="${name:-gigglescope}" PODMAN_COMPOSE_WARNING_LOGS=false
  docker compose "$@"
}

# The home folder of whoever called sudo
home() {
  local h=""
  [ -z "${SUDO_USER:-}" ] || h=$(getent passwd "$SUDO_USER" | cut -d: -f6)
  echo "${h:-$HOME}"
}

# One value from .env, quotes removed
setting() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1 | tr -d "\"'"; }

# put NAME VALUE: replaces the line in .env, also one that is commented out, and keeps everything else
put() {
  local t; t=$(mktemp .env.XXXXXX)
  NAME=$1 VALUE=$2 awk 'BEGIN { n = ENVIRON["NAME"]; v = ENVIRON["VALUE"] }
    !done && (index($0, n "=") == 1 || index($0, "#" n "=") == 1) { print n "=" v; done = 1; next }
    index($0, n "=") != 1 { print }
    END { if (!done) print n "=" v }' .env > "$t"
  chmod 600 "$t"; mv "$t" .env
}

# add_part FILE: joins an optional Compose file
add_part() {
  local now; now=$(setting COMPOSE_FILE)
  now=${now:-compose.yml}
  case ":$now:" in *":$1:"*) ;; *) put COMPOSE_FILE "$now:$1" ;; esac
}

# An IPv4 address as a number
number() { local IFS=.; set -- $1; echo $((($1 << 24) + ($2 << 16) + ($3 << 8) + $4)); }

# overlap NET NET: whether two networks share addresses
overlap() {
  local bits=${1#*/}
  [ "${2#*/}" -ge "$bits" ] || bits=${2#*/}
  [ "$bits" -gt 0 ] || return 0
  [ $(($(number "${1%/*}") >> (32 - bits))) = $(($(number "${2%/*}") >> (32 - bits))) ]
}

# Networks in use, from Docker and the routes of the server
used_nets() {
  local ids; ids=$(docker network ls -q)
  # shellcheck disable=SC2086  # one argument per network
  { docker network inspect $ids --format "{{range $([ "$ENGINE" = podman ] && echo .Subnets || echo .IPAM.Config)}}{{.Subnet}} {{end}}"; ip -4 route 2>/dev/null || true; } |
    tr ' ' '\n' | grep -E '^[0-9]+(\.[0-9]+){3}/[0-9]+$' | sort -u
}

# free_net USED: the first /24 that overlaps with none of them
free_net() {
  local base n net u
  for base in 172.30 172.29 172.28 172.27 10.213; do
    for n in 242 243 244 245 246 247 248 249 250; do
      net=$base.$n.0/24
      for u in $1; do overlap "$net" "$u" && continue 2; done
      echo "$net"; return
    done
  done
  return 1
}

# Whether something answers at ADDRESS PORT
busy() { (exec 3<>"/dev/tcp/$1/$2") 2>/dev/null; }

# free_port ADDRESS FIRST
free_port() {
  local p=$2
  while busy "$1" "$p" || busy 127.0.0.1 "$p"; do p=$((p + 1)); done
  echo "$p"
}

# Whether a Docker API that lists containers answers at this local port
docker_api() {
  local line
  line=$( (exec 3<>"/dev/tcp/127.0.0.1/$1" && printf 'GET /containers/json HTTP/1.0\r\nHost: localhost\r\n\r\n' >&3 && head -1 <&3) 2>/dev/null) || return 1
  [[ $line == HTTP/1.*\ 200* ]]
}

# Running containers that look like a reverse proxy: name and image
proxies() {
  docker ps --format '{{.Names}} {{.Image}}' | grep -iE 'traefik|caddy|nginx|npm|swag|bunker|haproxy|envoy|zoraxy|cosmos|pangolin|apache|httpd' | grep -viE 'exporter|crowdsec|redis|postgres|mariadb|mysql|scheduler|autoconf' || true
}

# The address of this server a container can reach: the gateway of one of its networks, as far as that is the server itself
address_for() {
  local g own
  [ "$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$1")" != host ] || { echo 127.0.0.1; return; }
  own=" $(ip -4 -o addr | awk '{ sub("/.*", "", $4); print $4 }' | tr '\n' ' ')"
  for g in $(docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}} {{end}}' "$1"); do
    case "$own" in *" $g "*) echo "$g"; return ;; esac
  done
  return 1
}

# Address of this server in the home network
lan_address() { ip -4 route get 192.0.2.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1; }

timezone() {
  local z; z=$(readlink -f /etc/localtime 2>/dev/null | sed -n 's|.*/zoneinfo/||p')
  echo "${z:-Etc/UTC}"
}

# Folder with the data of CrowdSec, installed on the server or in a container
crowdsec_data() {
  local c s
  if [ -d /var/lib/crowdsec/data ]; then echo /var/lib/crowdsec/data; return; fi
  for c in $(docker ps --format '{{.Names}} {{.Image}}' | grep -i crowdsec | cut -d' ' -f1); do
    s=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/crowdsec/data"}}{{.Source}}{{end}}{{end}}' "$c")
    [ -z "$s" ] || { echo "$s"; return; }
  done
}

# Everything that would fail later with a message nobody understands
check_server() {
  if [ "$ENGINE" = podman ]; then check_podman; return; fi
  command -v docker >/dev/null || fail "Docker is missing."
  docker info >/dev/null 2>&1 || fail "Docker does not answer. Is it running, and may your user use it (group docker)?"
  docker compose version >/dev/null 2>&1 || fail "Docker Compose is missing (docker compose version)."
  [ "$(docker info -f '{{.CgroupVersion}}')" = 2 ] || fail "GiggleScope needs cgroup v2, this server still uses v1."
  [ -d /run/systemd/system ] || say "Note: this system does not use systemd. Tasks, services and parts of the logs stay empty."
}

# The same for Podman. Its interface and the start of containers after a reboot are services that are off by default
check_podman() {
  local s
  [ "$(id -u)" = 0 ] || fail "With Podman this needs root: sudo $0. Without it GiggleScope would only see your own containers."
  podman compose version >/dev/null 2>&1 || fail "Compose is missing for Podman. Install podman-compose."
  [ "$(podman info -f '{{.Host.CgroupsVersion}}')" = v2 ] || fail "GiggleScope needs cgroup v2, this server still uses v1."
  [ -d /run/systemd/system ] || fail "With Podman GiggleScope needs systemd."
  for s in podman.socket podman-restart.service; do
    systemctl is-enabled --quiet "$s" 2>/dev/null && continue
    yes "Switch on $s? $([ "$s" = podman.socket ] && echo "GiggleScope reads the list of containers through it." || echo "It starts containers again after a reboot, all that are set to always restart.")" || {
      [ "$s" != podman.socket ] || fail "Without podman.socket there are no containers to show."
      continue
    }
    if [ "$s" = podman.socket ]; then systemctl enable --now "$s"; else systemctl enable "$s"; fi
  done
  systemctl start podman.socket
}

# Up to 0.1.3 .env and services lay one folder higher
adopt() {
  local f
  [ ! -e .env ] && [ -e ../.env ] || return 0
  say "Found the settings of an older version, moving them into this folder."
  mv ../.env .env
  for f in ../services/*.yml ../services/*.yaml; do [ ! -e "$f" ] || mv "$f" services/; done
  # The volume is named after the project, which used to be the folder
  [ -n "$(setting COMPOSE_PROJECT_NAME)" ] || put COMPOSE_PROJECT_NAME "$(basename "$(cd .. && pwd)" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-')"
  case ":$(setting COMPOSE_FILE):" in *:compose.terminal.yml:*) say "The terminal needs a new key once, the view Terminal guides you through it. You can delete the old folder ../terminal/key afterwards." ;; esac
}

# Starts everything and waits until the page answers. Prints the one-time code if nobody has signed up yet
start() {
  local name code="" state="" i
  name=$(setting CONTAINER_NAME); name=${name:-gigglescope}
  compose up -d
  for i in $(seq 60); do
    code=$(docker logs "$name" 2>&1 | sed -n 's/.*one-time code \([^,]*\),.*/\1/p' | tail -1)
    if [ "$ENGINE" = docker ]; then
      state=$(docker inspect -f '{{.State.Status}} {{.State.Health.Status}}' "$name")
    elif busy "$(setting BIND)" "$(setting PORT)"; then
      state="running healthy"   # Podman checks for the first time after a minute, so ask the page
    fi
    if [ -n "$code" ] || [ "$state" = "running healthy" ]; then break; fi
    [ "$i" -lt 60 ] || fail "GiggleScope does not start. The reason: $ENGINE logs $name"
    sleep 1
  done
  say ""
  say "GiggleScope is running: $(address)"
  [ -z "$code" ] || say "One-time code for the setup: $code (valid for 30 minutes, $ENGINE restart $name creates a new one)"
}

# Where to open the page
address() {
  local url; url=$(setting PUBLIC_URL)
  echo "${url:-http://localhost:$(setting PORT)}"
}

first() {
  local name=gigglescope domain="" proxy="" bind=127.0.0.1 port list count choice="" parts=compose.yml crowdsec api=2375 own="" i
  [ ! -e .env ] || fail "There already is an .env, nothing changed. Possible are: $0 terminal, $0 update, $0 uninstall"

  say "Setting up GiggleScope. Enter takes the suggestion in brackets."
  say ""
  i=2
  while docker container inspect "$name" >/dev/null 2>&1; do name=gigglescope-$i; i=$((i + 1)); done
  [ "$name" = gigglescope ] || say "There already is a container gigglescope. This second installation is called $name."

  say "Under which domain shall the page run? For example gigglescope.example.com"
  while :; do
    domain=$(ask "Domain, empty = only try it out without a domain" "")
    domain=${domain#http://}; domain=${domain#https://}; domain=${domain%%/*}
    [[ -z $domain || $domain =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] && break
    say "This is not a valid name."
  done

  if [ -n "$domain" ]; then
    list=$(proxies); count=$(grep -c . <<< "$list" || true)
    say ""; say "Which reverse proxy forwards the domain?"
    [ "$count" = 0 ] || awk '{ printf "  %d  Container %s (%s)\n", NR, $1, $2 }' <<< "$list"
    say "  h  One on this server without Docker"
    say "  o  One on another device"
    while :; do
      choice=$(ask "Choice or name of a container" "$([ "$count" = 0 ] && echo h || echo 1)")
      case $choice in
        h) break ;;
        o) bind=$(lan_address); bind=$(ask "Address of this server in the home network" "$bind"); break ;;
        *) if [[ $choice =~ ^[0-9]+$ ]]; then proxy=$(sed -n "${choice}p" <<< "$list" | cut -d' ' -f1); else proxy=$choice; fi
           if [ -n "$proxy" ] && docker container inspect "$proxy" >/dev/null 2>&1; then
             bind=$(address_for "$proxy") || bind=$(ask "At which address does $proxy reach this server?" "$(lan_address)")
             break
           fi
           proxy=""; say "This container does not exist." ;;
      esac
    done
  fi

  [ "$ENGINE" = docker ] || parts=$parts:compose.podman.yml
  port=$(free_port "$bind" 8420)
  if ! docker_api "$api"; then
    api=$(free_port 127.0.0.1 "$api"); parts=$parts:compose.docker.yml; own=1
  fi
  if [ -r /var/lib/dpkg/status ] && [ -d /etc/apt ]; then parts=$parts:compose.apt.yml; fi
  if [ -e /dev/zfs ]; then parts=$parts:compose.zfs.yml; fi
  if [ -e /dev/nvidia0 ] && [ -e /dev/nvidiactl ] && [ -e /dev/nvidia-uvm ] && [ "$ENGINE" = docker ] && docker info -f '{{json .Runtimes}}' | grep -q nvidia; then parts=$parts:compose.nvidia.yml; fi
  if [ "$(cat /sys/fs/selinux/enforce 2>/dev/null)" = 1 ]; then parts=$parts:compose.selinux.yml; fi
  crowdsec=$(crowdsec_data)
  [ -z "$crowdsec" ] || parts=$parts:compose.crowdsec.yml

  say ""
  say "This is how it will be set up:"
  say "  Page       ${domain:+https://}${domain:-only on this server}"
  say "  Listens    $bind:$port"
  say "  Proxy      ${proxy:-without a container}"
  say "  $([ "$ENGINE" = podman ] && echo Podman || echo Docker)     $([ -n "$own" ] && echo "own access that may only read" || echo "existing access on port $api")"
  say "  Parts      $(tr ':' ' ' <<< "$parts" | sed 's/compose\.yml//; s/compose\.//g; s/\.yml//g; s/^ *//')"
  say ""
  yes "Save the settings and start?" || { say "Nothing changed."; exit 0; }

  (umask 077; cp .env.example .env); chmod 600 .env
  put COMPOSE_FILE "$parts"
  put TZ "$(timezone)"
  put BIND "$bind"
  put PORT "$port"
  put ALLOWED_HOSTS "${domain:-localhost}"
  put PUBLIC_URL "${domain:+https://}$domain"
  put PROXY_CONTAINER "$proxy"
  put DOCKER_URL "http://127.0.0.1:$api"
  [ -z "$own" ] || [ "$ENGINE" = docker ] || put DOCKER_SOCKET /run/podman/podman.sock
  [ -z "$own" ] || [ "$api" = 2375 ] || put DOCKER_PROXY_PORT "$api"
  [ -z "$crowdsec" ] || put CROWDSEC_DATA "$crowdsec"
  [ "$name" = gigglescope ] || { put COMPOSE_PROJECT_NAME "$name"; put CONTAINER_NAME "$name"; }

  start
  say ""
  if [ -n "$domain" ]; then
    say "Still to do: forward $domain to http://$bind:$port in the reverse proxy."
    say "If it does not get through, the firewall of this server usually blocks port $port."
    [ "$choice" != o ] || say "The port is now open in the home network. Allow it in the firewall for the proxy only, and never forward it on the router."
  else
    say "From another computer: ssh -L $port:127.0.0.1:$port ${SUDO_USER:-$(id -un)}@${HOSTNAME:-server}, then open the address above in the browser."
  fi
}

terminal() {
  local user port net
  [ -e .env ] || fail "Set up GiggleScope first: $0"
  [ -r /etc/ssh/ssh_host_ed25519_key.pub ] || fail "SSH is missing on this server (/etc/ssh/ssh_host_ed25519_key.pub)."
  case ":$(setting COMPOSE_FILE):" in *:compose.terminal.yml:*) yes "The terminal is already set up. Change user and port?" || return 0 ;; esac
  user=$(setting TERMINAL_USER); port=$(setting TERMINAL_PORT)
  if [ -z "$user" ]; then user=${SUDO_USER:-$(id -un)}; fi
  # Whoever is signed in through SSH already uses the right port
  if [ -z "$port" ]; then port=$(cut -d' ' -f4 <<< "${SSH_CONNECTION:-}"); fi
  user=$(ask "As which user shall the terminal sign in?" "$user")
  id "$user" >/dev/null 2>&1 || fail "There is no user $user on this server."
  port=$(ask "Port of SSH" "${port:-22}")
  [[ $port =~ ^[0-9]+$ ]] && [ "$port" -ge 1 ] && [ "$port" -le 65535 ] || fail "$port is not a port."
  net=$(setting TERMINAL_NET)
  if [ -z "$net" ]; then net=$(free_net "$(used_nets)") || fail "No free network found, please set TERMINAL_NET in the .env."; fi
  put TERMINAL_USER "$user"; put TERMINAL_PORT "$port"; put TERMINAL_NET "$net"
  add_part compose.terminal.yml
  start
  say ""
  say "Now switch on the terminal on the page in Settings, Views, and open it."
  say "The first time you choose the passphrase there and get a command that allows the key on the server."
}

update() {
  [ -e .env ] || fail "Set up GiggleScope first: $0"
  if [ "$ENGINE" = podman ]; then compose pull; else compose pull --ignore-buildable; fi
  start
}

# forget NAME FILE: removes the key of the terminal from authorized_keys, all other lines stay
forget() {
  local t code=0; t=$(mktemp "$2.XXXXXX")
  grep -v " $1\$" "$2" > "$t" || code=$?
  # 1 means that no line is left. Everything else is an error, and the file has to stay as it is
  [ "$code" -le 1 ] || { rm -f "$t"; fail "$2 cannot be read, nothing changed."; }
  cat "$t" > "$2"   # into the same file, so that owner, permissions and a link stay
  rm -f "$t"
}

# Other GiggleScopes that read Docker through the access of this one
dependents() {
  local c
  for c in $(docker ps --format '{{.Names}} {{.Image}}' | grep -i gigglescope | cut -d' ' -f1); do
    [ "$c" = "$1" ] || ! docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | grep -qxF "DOCKER_URL=$2" || echo "$c"
  done
}

uninstall() {
  local name project volumes others keys all="" v
  [ -e .env ] || fail "Nothing is set up here."
  keys=$(home)/.ssh/authorized_keys
  name=$(setting CONTAINER_NAME); name=${name:-gigglescope}
  project=$(setting COMPOSE_PROJECT_NAME); project=${project:-gigglescope}
  volumes=$(docker volume ls -q --filter "label=com.docker.compose.project=$project")

  say "These containers will be removed:"
  docker ps -a --filter "label=com.docker.compose.project=$project" --format '{{.Names}}' | sed 's|^|  |'
  case ":$(setting COMPOSE_FILE):" in *:compose.docker.yml:*)
    others=$(dependents "$name" "$(setting DOCKER_URL)")
    [ -z "$others" ] || say "Careful: the access to Docker is also used by $(tr '\n' ' ' <<< "$others")which will see no containers any more." ;;
  esac
  sure "Remove GiggleScope?" || { say "Nothing changed."; exit 0; }
  if [ -n "$volumes" ]; then
    say ""
    say "Accounts, settings and history are in: $(tr '\n' ' ' <<< "$volumes")"
    if sure "Delete this data and the .env for good as well? This cannot be undone."; then all=1; fi
  fi

  if [ -n "$all" ]; then
    compose down --remove-orphans --rmi all
    for v in $volumes; do docker volume rm "$v" >/dev/null; done
    rm -f .env
  else
    compose down --remove-orphans
  fi

  say ""
  if [ -f "$keys" ] && grep -q " $name-terminal\$" "$keys"; then
    if yes "Remove the key of the terminal from $keys?"; then forget "$name-terminal" "$keys"; fi
  elif grep -q "terminal-key" <<< "$volumes"; then
    say "If another user allowed the key of the terminal, they remove it like this: sed -i '/ $name-terminal\$/d' ~/.ssh/authorized_keys"
  fi
  if [ -n "$all" ]; then
    say "GiggleScope is removed. Only this folder is left, with your own descriptions in services. You can delete it."
  else
    say "The containers are removed, data and .env are still there. Start again: $([ "$ENGINE" = podman ] && echo "sudo ./setup.sh update" || echo "docker compose up -d")"
  fi
  [ ! -e /etc/systemd/system/gigglescope-updates.timer ] || say "The report about updates is still running: sudo ../scripts/updates-report.sh off"
  say "Remove the domain and its forwarding in the reverse proxy yourself."
}

main() {
  cd "$(dirname "${BASH_SOURCE[0]}")"
  case "${1:-}" in
    -h|--help|help) sed -n '2,6s/^# *//p' setup.sh; exit 0 ;;
  esac
  choose_engine
  check_server
  adopt
  case "${1:-}" in
    "") first ;;
    terminal) terminal ;;
    # Runs again after git pull, because this file may have changed
    update) git -C .. pull --ff-only; exec bash ./setup.sh pulled ;;
    pulled) update ;;
    uninstall) uninstall ;;
    *) fail "Unknown: $1. Possible are: terminal, update, uninstall" ;;
  esac
}

# The tests load the functions without starting anything
if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi
