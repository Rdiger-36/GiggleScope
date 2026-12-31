<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.png">
    <img src="docs/images/banner-light.png" alt="GiggleScope" width="800">
  </picture>
</p>

<p align="center">
  Ein Taskmanager für deinen ganzen Heimserver, im Browser.<br/>
  Zeigt, welcher Prozess, Container oder Dienst CPU, Arbeitsspeicher, Netzwerk, Festplatten und GPU nutzt, jetzt und über die letzten Tage.
</p>

<p align="center">
  <a href="https://github.com/Rdiger-36/GiggleScope/releases"><img src="https://img.shields.io/github/v/release/Rdiger-36/GiggleScope?include_prereleases&style=flat-square&label=latest&color=blue" alt="latest release" /></a>
  <img src="https://img.shields.io/badge/Python-3.15-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/Docker-ready-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker" />
  <img src="https://img.shields.io/badge/platforms-amd64%20%C2%B7%20arm64-orange?style=flat-square" alt="platforms" />
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Rdiger-36/GiggleScope?style=flat-square&color=green" alt="license" /></a>
  <img src="https://img.shields.io/badge/maintained-yes-brightgreen?style=flat-square" alt="maintained" />
</p>

<p align="center">
  <a href="https://github.com/Rdiger-36/GiggleScope/stargazers"><img src="https://img.shields.io/github/stars/Rdiger-36/GiggleScope?style=flat-square&color=yellow" alt="stars" /></a>
  <a href="https://github.com/Rdiger-36/GiggleScope/forks"><img src="https://img.shields.io/github/forks/Rdiger-36/GiggleScope?style=flat-square&color=orange" alt="forks" /></a>
  <a href="https://github.com/Rdiger-36/GiggleScope/issues"><img src="https://img.shields.io/github/issues/Rdiger-36/GiggleScope?style=flat-square" alt="open issues" /></a>
  <a href="https://github.com/Rdiger-36/GiggleScope/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/Rdiger-36/GiggleScope/test.yml?branch=main&style=flat-square&label=tests" alt="tests" /></a>
  <a href="https://github.com/Rdiger-36/GiggleScope/commits/main"><img src="https://img.shields.io/github/last-commit/Rdiger-36/GiggleScope?style=flat-square&label=last%20commit" alt="last commit" /></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <b>Deutsch</b>
</p>

---

## Was es macht

Auf einem Heimserver laufen Dutzende Container, und wenn er langsam wird oder ein Lüfter hochdreht, ist die Frage immer dieselbe: Wer ist es? GiggleScope beantwortet das auf einer Seite. Es ordnet jeden Prozess seinem Container oder Systemdienst zu, ergänzt, was verbundene Programme wie Jellyfin oder qBittorrent gerade tun, und merkt sich die Verursacher für später.

Außerdem behält es im Auge, was leicht vergessen wird: Festplatten und Snapshots, Backups, Zertifikate, ausstehende Updates und Anmeldungen. Stimmt etwas nicht, schickt es eine Meldung aufs Handy.

GiggleScope liest nur. Außer den eigenen Einstellungen und Konten ändert es nichts auf dem Server.

![Übersicht mit Beispielwerten](docs/images/overview.de.png)

> [!NOTE]
> Jede 0.x-Version ist eine Vorabversion. Einstellungen und Namen können sich noch ändern, das [Changelog](CHANGELOG.md) sagt auf Englisch, was dann zu tun ist.

## Funktionen

