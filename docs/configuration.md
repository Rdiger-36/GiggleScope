# Configuration

**English** · [Deutsch](configuration.de.md)

Most settings can be changed on the settings page. All of them can be set as environment variables, in `docker/.env` or below `environment` in a stack. An empty variable counts as not set. GiggleScope checks them at start and names every variable it cannot use.

The environment comes first, then the settings page, then the default. The page shows a variable that is set in the environment but locks it. After saving, GiggleScope restarts itself, which takes a few seconds.

These exist in the environment only: `BIND`, `PORT`, `ALLOWED_HOSTS`, `DATA_DIR`, `SERVICES_DIR`, `SECRET_KEY`, `DOCKER_URL`, `PROXY_LOGS`, `CROWDSEC_DB`, `FAIL2BAN_DB`, `UPDATES_REPORT`, `GEOIP_DIR`, `HOME_IP_FILE`, `TERMINAL_SOCKET` and `TERMINAL_NET`.

Lists are separated by commas. Examples use addresses reserved for documentation.

The settings page has a search that also finds variables by their name. What concerns a single view stands below it in Settings, Views.

## Language

The page follows the language of the browser: German if the browser asks for it, English otherwise. It can be switched on the sign-in page and in Settings, General or My account. The choice counts for this browser. Messages have a language of their own, see `ALERT_LANGUAGE`. Scripts, the terminal and the log of the container are always in English.

## Web server

| Variable | Default | Meaning |
|---|---|---|
| `BIND` | `127.0.0.1` | Address GiggleScope listens on. |
| `PORT` | `8420` | Port GiggleScope listens on. |
| `ALLOWED_HOSTS` | `localhost` | Host names the page may be opened with. |
| `PUBLIC_URL` | empty | Address of the page, used as the link in alerts and for the way back from a login service. |

## Tile

