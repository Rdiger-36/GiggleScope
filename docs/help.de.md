# Hilfe

[English](help.md) · **Deutsch**

Die Befehle gehen vom Containernamen `gigglescope` aus. Zuerst hilft ein Blick ins Protokoll: `docker logs gigglescope`. Mit Podman wird aus jedem `docker` ein `sudo podman`. Es nennt jede Einstellung, die sich nicht verwenden lässt.

## Die Seite öffnet sich nicht

- **Gar nicht:** Mit `docker ps` prüfen, ob der Container läuft und gesund ist. `BIND` bestimmt, auf welcher Adresse er lauscht. Bei `127.0.0.1` erreicht ihn nur der Server selbst, ein Reverse Proxy in einem Container nicht. [installation.de.md](installation.de.md#als-stack) zeigt, wie man die richtige Adresse findet.
- **502 oder 504 vom Proxy:** Der Proxy erreicht `BIND:PORT` nicht. Oft sperrt eine Firewall auf dem Server den Weg vom Docker-Netz zum Port.
- **„Host nicht erlaubt“:** Der Name in der Adresszeile fehlt in `ALLOWED_HOSTS`.

## Einrichtung und Anmeldung

- **Der Einmalcode ist abgelaufen:** Er gilt 30 Minuten, `docker restart gigglescope` gibt einen neuen aus.
- **Der Code der Authenticator-App wird abgelehnt:** Die Uhren von Server und Telefon müssen übereinstimmen.
- **Zu viele Fehlversuche:** 15 Minuten warten. Trifft es alle gleichzeitig, fehlt `PROXY_CONTAINER`.
- **Ausgesperrt:** `docker exec -it gigglescope python3 manage.py` listet auf, was hilft, etwa ein neues Passwort oder das Entfernen des zweiten Faktors. Siehe [configuration.de.md](configuration.de.md#ausgesperrt).

## Etwas wird nicht gefunden

Einstellungen, Ansichten nennt die Compose-Datei, die eine Quelle braucht, wenn dieser Server etwas zu zeigen hat. Das Skript ergänzt solche Dateien mit `./setup.sh`, in einem Stack kommentiert man die passenden Zeilen ein.

- **Keine Container:** GiggleScope hat keinen Zugang zu Docker oder Podman, `compose.docker.yml` fehlt. Bei Podman muss außerdem `podman.socket` laufen.
- **Keine Updates unter Fedora, Red Hat, SUSE oder Arch:** `sudo scripts/updates-report.sh on` fehlt.
- **Zugriff verweigert unter Fedora oder Red Hat:** `compose.selinux.yml` fehlt.
- **Alle Besucher haben dieselbe Adresse:** `PROXY_CONTAINER` fehlt, oder schon der Proxy sieht nur eine Adresse.
- **Ein Dienst antwortet nicht:** Seine Adresse muss vom Server aus erreichbar sein. „Verbindung prüfen“ unter Einstellungen, Dienste zeigt den Grund.

## Es kommen keine Meldungen an

Einstellungen, Warnungen schickt eine Testmeldung über jeden Kanal. Zustand zeigt, ob Meldungen stummgeschaltet sind.

## Um Hilfe bitten

Einstellungen, Info hat Diagnosedaten zum Kopieren. Sie enthalten keine Adressen oder Schlüssel, sieh sie vor dem Veröffentlichen trotzdem durch. Danach [ein Issue öffnen](https://github.com/Rdiger-36/GiggleScope/issues). Sicherheitslücken stattdessen so melden, wie es in [SECURITY.md](../SECURITY.md) steht.