- **Live:** Prozesse nach Container und Dienst gruppiert, Leistung bis zum einzelnen Kern, Festplatten und Container-Netze
- **Dienste:** Wiedergaben und Downloads bekannter Programme, und jedes andere Programm über eine kleine eigene [Beschreibung](docs/services.de.md)
- **Verlauf:** ein Messwert pro Minute mit den wichtigsten Verursachern
- **Speicher:** ZFS, Btrfs und Software-RAID mit Fehlern, Scrubs und dem Alter der Snapshots
- **Backups:** Borg, restic, Kopia, Duplicati, Proxmox Backup oder jeder andere Ordner
- **Wartung:** Container, die stoppen oder abstürzen, Webseiten und Zertifikate, Cronjobs und systemd-Timer, Protokolle
- **Warnungen:** Gotify, ntfy, Telegram, E-Mail, Apprise und Webhooks für Discord, Slack und andere, für eine Weile stumm, wenn du am Server arbeitest
- **Sicherheit:** CrowdSec, Fail2ban, ausstehende Updates und auf Wunsch die Lücken, die sie schließen
- **Zugriffe:** wer welche Seite öffnet, sich anmeldet oder eine Samba-Freigabe nutzt
- **Anmeldung:** lokale Konten mit zweitem Faktor, OIDC oder die Header eines Reverse Proxys
- **Terminal** im Browser, auf Wunsch und in einem eigenen Container
- **Kachel** für Dashboards
- Deutsch und Englisch, auch auf dem Handy nutzbar

![Prozesse mit Beispielwerten](docs/images/processes.de.png)

## Voraussetzungen