A small page for a dashboard. Settings, Tile shows its address, a preview and the HTML to embed it. There you can also create a key for dashboards without a sign-in, see [views.md](views.md#access-with-a-key).

| Variable | Default | Meaning |
|---|---|---|
| `EMBED_IN` | empty | The one website that may embed the tile `/tile`. Without a key, browsers send the sign-in along only if both share a domain, such as `dashboard.example.com` and `gigglescope.example.com`. |
| `TILE_PATH` | `tile` | Last part of its address: lowercase letters, digits and hyphens. `/tile` keeps working as well. |
| `TILE_TITLE` | empty | Heading in the tile. |
| `TILE_LINK` | empty | Address a click opens. While empty, GiggleScope itself. |
| `TILE_SHOW` | `cpu,mem,gpu,rx,tx,disks,alerts` | What it shows, `none` for nothing. |
| `TILE_LOOK` | `dark` | `dark`, `light` or `auto` for the setting of the device. |

## Colors

Settings, Colors sets them for everybody. A color of your own applies to dark and light, the default colors have a shade for each.

| Variable | Default | Meaning |
|---|---|---|
| `COLORS` | empty | Colors as name=color, for example `accent=#338ced,tx=#e76624`. `accent` is the color of buttons, links, selection and bars on every page. The charts have `cpu`, `mem`, `gpu`, `rx`, `tx`, `disk` and `write`. What is missing keeps its default color. |
| `COLORS_IN` | `tile,overview,performance,history` | Where the charts have colors of their own. Elsewhere they have the accent color, and orange for sending and writing. `none` for nowhere. |

## Sign-in

On first start, GiggleScope writes a one-time code to its log (`docker logs gigglescope`). With it the page creates the first admin. This assistant is closed as soon as there is an account, or if OIDC or the way `proxy` is set up through the environment.

| Variable | Default | Meaning |
|---|---|---|
| `LOGIN_WAYS` | `local,oidc` | Allowed ways: `local` for accounts in GiggleScope, `oidc` for a login service, `proxy` for headers of a reverse proxy. |
| `ALLOWED_GROUP` | `admins` | Group of admins, for the ways `oidc` and `proxy`. |
| `READ_GROUP` | empty | Group that may only look. While empty, users outside `ALLOWED_GROUP` do not get in. |
| `SESSION_HOURS` | `12` | Hours until a new sign-in is needed. |
| `SECOND_FACTOR` | `admins` | Local accounts that need a second factor: `admins`, `all` or `optional`. |
| `TRUSTED_SECOND_FACTOR` | `none` | Ways that ask for a second factor on their own: `oidc`, `proxy` or both. |

Read-only accounts see no logs, visits, terminal, command lines or settings. Logs, the terminal, accounts and the settings of this section need a sign-in with a second factor. Local accounts use an authenticator app. A login service reports it through `amr`. If it does not, or for the way `proxy`, name the way in `TRUSTED_SECOND_FACTOR`, provided it really asks for one.

After five failed tries an address has to wait 15 minutes. So that this does not hit everybody behind the proxy at once, set `PROXY_CONTAINER`. GiggleScope then takes the address of the visitor from the last entry of `X-Forwarded-For`.

### OIDC

| Variable | Default | Meaning |
|---|---|---|
| `OIDC_ISSUER` | empty | Address of the login service as it calls itself, for example `https://auth.example.com`. |
| `OIDC_CLIENT_ID` | empty | Name of GiggleScope at the login service. |
| `OIDC_CLIENT_SECRET` | empty | Credential. |
| `OIDC_SCOPES` | `openid profile groups` | What GiggleScope asks for. Keycloak knows no `groups` until you add it, use `openid profile` and a mapper. |
| `OIDC_GROUPS_CLAIM` | `groups` | Field with the groups, in the token or in the details about the user. |

Register `https://gigglescope.example.com/oidc/callback` as the redirect address there. GiggleScope uses the authorization code flow with PKCE (S256). The role follows the groups at each sign-in.

### Reverse proxy

| Variable | Default | Meaning |
|---|---|---|
| `PROXY_CONTAINER` | empty | Name of the proxy container. Headers from anywhere else do not count. |
| `USER_HEADER` | `Remote-User` | Header with the user, for authentik `X-authentik-username`. |
| `GROUPS_HEADER` | `Remote-Groups` | Header with the groups, separated by commas or `\|`, for authentik `X-authentik-groups`. |
| `NAME_HEADER` | `Remote-Name` | Header with the display name, optional, for authentik `X-authentik-name`. |

Add `proxy` to `LOGIN_WAYS` only if the proxy signs users in and overwrites all three headers of visitors. Otherwise anybody can claim to be an admin.

### Locked out

```bash
docker exec -it gigglescope python3 manage.py
```

lists the commands: new password for an admin, removing a second factor, ending all sessions, and removing a stored setting such as `LOGIN_WAYS`.

## Parts

GiggleScope looks at start what the server offers and shows only that. Processes, performance, history, containers and system services are always on. A part that is off is not queried, has no menu entry, and its addresses answer with 404. The log of the container lists what is on, what was found but is off, and what is missing.

| Variable | Default | Meaning |
|---|---|---|
| `MODULES_ON` | empty | Parts and sources to switch on, separated by commas, even if they are not found. |
| `MODULES_OFF` | empty | Parts and sources to switch off. With `all` only what is in `MODULES_ON` is on. |

A part is a topic. Some parts read from several sources, written with a dot. `MODULES_OFF=storage.mdraid` leaves out one source, `MODULES_OFF=storage` the whole topic. A source in `MODULES_ON` switches its part on as well.

| Part or source | On by default if | Contains |
|---|---|---|
| `services` | a service has an address | playbacks, downloads and the view of services |
| `gpu` | there is a card of Intel or AMD, or `nvidia-smi` | usage of graphics cards and integrated graphics, NVIDIA needs `compose.nvidia.yml` |
| `storage` | one of its sources is there | state of redundant storage and age of snapshots |
| `storage.zfs` | `/dev/zfs` and `zpool` are there | ZFS pools, scrubs and snapshots, needs `compose.zfs.yml` |
| `storage.btrfs` | a Btrfs file system is mounted | devices, errors and scrubs, snapshots of snapper |
| `storage.mdraid` | there is an array | Linux software RAID |
| `tasks` | systemd or a crontab is there | cron jobs and timers |
| `backups` | `BACKUP_REPOS` is set or tasks are found | age of backups, needs `tasks` for their runs |
| `websites` | `SITES`, or `SITE_DOMAIN` with `PROXY_CONTAINER`, is set | reachability, internet connection, certificates |
| `protection` | one of its sources is there | bans and attacks |
| `protection.crowdsec` | the database is there | CrowdSec, needs `compose.crowdsec.yml` |
| `protection.fail2ban` | the database is there and the service is running or enabled | Fail2ban |
| `updates` | one of its sources is there | pending updates and restarts |
| `updates.apt` | package lists are mounted | Debian and Ubuntu, needs `compose.apt.yml` |
| `updates.report` | the report is there | Red Hat, Fedora, SUSE and Arch, needs `scripts/updates-report.sh` |
| `alerts` | always | rules and messages |
| `logs` | never | latest lines of containers and services |
| `visits` | never | visitors and sign-ins, stores addresses |
| `visits.proxy` | `PROXY_CONTAINER` is set | requests from the log of the reverse proxy |
| `visits.login` | `AUTH_CONTAINER` is set | sign-ins from the log of the login service |
| `visits.ssh` | always | sign-ins through SSH |
| `visits.direct` | always | connections that bypass the proxy |
| `visits.samba` | `smb.conf` is there | shares, users and open files |
| `terminal` | never | shell in the browser |

Name every part you rely on in `MODULES_ON`. A source that is missing at start then raises an alert or an error on the page. Otherwise the part disappears.

After `visits` is switched off, stored visits are still deleted once they are older than `VISIT_DAYS`.

## Storage

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | empty | Key for stored credentials, at least 32 random characters, for example from `openssl rand -hex 32`. While empty, GiggleScope creates `secret.key` in `DATA_DIR`. |
| `DATA_DIR` | `/data` | Folder of the databases. |
| `SERVICES_DIR` | `/services` | Folder with services described in files, see [services.md](services.md). |
| `HISTORY_DAYS` | `14` | How long samples per minute are kept. |
| `QUIET_REQUESTS` | empty | Texts from log lines, such as `/api/heartbeat`. Requests that contain one and end with a 5xx answer are not counted as errors. Meant for programs that keep asking for something that does not exist. |
| `VISIT_DAYS` | `7` | How long visits are kept. |

`gigglescope.db` in `DATA_DIR` holds accounts, settings and connected services. Passwords are stored as scrypt hashes, credentials of services encrypted with AES-256-GCM. The encryption protects a copy of the database, not against somebody who can also read `secret.key`. To keep the two apart, set `SECRET_KEY`. Without the key, credentials have to be entered again.

## Host

| Variable | Default | Meaning |
|---|---|---|
| `DOCKER_URL` | `http://127.0.0.1:2375` | API of Docker or Podman, several separated by commas. Use a socket proxy that allows reading only. |
| `NICS` | detected | Network ports to measure. Detected are all ports with real hardware. |
| `MOUNTS` | detected | File systems to show, as `name=path`. Detected is one per drive and ZFS pool, without network drives and `/boot`. A ZFS dataset includes everything below it. |
| `HOST_IPS` | detected | IPv4 addresses of the server itself. |
| `DOCKER_NETS` | `172.16.0.0/12,127.0.0.0/8,::1/128` | Networks that count as internal. Networks of the containers on this server are added by themselves. |
| `DOCKER_NETS_V6` | `fd00::/16` | IPv6 networks of Docker that count as internal for visits. |
| `PORT_NAMES` | `22=SSH` | Names for ports of the host, as `port=name`. |
| `ROUTER_IP` | empty | Router that knows device names. While empty, names are not looked up. |
| `HOME_IP_FILE` | empty | File on the host whose first word is the public address of your own line. |

## Websites

| Variable | Default | Meaning |
|---|---|---|
| `SITE_DOMAIN` | empty | Domain whose sites are read from the configuration of the proxy: BunkerWeb, nginx, Nginx Proxy Manager, SWAG, Apache, Caddy, or Traefik through container labels. |
| `SITES` | empty | Further websites to check, host names only. |
| `SITES_IP` | `127.0.0.1` | Address of the reverse proxy the checks connect to. |
| `SITES_EVERY` | `300` | Seconds between two checks. |
| `RETIRED_SITES` | empty | Websites that stay visible but raise no alert. |
| `INTERNET_CHECK` | `1.1.1.1,9.9.9.9` | Addresses that tell whether there is an internet connection, asked on port 443 with every check of the websites. `none` switches it off. |

## Visits

| Variable | Default | Meaning |
|---|---|---|
| `AUTH_CONTAINER` | empty | Container of the login service: Authelia, authentik or Keycloak. |
| `PROXY_LOGS` | empty | Log files inside the proxy container, `*` allowed, for proxies that do not log to Docker. |

The format is recognized by the lines themselves:

| Proxy | What to set |
|---|---|
| BunkerWeb, nginx, Apache | nothing, as long as the container logs requests |
| Nginx Proxy Manager | `PROXY_LOGS=/data/logs/proxy-host-*_access.log` |
| SWAG | `PROXY_LOGS=/config/log/nginx/access.log` |
| Traefik | `accesslog: {}` in Traefik, better with `format: json`. Browser and referring page need `fields.headers.names` with `User-Agent: keep` and `Referer: keep` |
| Caddy | the `log` directive in every site |

## Snapshots and backups

| Variable | Default | Meaning |
|---|---|---|
| `SNAPSHOT_NAMES` | `autosnap_,zfs-auto-snap` | How the names of automatic ZFS snapshots begin. The default fits sanoid and zfs-auto-snapshot. |
| `SNAPSHOT_HOURS` | `3` | Age in hours after which the latest automatic snapshot raises an alert. |
| `BACKUP_REPOS` | empty | Folders of repositories on this server, as `name=path`. |
| `BACKUP_PATHS` | `/backup` | A task counts as a backup if its command contains one of these. |
| `BACKUP_TASKS` | empty | Exact names of further tasks that count as backups. While empty, tasks named after a known backup program count. |

GiggleScope tells the program from the files of a repository: restic, Borg, Kopia, Duplicati and Proxmox Backup Server. In any other folder, for example of rsnapshot or rsync, the newest entry counts. It opens nothing and needs no password.

## Security

| Variable | Default | Meaning |
|---|---|---|
| `CROWDSEC_DB` | `/crowdsec/crowdsec.db` | Database of CrowdSec inside the container. |
| `FAIL2BAN_DB` | `/var/lib/fail2ban/fail2ban.sqlite3` | Database of Fail2ban on the host. |
| `UPDATES_REPORT` | `/var/lib/gigglescope/updates.tsv` | Report of pending updates on the host. |
| `CVE_LOOKUP` | `off` | `on` shows the CVE numbers of pending security updates and marks those that are being exploited. |
| `GEOIP_DIR` | folder of `CROWDSEC_DB` | Folder with `GeoLite2-City.mmdb` and `GeoLite2-ASN.mmdb`. |

## Alerts

| Variable | Default | Meaning |
|---|---|---|
| `ALERT_LANGUAGE` | `en` | Language of the messages, `en` or `de`. The first setup takes over the language of the page. |
| `QUIET_ALERTS` | empty | Alerts that are shown but not sent, by the beginning of their key, for example `cert:` or `task:borgmatic`. |
| `LIMIT_DISK` | `90` | Percent from which a file system counts as almost full. |
| `LIMIT_CPU` | `90` | Percent of CPU, on average over 30 minutes. |
| `LIMIT_CERT` | `21` | Days before a certificate expires. |

Without a channel alerts appear on the page only. Every channel whose variables are complete is used, several at the same time. `scripts/configure.py --test` sends a test message through all of them.

| Channel | Variables |
|---|---|
| Gotify | `GOTIFY_URL`, `GOTIFY_TOKEN` of an app |
| ntfy | `NTFY_URL` with the topic at the end, `NTFY_TOKEN` if the topic is protected |
| Telegram | `TELEGRAM_TOKEN` of a bot, `TELEGRAM_CHAT` with the number of the chat |
| Discord, Slack, Mattermost | `WEBHOOK_URL` |
| any other address | `WEBHOOK_URL`, receives `title`, `message`, `priority` from 0 to 10 and `link` as JSON |
| Apprise | `APPRISE_URL` of an Apprise API server, for example `http://192.0.2.10:8000/notify/server`. It passes messages on to Pushover, Signal, Matrix and more than a hundred others |
| e-mail | `SMTP_SERVER` as `host:port`, `MAIL_FROM`, `MAIL_TO`, and `SMTP_USER` with `SMTP_PASSWORD` if needed |

E-mail is always encrypted: port 465 from the start, any other port through STARTTLS.

| Variable | Default | Meaning |
|---|---|---|
| `GOTIFY_URL` | empty | Address of Gotify. |
| `NTFY_URL` | empty | Address of the topic, for example `https://ntfy.example.com/server`. |
| `TELEGRAM_CHAT` | empty | Chat that receives the messages. |
| `APPRISE_URL` | empty | Address of a configuration on an Apprise API server. |
| `SMTP_SERVER` | empty | Mail server, without a port 587 counts. |
| `MAIL_FROM` | empty | Sender. |
| `MAIL_TO` | empty | Recipients. |
| `GOTIFY_TOKEN` | empty | Credential. |
| `NTFY_TOKEN` | empty | Credential. |
| `TELEGRAM_TOKEN` | empty | Credential. |
| `WEBHOOK_URL` | empty | Counts as a credential because such addresses contain one. |
| `SMTP_USER` | empty | Credential. |
| `SMTP_PASSWORD` | empty | Credential. |

## Updates of GiggleScope

| Variable | Default | Meaning |
|---|---|---|
| `UPDATE_CHECK` | `on` | `off` never asks GitHub for a newer version. |

With `on`, GiggleScope asks for the newest release while an admin has Settings, Info open, at most every six hours. A pre-release, which every 0.x version is, hears of newer pre-releases too, a stable version only of stable ones. The request carries nothing about the server. Nothing is downloaded or installed.

## Terminal

| Variable | Default | Meaning |
|---|---|---|
| `TERMINAL_SOCKET` | `/run/terminal/ttyd.sock` | Socket file of the terminal container. |
| `TERMINAL_IDLE` | `1800` | Seconds without input or output until the terminal disconnects. |
| `TERMINAL_NET` | empty | Network of the terminal container, for example `172.30.242.0/24`. |

Only `compose.terminal.yml` reads `TERMINAL_USER` (the user who signs in), `TERMINAL_PORT` (22), `TERMINAL_NAME` and `TERMINAL_HOST` (the server as seen from the terminal container, by default the first address of `TERMINAL_NET`). There `TERMINAL_NET` defaults to `172.30.242.0/24`.

## Several instances

A second GiggleScope on the same server needs a folder of its own. `setup.sh` notices the first one and chooses other names and ports. By hand, its `.env` needs another `COMPOSE_PROJECT_NAME`, `PORT` and `CONTAINER_NAME`, the name of the container. The other containers are called the same with `-terminal` and `-docker` at the end. The terminal needs a `TERMINAL_NET` of its own, a second Docker access another `DOCKER_PROXY_PORT` with a matching `DOCKER_URL`. Only Compose reads `CONTAINER_NAME` and `DOCKER_PROXY_PORT`.

## Services

Services can be connected on the settings page, also several of the same kind. In the environment, a service appears as soon as `<NAME>_URL` is set. GiggleScope detects where a service runs: it compares the address with the addresses and published ports of the containers, then looks for the usual name. If that is wrong, for example because a reverse proxy lies in between, choose the place under "Runs on" or set `<NAME>_CONTAINER` to the name of the container, to `@other` for another device or to `@server` for this server without a container.

| Service | Variables besides `_URL` | Usual container |
|---|---|---|
| AdGuard Home | `ADGUARD_USER`, `ADGUARD_PASSWORD` | `adguardhome` |
| Bazarr | `BAZARR_API_KEY` | `bazarr` |
| Emby | `EMBY_API_KEY` | `emby` |
| Home Assistant | `HOMEASSISTANT_TOKEN` | `homeassistant` |
| Immich | `IMMICH_API_KEY` | `immich_server` |
| Jellyfin | `JELLYFIN_API_KEY` | `jellyfin` |
| Lidarr | `LIDARR_API_KEY` | `lidarr` |
| Nextcloud | `NEXTCLOUD_TOKEN` | `nextcloud` |
| NZBGet | `NZBGET_USER`, `NZBGET_PASSWORD` | `nzbget` |
| Paperless-ngx | `PAPERLESS_TOKEN` | `paperless` |
| Pi-hole 6 | `PIHOLE_PASSWORD` | `pihole` |
| Plex | `PLEX_TOKEN`, optional | `plex` |
| Prowlarr | `PROWLARR_API_KEY` | `prowlarr` |
| qBittorrent | `QBITTORRENT_USER`, `QBITTORRENT_PASSWORD` | `qbittorrent` |
| Radarr | `RADARR_API_KEY` | `radarr` |
| SABnzbd | `SABNZBD_API_KEY` | `sabnzbd` |
| Scrutiny | none | `scrutiny` |
| Seerr, Overseerr, Jellyseerr | `SEERR_API_KEY` | `seerr` |
| Sonarr | `SONARR_API_KEY` | `sonarr` |
| Tautulli | `TAUTULLI_API_KEY` | `tautulli` |
| Tdarr | none | `tdarr` |
| Tracearr | `TRACEARR_API_KEY` | `tracearr` |
| Transmission | `TRANSMISSION_USER`, `TRANSMISSION_PASSWORD`, optional | `transmission` |

Any other program can be connected with its address alone or described in a file, see [services.md](services.md).

`scripts/configure.py` asks for addresses and keys, checks them against the service and writes them to `docker/.env`, for those who prefer the command line. `scripts/configure.py --check` only checks.
