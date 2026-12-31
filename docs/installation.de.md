# Installation

[English](installation.md) · **Deutsch**

Der kurze Weg mit `setup.sh` steht im [README](../README.de.md#einrichten). Hier stehen die anderen Wege und alles, was danach kommt. Wenn etwas nicht klappt, hilft [help.de.md](help.de.md).

## Als Stack

Für Portainer, Dockge, Komodo und ähnliche: [`docker/stack.yml`](../docker/stack.yml) in einen neuen Stack kopieren, die mit `CHANGE` markierten Zeilen anpassen, einkommentieren, was zum Server passt, und starten. Weitere Dateien braucht es nicht. Der Einmalcode steht im Protokoll des Containers `gigglescope`.

Läuft der Reverse Proxy in einem Container, muss `BIND` eine Adresse des Servers sein, die er erreicht. Dieser Befehl zeigt sie, am Ende steht der Name des Containers:

```bash
docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}} {{end}}' traefik
```

## Von Hand mit Compose

```bash
cd GiggleScope/docker
cp .env.example .env && chmod 600 .env
```

`.env` anpassen, dann `docker compose up -d` ausführen. Der Einmalcode steht in `docker logs gigglescope`. `COMPOSE_FILE` in `.env` fügt die Teile zusammen, zum Beispiel `COMPOSE_FILE=compose.yml:compose.docker.yml:compose.zfs.yml`:

| Datei | Ergänzt |
|---|---|
| `compose.docker.yml` | lesenden Zugang zu Docker, unnötig mit eigenem Socket-Proxy |
| `compose.apt.yml` | ausstehende Updates unter Debian und Ubuntu |
| `compose.crowdsec.yml` | CrowdSec und Standorte von Adressen |
| `compose.selinux.yml` | Zugriff auf Systemen mit SELinux, etwa Fedora und Red Hat |
| `compose.nvidia.yml` | Auslastung einer NVIDIA-Karte, Intel und AMD brauchen keine Datei |
| `compose.zfs.yml` | Zustand von ZFS-Pools |
| `compose.terminal.yml` | Terminal im Browser |
| `compose.build.yml` | baut GiggleScope aus dem Repository, statt das Image zu laden |

Btrfs, Software-RAID und Fail2ban brauchen keine weitere Datei. Für ausstehende Updates unter Red Hat, Fedora, SUSE und Arch `sudo scripts/updates-report.sh on` ausführen, dann schreibt der Server zweimal am Tag einen Bericht.

## Reverse Proxy

Die Domain an `http://BIND:PORT` weiterleiten, mit WebSocket für das Terminal und dem ursprünglichen Hostnamen. Für Caddy reicht das hier, mit der Adresse, die `setup.sh` genannt hat:

```
gigglescope.example.com {
    reverse_proxy 172.18.0.1:8420
}
```

Eine Firewall auf dem Server muss den Proxy an diesen Port lassen.

## Terminal

Auf Wunsch, in einem eigenen Container. Im Ordner `docker`:

```bash
./setup.sh terminal
```

In einem Stack stattdessen den Block `terminal` einkommentieren. Danach das Terminal unter Einstellungen, Ansichten einschalten und öffnen. Der erste Besuch fragt nach einer neuen Passphrase und zeigt einen Befehl, der den Schlüssel auf dem Server erlaubt. Mehr dazu in [docs/views.de.md](views.de.md#terminal).

## Aktualisieren

| Eingerichtet mit | Aktualisieren |
|---|---|
| dem Skript | `./setup.sh update` |
| einem Stack | Images neu laden und neu starten |
| Compose | `git pull`, `docker compose pull`, `docker compose up -d` |

Die Images `ghcr.io/rdiger-36/gigglescope` und `ghcr.io/rdiger-36/gigglescope-terminal` gibt es für amd64 und arm64. Der Tag `dev` ist die neueste Vorabversion, eine Version wie `0.2.0` hält eine fest, in `.env` über `GIGGLESCOPE_VERSION`. Jede 0.x-Version ist eine Vorabversion, `latest` beginnt mit 1.0.0.

Das Volume `gigglescope_history` enthält Konten, Einstellungen und Verlauf. Es gehört ins Backup.

## Entfernen

`./setup.sh uninstall` entfernt die Container und fragt getrennt, ob auch Konten, Einstellungen und Verlauf gelöscht werden. Ohne das bringt `docker compose up -d` alles zurück.

Einen Stack in der Stack-Verwaltung löschen und, falls die Daten weg sollen, die Volumes, deren Namen auf `_history`, `_terminal` und `_terminal-key` enden. Den Schlüssel des Terminals entfernt auf dem Server `sed -i '/ gigglescope-terminal$/d' ~/.ssh/authorized_keys`.