- Eine Linux-Distribution mit systemd, etwa Debian, Ubuntu, Fedora, Red Hat und Verwandte, openSUSE oder Arch
- Docker mit Compose oder [Podman](docs/installation.de.md#podman) mit podman-compose, dazu cgroup v2, aktuelle Distributionen haben das
- Für mehr als einen Versuch: eine Domain und ein Reverse Proxy mit HTTPS, zum Beispiel Traefik, Caddy, nginx oder BunkerWeb

GiggleScope sucht alles dort, wo Linux-Distributionen es üblicherweise ablegen, und erkennt Hardware, Netze und Dateisysteme selbst. Nichts hängt von einer bestimmten Prozessormarke, Ordnerstruktur oder Domain ab. Wo eine Distribution abweicht, nennt eine [Einstellung](docs/configuration.de.md) den Ort. Systeme ohne die üblichen Ordner, etwa NixOS, werden nicht unterstützt. Gemessen werden Grafikkarten und integrierte Grafik von NVIDIA, Intel und AMD, die letzten beiden noch nicht auf echter Hardware erprobt.

Alles läuft in Containern, auf dem Server wird nichts installiert. Alle Dateien dafür liegen im Ordner [`docker`](docker).

## Einrichten

```bash
git clone https://github.com/Rdiger-36/GiggleScope.git
cd GiggleScope/docker
./setup.sh
```

Es fragt auf Englisch nach Domain und Reverse Proxy und erkennt den Rest: freien Port, Zeitzone, ZFS, NVIDIA, apt, SELinux und CrowdSec. Bevor etwas startet, zeigt es das Ergebnis und fragt nach. Am Ende nennt es den Einmalcode und das Ziel für den Reverse Proxy. Ohne Domain ist GiggleScope nur auf dem Server selbst erreichbar, gut für einen ersten Blick.

Danach übernimmt die Seite: Sie fragt nach dem Einmalcode, legt den ersten Admin mit zweitem Faktor an und lässt dich die Ansichten wählen. Dienste, Warnungen und weitere Konten folgen in den Einstellungen.

![Einstellungen mit den Ansichten und ihren Quellen](docs/images/settings.de.png)

Protokolle, Zugriffe und das Terminal bleiben aus, bis du sie einschaltest.

Für Portainer, Dockge und ähnliche gibt es eine einzelne Datei, [`docker/stack.yml`](docker/stack.yml).

`./setup.sh update` aktualisiert, `./setup.sh terminal` ergänzt das Terminal und `./setup.sh uninstall` entfernt alles wieder. Das Volume `gigglescope_history` enthält Konten, Einstellungen und Verlauf und gehört ins Backup.

➡️ **[Installation](docs/installation.de.md)**: Stack, Compose von Hand, Reverse Proxy, Terminal, Aktualisieren und Entfernen

## Dokumentation

| Seite | Inhalt |
|---|---|
| [Installation](docs/installation.de.md) | Stack, Compose, Reverse Proxy, Terminal, Aktualisieren, Entfernen |
| [Ansichten](docs/views.de.md) | was sie zeigen und wo ihre Grenzen liegen |
| [Konfiguration](docs/configuration.de.md) | alle Einstellungen, Anmeldung über OIDC oder einen Proxy |
| [Dienste](docs/services.de.md) | eigene Programme, in einer Datei beschrieben |
| [Hilfe](docs/help.de.md) | Seite nicht erreichbar, ausgesperrt, etwas nicht gefunden |
| [Mitmachen](CONTRIBUTING.md) | Tests, Übersetzungen, neue Programme, auf Englisch |

## Was den Server verlässt

GiggleScope sendet keine Nutzungsdaten. Nach außen verbindet es sich nur hierfür:

| Ziel | Wann | Schalter |
|---|---|---|
| GitHub | ein Admin öffnet Einstellungen, Info: fragt nach der neuesten Version | `UPDATE_CHECK=off` |
| Distribution und CISA | schlägt Sicherheitslücken nach, nennt der Distribution die Pakete mit Sicherheitsupdates | aus, `CVE_LOOKUP=on` |
| Kanäle für Meldungen | eine Warnung beginnt oder endet | nur, was du einrichtest |
| Anmeldedienst | Anmeldung über OIDC | nur, wenn du ihn einrichtest |
| Deine Webseiten | prüft, ob sie antworten | Ansicht Webseiten |
| `1.1.1.1` und `9.9.9.9` | bei der Prüfung deiner Webseiten, unterscheidet einen Ausfall der Leitung von einem der Seite | `INTERNET_CHECK=none` |
| DNS-Server des Servers | Namen zu Adressen in den Netzwerkdetails | |

## Sicherheit

> [!IMPORTANT]
> GiggleScope sieht alle Prozesse, Befehlszeilen und Protokolle des Servers. Behandle den Zugang dazu wie den Zugang zum Server selbst und veröffentliche nie den Port. Es gehört hinter einen Reverse Proxy mit HTTPS.

- `compose.docker.yml` lässt jedes Programm auf dem Server über `127.0.0.1:2375` die Liste und die Einstellungen aller Container lesen. Ändern lässt sich darüber nichts.
- `BIND` gehört auf eine Adresse, die nur der Reverse Proxy erreicht.
- Protokolle, das Terminal und alles rund um die Anmeldung brauchen einen zweiten Faktor. Konten, die nur lesen dürfen, sehen weder das noch Befehlszeilen.
- Den Weg `proxy` nur erlauben, wenn der Proxy Benutzer anmeldet und die Header mit Benutzer und Gruppen überschreibt.
- Zugangsdaten von Diensten werden verschlüsselt gespeichert und nie wieder angezeigt. Der Schlüssel liegt neben der Datenbank, außer du setzt `SECRET_KEY`.
- Zugangsdaten in Befehlszeilen und Protokollen werden anhand von Mustern verdeckt. Das fängt nicht jeden Fall ab.
- Das Terminal läuft in einem eigenen Container, ohne Port und ohne Internetzugang, und fragt bei jeder Verbindung nach der Passphrase seines SSH-Schlüssels.

Sicherheitslücken bitte vertraulich melden, siehe [SECURITY.md](SECURITY.md).

## Übersetzungen

Die Seite und ihre Meldungen sprechen Deutsch und Englisch. Skripte, Protokolle und das Terminal bleiben absichtlich Englisch, damit sich Fehlerberichte überall gleich lesen. Eine weitere Sprache ist eine Datei, siehe [Mitmachen](CONTRIBUTING.md#adding-a-language).

## Rückmeldung

Einen Fehler gefunden oder etwas vermisst? [Sag Bescheid](https://github.com/Rdiger-36/GiggleScope/issues). Die [Hilfe](docs/help.de.md) enthält die häufigsten Probleme.

## Lizenz

[GPL-3.0](LICENSE)

## Unterstützen

<a href="https://ko-fi.com/rdiger36"><img src="https://storage.ko-fi.com/cdn/kofi2.png?v=3" alt="Buy Me a Coffee at ko-fi.com" height="36" /></a>

Ein großes Danke an alle meine [Unterstützer](https://github.com/Rdiger-36/Rdiger-36/blob/main/SUPPORTERS.md)!
