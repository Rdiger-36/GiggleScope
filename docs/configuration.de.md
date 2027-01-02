# Konfiguration

[English](configuration.md) · **Deutsch**

Die meisten Einstellungen lassen sich auf der Einstellungsseite ändern. Alle lassen sich als Umgebungsvariablen setzen, in `docker/.env` oder unter `environment` in einem Stack. Eine leere Variable gilt als nicht gesetzt. GiggleScope prüft sie beim Start und nennt jede Variable, mit der es nichts anfangen kann.

Zuerst gilt die Umgebung, dann die Einstellungsseite, dann die Vorgabe. Eine in der Umgebung gesetzte Variable zeigt die Seite an, sperrt sie aber. Nach dem Speichern startet GiggleScope sich selbst neu, das dauert ein paar Sekunden.

Diese gibt es nur in der Umgebung: `BIND`, `PORT`, `ALLOWED_HOSTS`, `DATA_DIR`, `SERVICES_DIR`, `SECRET_KEY`, `DOCKER_URL`, `PROXY_LOGS`, `CROWDSEC_DB`, `FAIL2BAN_DB`, `UPDATES_REPORT`, `GEOIP_DIR`, `HOME_IP_FILE`, `TERMINAL_SOCKET` und `TERMINAL_NET`.

Listen werden durch Kommas getrennt. Beispiele nutzen Adressen, die für Dokumentation reserviert sind.

Die Einstellungsseite hat eine Suche, die auch Variablen nach ihrem Namen findet. Was eine einzelne Ansicht betrifft, steht dort unter Ansichten direkt bei ihr.

## Sprache

Die Seite richtet sich nach der Sprache des Browsers: Deutsch, wenn der Browser danach fragt, sonst Englisch. Umschalten lässt sie sich auf der Anmeldeseite und unter Einstellungen, Allgemein oder Mein Konto. Die Wahl gilt für diesen Browser. Meldungen haben eine eigene Sprache, siehe `ALERT_LANGUAGE`. Skripte, das Terminal und das Protokoll des Containers sind immer englisch.

## Webserver

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `BIND` | `127.0.0.1` | Adresse, an der GiggleScope lauscht. |
| `PORT` | `8420` | Port, an dem GiggleScope lauscht. |
| `ALLOWED_HOSTS` | `localhost` | Hostnamen, unter denen die Seite geöffnet werden darf. |
| `PUBLIC_URL` | leer | Adresse der Seite, für den Link in Warnungen und den Rückweg von einem Anmeldedienst. |

## Kachel

Eine kleine Seite für ein Dashboard. Einstellungen, Kachel zeigt ihre Adresse, eine Vorschau und das HTML zum Einbetten. Dort lässt sich auch ein Schlüssel für Dashboards ohne Anmeldung erzeugen, siehe [views.de.md](views.de.md#zugriff-mit-schlüssel).

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `EMBED_IN` | leer | Die eine Webseite, die die Kachel `/tile` einbetten darf. Ohne Schlüssel schicken Browser die Anmeldung nur mit, wenn beide zur selben Domain gehören, etwa `dashboard.example.com` und `gigglescope.example.com`. |
| `TILE_PATH` | `tile` | Letzter Teil ihrer Adresse: kleine Buchstaben, Ziffern und Bindestriche. `/tile` geht weiterhin. |
| `TILE_TITLE` | leer | Überschrift in der Kachel. |
| `TILE_LINK` | leer | Adresse, die ein Klick öffnet. Leer bedeutet GiggleScope selbst. |
| `TILE_SHOW` | `cpu,mem,gpu,rx,tx,disks,alerts` | Was sie zeigt, `none` für nichts. |
| `TILE_LOOK` | `dark` | `dark`, `light` oder `auto` für die Einstellung des Geräts. |

## Farben

Einstellungen, Farben legt sie für alle fest. Eine eigene Farbe gilt für dunkel und hell, die Standardfarben haben für beide einen eigenen Ton.

| Variable | Standard | Bedeutung |
|---|---|---|
| `COLORS` | leer | Farben als Name=Farbe, zum Beispiel `accent=#338ced,tx=#e76624`. `accent` ist die Farbe von Knöpfen, Links, Auswahl und Balken auf allen Seiten. Die Graphen haben `cpu`, `mem`, `gpu`, `rx`, `tx`, `disk` und `write`. Was fehlt, behält seine Standardfarbe. |
| `COLORS_IN` | `tile,overview,performance,history` | Wo die Graphen eigene Farben haben. Sonst haben sie die Akzentfarbe, Senden und Schreiben sind orange. `none` für nirgends. |

## Anmeldung

Beim ersten Start schreibt GiggleScope einen Einmalcode in sein Protokoll (`docker logs gigglescope`). Damit legt die Seite den ersten Admin an. Dieser Assistent schließt sich, sobald es ein Konto gibt oder OIDC oder der Weg `proxy` über die Umgebung eingerichtet ist.

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `LOGIN_WAYS` | `local,oidc` | Erlaubte Wege: `local` für Konten in GiggleScope, `oidc` für einen Anmeldedienst, `proxy` für Header eines Reverse Proxys. |
| `ALLOWED_GROUP` | `admins` | Gruppe der Admins, für die Wege `oidc` und `proxy`. |
| `READ_GROUP` | leer | Gruppe, die nur zusehen darf. Solange sie leer ist, kommen Benutzer außerhalb von `ALLOWED_GROUP` nicht hinein. |
| `SESSION_HOURS` | `12` | Stunden, bis eine neue Anmeldung nötig ist. |
| `SECOND_FACTOR` | `admins` | Lokale Konten, die einen zweiten Faktor brauchen: `admins`, `all` oder `optional`. |
| `TRUSTED_SECOND_FACTOR` | `none` | Wege, die selbst nach einem zweiten Faktor fragen: `oidc`, `proxy` oder beide. |

Konten, die nur lesen dürfen, sehen keine Protokolle, Zugriffe, Befehlszeilen oder Einstellungen und kein Terminal. Protokolle, Terminal, Konten und die Einstellungen dieses Abschnitts brauchen eine Anmeldung mit zweitem Faktor. Lokale Konten nutzen eine Authenticator-App. Ein Anmeldedienst meldet ihn über `amr`. Tut er das nicht, oder beim Weg `proxy`, den Weg in `TRUSTED_SECOND_FACTOR` eintragen, sofern er wirklich danach fragt.

Nach fünf Fehlversuchen muss eine Adresse 15 Minuten warten. Damit das nicht alle hinter dem Proxy auf einmal trifft, `PROXY_CONTAINER` setzen. GiggleScope nimmt die Adresse des Besuchers dann aus dem letzten Eintrag von `X-Forwarded-For`.

### OIDC

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `OIDC_ISSUER` | leer | Adresse des Anmeldedienstes, wie er sich selbst nennt, zum Beispiel `https://auth.example.com`. |
| `OIDC_CLIENT_ID` | leer | Name von GiggleScope beim Anmeldedienst. |
| `OIDC_CLIENT_SECRET` | leer | Zugangsdaten. |
| `OIDC_SCOPES` | `openid profile groups` | Worum GiggleScope bittet. Keycloak kennt `groups` erst, wenn du es anlegst, sonst `openid profile` und einen Mapper nutzen. |
| `OIDC_GROUPS_CLAIM` | `groups` | Feld mit den Gruppen, im Token oder in den Angaben zum Benutzer. |

Dort `https://gigglescope.example.com/oidc/callback` als Weiterleitungsadresse eintragen. GiggleScope nutzt den Authorization Code Flow mit PKCE (S256). Die Rolle richtet sich bei jeder Anmeldung nach den Gruppen.

### Reverse Proxy

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `PROXY_CONTAINER` | leer | Name des Proxy-Containers. Header von anderswo zählen nicht. |
| `USER_HEADER` | `Remote-User` | Header mit dem Benutzer, bei authentik `X-authentik-username`. |
| `GROUPS_HEADER` | `Remote-Groups` | Header mit den Gruppen, getrennt durch Kommas oder `\|`, bei authentik `X-authentik-groups`. |
| `NAME_HEADER` | `Remote-Name` | Header mit dem Anzeigenamen, freiwillig, bei authentik `X-authentik-name`. |

`proxy` nur dann in `LOGIN_WAYS` aufnehmen, wenn der Proxy Benutzer anmeldet und alle drei Header von Besuchern überschreibt. Sonst kann sich jeder als Admin ausgeben.

### Ausgesperrt

```bash
docker exec -it gigglescope python3 manage.py
```

nennt die Befehle: neues Passwort für einen Admin, einen zweiten Faktor entfernen, alle Sitzungen beenden und eine gespeicherte Einstellung wie `LOGIN_WAYS` entfernen.

## Teile

GiggleScope sieht beim Start nach, was der Server bietet, und zeigt nur das. Prozesse, Leistung, Verlauf, Container und Systemdienste sind immer an. Ein ausgeschalteter Teil wird nicht abgefragt, hat keinen Menüpunkt, und seine Adressen antworten mit 404. Das Protokoll des Containers führt auf, was an ist, was gefunden wurde, aber aus ist, und was fehlt.

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `MODULES_ON` | leer | Teile und Quellen, die eingeschaltet werden, durch Kommas getrennt, auch wenn sie nicht gefunden werden. |
| `MODULES_OFF` | leer | Teile und Quellen, die ausgeschaltet werden. Mit `all` ist nur an, was in `MODULES_ON` steht. |

Ein Teil ist ein Thema. Manche Teile lesen aus mehreren Quellen, geschrieben mit einem Punkt. `MODULES_OFF=storage.mdraid` lässt eine Quelle weg, `MODULES_OFF=storage` das ganze Thema. Eine Quelle in `MODULES_ON` schaltet auch ihren Teil ein.

| Teil oder Quelle | Von selbst an, wenn | Enthält |
|---|---|---|
| `services` | ein Dienst eine Adresse hat | Wiedergaben, Downloads und die Ansicht der Dienste |
| `gpu` | eine Grafik von Intel oder AMD oder `nvidia-smi` da ist | Auslastung von Grafikkarten und integrierter Grafik, NVIDIA braucht `compose.nvidia.yml` |
| `storage` | eine seiner Quellen da ist | Zustand von redundantem Speicher und Alter der Snapshots |
| `storage.zfs` | `/dev/zfs` und `zpool` da sind | ZFS-Pools, Scrubs und Snapshots, braucht `compose.zfs.yml` |
| `storage.btrfs` | ein Btrfs-Dateisystem eingehängt ist | Geräte, Fehler und Scrubs, Snapshots von snapper |
| `storage.mdraid` | es einen Verbund gibt | Linux-Software-RAID |
| `tasks` | systemd oder eine Crontab da ist | Cronjobs und Timer |
| `backups` | `BACKUP_REPOS` gesetzt ist oder Aufgaben gefunden werden | Alter der Backups, braucht `tasks` für deren Läufe |
| `websites` | `SITES`, oder `SITE_DOMAIN` mit `PROXY_CONTAINER`, gesetzt ist | Erreichbarkeit, Internetverbindung, Zertifikate |
| `protection` | eine seiner Quellen da ist | Sperren und Angriffe |
| `protection.crowdsec` | die Datenbank da ist | CrowdSec, braucht `compose.crowdsec.yml` |
| `protection.fail2ban` | die Datenbank da ist und der Dienst läuft oder aktiviert ist | Fail2ban |
| `updates` | eine seiner Quellen da ist | ausstehende Updates und Neustarts |
| `updates.apt` | Paketlisten eingehängt sind | Debian und Ubuntu, braucht `compose.apt.yml` |
| `updates.report` | der Bericht da ist | Red Hat, Fedora, SUSE und Arch, braucht `scripts/updates-report.sh` |
| `alerts` | immer | Regeln und Meldungen |
| `logs` | nie | letzte Zeilen von Containern und Diensten |
| `visits` | nie | Besucher und Anmeldungen, speichert Adressen |
| `visits.proxy` | `PROXY_CONTAINER` gesetzt ist | Anfragen aus dem Protokoll des Reverse Proxys |
| `visits.login` | `AUTH_CONTAINER` gesetzt ist | Anmeldungen aus dem Protokoll des Anmeldedienstes |
| `visits.ssh` | immer | Anmeldungen über SSH |
| `visits.direct` | immer | Verbindungen am Proxy vorbei |
| `visits.samba` | `smb.conf` da ist | Freigaben, Benutzer und offene Dateien |
| `terminal` | nie | Shell im Browser |

Trage jeden Teil, auf den du dich verlässt, in `MODULES_ON` ein. Fehlt dann beim Start eine Quelle, gibt es eine Warnung oder einen Fehler auf der Seite. Sonst verschwindet der Teil.

Nach dem Ausschalten von `visits` werden gespeicherte Zugriffe weiterhin gelöscht, sobald sie älter als `VISIT_DAYS` sind.

## Speicher

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `SECRET_KEY` | leer | Schlüssel für gespeicherte Zugangsdaten, mindestens 32 zufällige Zeichen, zum Beispiel aus `openssl rand -hex 32`. Solange er leer ist, legt GiggleScope `secret.key` in `DATA_DIR` an. |
| `DATA_DIR` | `/data` | Ordner der Datenbanken. |
| `SERVICES_DIR` | `/services` | Ordner mit Diensten, die in Dateien beschrieben sind, siehe [services.de.md](services.de.md). |
| `HISTORY_DAYS` | `14` | Wie lange Messwerte pro Minute bleiben. |
| `QUIET_REQUESTS` | leer | Texte aus Protokollzeilen, etwa `/api/heartbeat`. Anfragen, die einen davon enthalten und mit 5xx enden, zählen nicht als Fehler. Gedacht für Programme, die ständig etwas abfragen, das es nicht gibt. |
| `VISIT_DAYS` | `7` | Wie lange Zugriffe bleiben. |

`gigglescope.db` in `DATA_DIR` enthält Konten, Einstellungen und verbundene Dienste. Passwörter werden als scrypt-Hash gespeichert, Zugangsdaten von Diensten verschlüsselt mit AES-256-GCM. Die Verschlüsselung schützt eine Kopie der Datenbank, nicht vor jemandem, der auch `secret.key` lesen kann. Um beides zu trennen, `SECRET_KEY` setzen. Ohne den Schlüssel müssen Zugangsdaten neu eingetragen werden.

## Server

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `DOCKER_URL` | `http://127.0.0.1:2375` | API von Docker oder Podman, mehrere durch Kommas getrennt. Einen Socket-Proxy nutzen, der nur Lesen erlaubt. |
| `NICS` | erkannt | Netzwerkanschlüsse, die gemessen werden. Erkannt werden alle mit echter Hardware. |
| `MOUNTS` | erkannt | Dateisysteme, die gezeigt werden, als `name=pfad`. Erkannt wird eines je Laufwerk und ZFS-Pool, ohne Netzlaufwerke und `/boot`. Ein ZFS-Dataset schließt alles darunter ein. |
| `HOST_IPS` | erkannt | IPv4-Adressen des Servers selbst. |
| `DOCKER_NETS` | `172.16.0.0/12,127.0.0.0/8,::1/128` | Netze, die als intern gelten. Netze der Container auf diesem Server kommen von selbst dazu. |
| `DOCKER_NETS_V6` | `fd00::/16` | IPv6-Netze von Docker, die bei Zugriffen als intern gelten. |
| `PORT_NAMES` | `22=SSH` | Namen für Ports des Servers, als `port=name`. |
| `ROUTER_IP` | leer | Router, der die Namen der Geräte kennt. Solange er leer ist, werden Namen nicht nachgeschlagen. |
| `HOME_IP_FILE` | leer | Datei auf dem Server, deren erstes Wort die öffentliche Adresse des eigenen Anschlusses ist. |

## Webseiten

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `SITE_DOMAIN` | leer | Domain, deren Seiten aus der Konfiguration des Proxys gelesen werden: BunkerWeb, nginx, Nginx Proxy Manager, SWAG, Apache, Caddy, oder Traefik über Labels der Container. |
| `SITES` | leer | Weitere Webseiten, die geprüft werden, nur Hostnamen. |
| `SITES_IP` | `127.0.0.1` | Adresse des Reverse Proxys, mit dem sich die Prüfungen verbinden. |
| `SITES_EVERY` | `300` | Sekunden zwischen zwei Prüfungen. |
| `RETIRED_SITES` | leer | Webseiten, die sichtbar bleiben, aber keine Warnung auslösen. |
| `INTERNET_CHECK` | `1.1.1.1,9.9.9.9` | Adressen, die zeigen, ob es eine Internetverbindung gibt. Sie werden bei jeder Prüfung der Webseiten auf Port 443 gefragt. `none` schaltet das ab. |

## Zugriffe

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `AUTH_CONTAINER` | leer | Container des Anmeldedienstes: Authelia, authentik oder Keycloak. |
| `PROXY_LOGS` | leer | Protokolldateien im Proxy-Container, `*` ist erlaubt, für Proxys, die nicht nach Docker protokollieren. |

Das Format wird an den Zeilen selbst erkannt:

| Proxy | Was zu setzen ist |
|---|---|
| BunkerWeb, nginx, Apache | nichts, solange der Container Anfragen protokolliert |
| Nginx Proxy Manager | `PROXY_LOGS=/data/logs/proxy-host-*_access.log` |
| SWAG | `PROXY_LOGS=/config/log/nginx/access.log` |
| Traefik | `accesslog: {}` in Traefik, besser mit `format: json`. Browser und verweisende Seite brauchen `fields.headers.names` mit `User-Agent: keep` und `Referer: keep` |
| Caddy | die Anweisung `log` in jeder Seite |

## Snapshots und Backups

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `SNAPSHOT_NAMES` | `autosnap_,zfs-auto-snap` | Womit die Namen automatischer ZFS-Snapshots beginnen. Die Vorgabe passt zu sanoid und zfs-auto-snapshot. |
| `SNAPSHOT_HOURS` | `3` | Alter in Stunden, ab dem der letzte automatische Snapshot eine Warnung auslöst. |
| `BACKUP_REPOS` | leer | Ordner von Repositories auf diesem Server, als `name=pfad`. |
| `BACKUP_PATHS` | `/backup` | Eine Aufgabe gilt als Backup, wenn ihr Befehl einen dieser Texte enthält. |
| `BACKUP_TASKS` | leer | Genaue Namen weiterer Aufgaben, die als Backup gelten. Solange es leer ist, zählen Aufgaben, die nach einem bekannten Backup-Programm benannt sind. |

GiggleScope erkennt das Programm an den Dateien eines Repositorys: restic, Borg, Kopia, Duplicati und Proxmox Backup Server. In jedem anderen Ordner, etwa von rsnapshot oder rsync, zählt der neueste Eintrag. Es öffnet nichts und braucht kein Passwort.

## Sicherheit

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `CROWDSEC_DB` | `/crowdsec/crowdsec.db` | Datenbank von CrowdSec im Container. |
| `FAIL2BAN_DB` | `/var/lib/fail2ban/fail2ban.sqlite3` | Datenbank von Fail2ban auf dem Server. |
| `UPDATES_REPORT` | `/var/lib/gigglescope/updates.tsv` | Bericht über ausstehende Updates auf dem Server. |
| `CVE_LOOKUP` | `off` | `on` zeigt die CVE-Nummern ausstehender Sicherheitsupdates und markiert die, die ausgenutzt werden. |
| `GEOIP_DIR` | Ordner von `CROWDSEC_DB` | Ordner mit `GeoLite2-City.mmdb` und `GeoLite2-ASN.mmdb`. |

## Warnungen

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `ALERT_LANGUAGE` | `en` | Sprache der Meldungen, `en` oder `de`. Die erste Einrichtung übernimmt die Sprache der Seite. |
| `QUIET_ALERTS` | leer | Warnungen, die gezeigt, aber nicht verschickt werden, nach dem Anfang ihres Schlüssels, zum Beispiel `cert:` oder `task:borgmatic`. |
| `LIMIT_DISK` | `90` | Prozent, ab denen ein Dateisystem als fast voll gilt. |
| `LIMIT_CPU` | `90` | Prozent CPU, im Schnitt über 30 Minuten. |
| `LIMIT_CERT` | `21` | Tage, bevor ein Zertifikat abläuft. |

Ohne Kanal erscheinen Warnungen nur auf der Seite. Jeder Kanal, dessen Variablen vollständig sind, wird genutzt, auch mehrere zugleich. `scripts/configure.py --test` schickt eine Testnachricht über alle.

| Kanal | Variablen |
|---|---|
| Gotify | `GOTIFY_URL`, `GOTIFY_TOKEN` einer App |
| ntfy | `NTFY_URL` mit dem Thema am Ende, `NTFY_TOKEN`, falls das Thema geschützt ist |
| Telegram | `TELEGRAM_TOKEN` eines Bots, `TELEGRAM_CHAT` mit der Nummer des Chats |
| Discord, Slack, Mattermost | `WEBHOOK_URL` |
| jede andere Adresse | `WEBHOOK_URL`, bekommt `title`, `message`, `priority` von 0 bis 10 und `link` als JSON |
| Apprise | `APPRISE_URL` eines Apprise-API-Servers, zum Beispiel `http://192.0.2.10:8000/notify/server`. Er reicht Meldungen an Pushover, Signal, Matrix und mehr als hundert andere weiter |
| E-Mail | `SMTP_SERVER` als `host:port`, `MAIL_FROM`, `MAIL_TO`, dazu bei Bedarf `SMTP_USER` mit `SMTP_PASSWORD` |

E-Mail ist immer verschlüsselt: Port 465 von Anfang an, jeder andere Port über STARTTLS.

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `GOTIFY_URL` | leer | Adresse von Gotify. |
| `NTFY_URL` | leer | Adresse des Themas, zum Beispiel `https://ntfy.example.com/server`. |
| `TELEGRAM_CHAT` | leer | Chat, der die Meldungen bekommt. |
| `APPRISE_URL` | leer | Adresse einer Konfiguration auf einem Apprise-API-Server. |
| `SMTP_SERVER` | leer | Mailserver, ohne Port gilt 587. |
| `MAIL_FROM` | leer | Absender. |
| `MAIL_TO` | leer | Empfänger. |
| `GOTIFY_TOKEN` | leer | Zugangsdaten. |
| `NTFY_TOKEN` | leer | Zugangsdaten. |
| `TELEGRAM_TOKEN` | leer | Zugangsdaten. |
| `WEBHOOK_URL` | leer | Zählt zu den Zugangsdaten, weil solche Adressen welche enthalten. |
| `SMTP_USER` | leer | Zugangsdaten. |
| `SMTP_PASSWORD` | leer | Zugangsdaten. |

## Updates von GiggleScope

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `UPDATE_CHECK` | `on` | `off` fragt GitHub nie nach einer neueren Version. |

Mit `on` fragt GiggleScope nach der neuesten Version, solange ein Admin Einstellungen, Info geöffnet hat, höchstens alle sechs Stunden. Eine Vorabversion, und das ist jede 0.x-Version, erfährt auch von neueren Vorabversionen, eine stabile nur von stabilen. Die Anfrage enthält nichts über den Server. Nichts wird geladen oder installiert.

## Terminal

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `TERMINAL_SOCKET` | `/run/terminal/ttyd.sock` | Socket-Datei des Terminal-Containers. |
| `TERMINAL_IDLE` | `1800` | Sekunden ohne Ein- oder Ausgabe, bis sich das Terminal trennt. |
| `TERMINAL_NET` | leer | Netz des Terminal-Containers, zum Beispiel `172.30.242.0/24`. |

Nur `compose.terminal.yml` liest `TERMINAL_USER` (der Benutzer, der sich anmeldet), `TERMINAL_PORT` (22), `TERMINAL_NAME` und `TERMINAL_HOST` (der Server aus Sicht des Terminal-Containers, sonst die erste Adresse von `TERMINAL_NET`). Dort ist `TERMINAL_NET` mit `172.30.242.0/24` vorbelegt.

## Mehrere Installationen

Ein zweites GiggleScope auf demselben Server braucht einen eigenen Ordner. `setup.sh` bemerkt das erste und wählt andere Namen und Ports. Von Hand braucht seine `.env` andere Werte für `COMPOSE_PROJECT_NAME`, `PORT` und `CONTAINER_NAME`, den Namen des Containers. Die übrigen Container heißen genauso mit `-terminal` und `-docker` am Ende. Das Terminal braucht ein eigenes `TERMINAL_NET`, ein zweiter Docker-Zugang einen anderen `DOCKER_PROXY_PORT` mit passender `DOCKER_URL`. `CONTAINER_NAME` und `DOCKER_PROXY_PORT` liest nur Compose.

## Dienste

Dienste lassen sich auf der Einstellungsseite verbinden, auch mehrere derselben Art. In der Umgebung erscheint ein Dienst, sobald `<NAME>_URL` gesetzt ist. GiggleScope erkennt, wo ein Dienst läuft: Es vergleicht die Adresse mit den Adressen und veröffentlichten Ports der Container und sucht dann nach dem üblichen Namen. Stimmt das nicht, etwa weil ein Reverse Proxy dazwischen liegt, den Ort unter „Läuft auf“ wählen oder `<NAME>_CONTAINER` setzen: auf den Namen des Containers, auf `@other` für ein anderes Gerät oder auf `@server` für diesen Server ohne Container.

| Dienst | Variablen außer `_URL` | Üblicher Container |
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
| Plex | `PLEX_TOKEN`, freiwillig | `plex` |
| Prowlarr | `PROWLARR_API_KEY` | `prowlarr` |
| qBittorrent | `QBITTORRENT_USER`, `QBITTORRENT_PASSWORD` | `qbittorrent` |
| Radarr | `RADARR_API_KEY` | `radarr` |
| SABnzbd | `SABNZBD_API_KEY` | `sabnzbd` |
| Scrutiny | keine | `scrutiny` |
| Seerr, Overseerr, Jellyseerr | `SEERR_API_KEY` | `seerr` |
| Sonarr | `SONARR_API_KEY` | `sonarr` |
| Tautulli | `TAUTULLI_API_KEY` | `tautulli` |
| Tdarr | keine | `tdarr` |
| Tracearr | `TRACEARR_API_KEY` | `tracearr` |
| Transmission | `TRANSMISSION_USER`, `TRANSMISSION_PASSWORD`, freiwillig | `transmission` |

Jedes andere Programm lässt sich allein mit seiner Adresse verbinden oder in einer Datei beschreiben, siehe [services.de.md](services.de.md).

Für alle, die lieber mit der Befehlszeile arbeiten: `scripts/configure.py` fragt auf Englisch nach Adressen und Schlüsseln, prüft sie am Dienst und schreibt sie in `docker/.env`. `scripts/configure.py --check` prüft nur.
