# Ansichten und ihre Grenzen

[English](views.md) · **Deutsch**

## Prozesse und Leistung

- CPU-Prozente beziehen sich auf den ganzen Server, ein voll ausgelasteter Kern von acht erscheint also als 12,5 %.
- Unter Leistung, Netzwerk gibt es einen Schalter für die virtuellen Netze von Docker. Er zeigt jedes Netz mit seinen Containern, deren Adressen und dem Port der Bridge, dazu Container mit eigener Adresse (macvlan, ipvlan). Die Zahlen sind die der Container, Verkehr zwischen zweien zählt also auf beiden Seiten. Der Port erscheint, sobald ein Container Verkehr hatte. Solange die Ansicht geschlossen ist, wird nichts gelesen, und am Socket-Proxy braucht es kein weiteres Recht.
- Netzwerkverkehr ist je Container bekannt. Je Prozess ist er nur für Systemdienste und Container im Host-Netz bekannt, und nur für TCP. Der Rest erscheint als nicht zugeordneter Verkehr.
- Werte von Containern enthalten den Verkehr innerhalb des Servers.

## Grafikkarten

Mehrere Karten haben unter Leistung je einen eigenen Eintrag. Übersicht, Kachel und Verlauf zeigen die, die am meisten zu tun hat.

- **NVIDIA** wird mit `nvidia-smi` gelesen und braucht `compose.nvidia.yml`.
- **Intel** (integrierte Grafik und Arc) und **AMD** (Radeon-Karten und Prozessoren mit Grafik) brauchen nichts. Der Kernel zählt, was jeder Prozess tut, seit Linux 5.19, beim Treiber `xe` seit 6.11. Sehr alte Radeon-Karten mit dem Treiber `radeon` werden nicht unterstützt.
- Intel und Radeon-Karten ab der RX 7000 unterscheiden nicht zwischen Kodieren und Dekodieren, deshalb gibt es dort einen Wert für Video.
- Was ein Treiber nicht verrät, fehlt in der Anzeige. Integrierte Grafik hat keinen eigenen Speicher, gezeigt wird, was die Programme vom Arbeitsspeicher nutzen. Bei Karten von Intel fehlt die Größe des Speichers.
- Bei Intel ist die Auslastung der Karte die Summe ihrer Prozesse. Ein Prozess, der die Karte erst später nutzt, erscheint nach bis zu zehn Sekunden.
- Bei Prozessoren von AMD enthält der Stromverbrauch den Prozessor selbst.

## Dateisysteme

Die Übersicht zeigt einen Eintrag je Laufwerk und ZFS-Pool, oder was unter Einstellungen, Allgemein gewählt wurde. Unter Leistung, Festplatten gibt es einen Schalter für alle Dateisysteme. Mit `compose.zfs.yml` stammen die Zahlen von ZFS aus `zfs list` und enthalten Snapshots, ohne die Datei aus den eingehängten Datasets. Netzlaufwerke werden aufgelistet, aber erst gelesen, wenn sie gewählt sind, denn ein verschwundener Server würde GiggleScope blockieren.

## Aufgaben

Crontabs, Cron-Einträge im Journal und systemd-Timer. Eine Kommentarzeile `# Command: ...` über einem Eintrag in einer Crontab wird zu seiner Beschreibung.

## Zustand und Warnungen

ZFS wird mit den Programmen des Servers gelesen, Btrfs und Linux-Software-RAID direkt aus dem Kernel. Bei Btrfs erscheinen Snapshots nur, wenn snapper sie anlegt. Webseiten werden direkt an `SITES_IP` geprüft, unabhängig vom DNS. Jede Warnung wird einmal verschickt, danach folgt eine Entwarnung. Unter Zustand lassen sich die Meldungen für 1 Stunde, 4 Stunden oder einen Tag stummschalten, etwa bei Wartung. Warnungen erscheinen weiter auf der Seite, und was danach noch besteht, wird dann verschickt. Webseiten und Container, die noch nie liefen, seit GiggleScope zusieht, lösen keine Warnung aus. Ein Ausfall des ganzen Servers bleibt unbemerkt, dafür braucht es eine Prüfung von außen.

## Sicherheit

CrowdSec und Fail2ban werden jede Minute aus ihren SQLite-Datenbanken gelesen. Fail2ban vergisst Sperren nach `dbpurgeage`, normalerweise nach einem Tag. Für eine volle Woche auf `7d` stellen.

Unter Debian und Ubuntu stammen Updates aus `apt-get -s dist-upgrade` mit den Paketlisten des Servers. Anderswo schreibt ein Timer auf dem Server einen Bericht. zypper und pacman sagen nicht, welche Updates die Sicherheit betreffen. Nichts wird gesperrt, entsperrt oder installiert.

`CVE_LOOKUP`, unter Einstellungen, Ansichten, Updates, ergänzt die CVE-Nummern ausstehender Sicherheitsupdates. Unter Debian und Ubuntu stammen sie aus den Änderungsprotokollen dieser Pakete auf dem Server der Distribution, bei dnf aus dem Bericht. Eine Liste der CISA sagt, welche davon ausgenutzt werden, diese lösen eine Warnung aus. Das ist kein Scan: Lücken ohne Update erscheinen nicht, Container werden nicht untersucht, und nicht jedes Änderungsprotokoll nennt seine Nummern. Bei zypper und pacman gibt es keine.

## Zugriffe

Eine Zeile je Stunde, Adresse und Webseite. Aufgerufene Unterseiten und Dateinamen werden nicht gespeichert.

- Anfragen stammen aus dem Protokoll des Reverse Proxys. Das übliche Protokoll von BunkerWeb und nginx nennt die aufgerufene Seite nicht, GiggleScope schließt dann aus der verweisenden Seite und den Prüfungen von Authelia darauf. ` site=$server_name` am Ende von `LOG_FORMAT` macht es genau. Es muss am Ende stehen: Am Anfang würde CrowdSec es mitlesen und Angriffe je Seite zählen.
- Anmeldungen stammen vom Anmeldedienst und von SSH, dort aus `auth.log` oder dem Journal von systemd.
- Direkte Verbindungen werden alle 30 Sekunden erfasst, kürzere und UDP fehlen.
- Für Samba-Freigaben mit `force user` lässt `sudo scripts/samba-login-names.sh on` Samba den Namen der Anmeldung protokollieren. `off` nimmt das zurück.

## Terminal

Das Terminal ist ein eigener Container, der sich über SSH am Server anmeldet. Hinzufügen mit `./setup.sh terminal` im Ordner `docker`, oder in `stack.yml` den Block `terminal` einkommentieren. Danach unter Einstellungen, Ansichten einschalten.

Der erste Besuch erzeugt einen SSH-Schlüssel, fragt nach der Passphrase dafür und zeigt einen Befehl. Führe ihn auf dem Server als der Benutzer aus, der sich anmelden soll: Er trägt den Schlüssel in `~/.ssh/authorized_keys` ein, gültig nur aus dem Netz des Terminals und ohne Weiterleitungen. Bis dahin öffnet der Schlüssel nichts.

- Zugang schließen: `sed -i '/ gigglescope-terminal$/d' ~/.ssh/authorized_keys`
- Passphrase vergessen: Zugang schließen, dann `docker exec gigglescope-terminal rm /key/id_ed25519`. Der nächste Besuch beginnt von vorn.
- Keine Verbindung: Die Firewall des Servers muss SSH aus `TERMINAL_NET` zulassen.

Mit einem anderen `CONTAINER_NAME` ändern sich die Namen in diesen Befehlen entsprechend.

## Kachel

`/tile` ist eine kleine Ansicht für ein Dashboard. Unter Einstellungen, Kachel steht, wie man sie einbettet, dort lassen sich auch Inhalt, Überschrift, Adresse, Farben, auch die der einzelnen Graphen, und das Ziel eines Klicks einstellen. Die Farben der Graphen gelten auch für die Übersicht. `?only=disks` am Ende der Adresse beschränkt sie auf die Füllstände, für eine zweite Kachel. Einbetten darf sie nur die Webseite in `EMBED_IN`, und sie verlangt dieselbe Anmeldung wie die Seite oder einen Schlüssel.

### Zugriff mit Schlüssel

Einstellungen, Kachel erzeugt einen Schlüssel für Dashboards ohne Anmeldung bei GiggleScope. Das braucht einen zweiten Faktor. Der Schlüssel wird einmal angezeigt, gespeichert ist nur sein Hash. Er öffnet die Werte der Kachel und sonst nichts: Auslastung, Netzwerk, Temperatur, Dateisysteme, Anzahl der Warnungen, Name und Ziel der Kachel. Ein neuer Schlüssel ersetzt den alten sofort.

- **Als eingebettete Seite:** `https://gigglescope.example.com/tile#key=KEY`. Das geht auch, wenn Dashboard und GiggleScope verschiedene Domains haben. `EMBED_IN` bleibt nötig. Der Teil nach `#` erreicht nie einen Server oder dessen Log, aber wer das Dashboard öffnen kann, kann ihn auslesen. Mit `?only=disks` steht der Schlüssel am Ende: `/tile?only=disks#key=KEY`.
- **Als Schnittstelle:** `/api/tile` antwortet mit JSON. Das Dashboard schickt den Schlüssel als Header. Er bleibt also auf dem Server, wenn das Dashboard von dort aus abfragt:

```bash
curl -H "Authorization: Bearer KEY" https://gigglescope.example.com/api/tile
```

`cpu`, `mem` und `gpu` sind Prozentwerte, `rx` und `tx` Bytes pro Sekunde, `temp` ist in °C. `fs` listet die Dateisysteme mit `name`, `pct`, `free` und `total`, `alerts` ist die Anzahl der Warnungen und `points` der Verlauf der letzten fünf Minuten. Ein Beispiel für Homepage:

```yaml
- GiggleScope:
    widget:
      type: customapi
      url: https://gigglescope.example.com/api/tile
      headers:
        Authorization: Bearer KEY
      mappings:
        - {field: cpu, label: CPU, format: percent}
        - {field: mem, label: RAM, format: percent}
        - {field: alerts, label: Alerts, format: number}
```

Verlangt der Reverse Proxy selbst eine Anmeldung, etwa mit Authelia, lehnt er die Anfrage ab, bevor GiggleScope den Schlüssel sieht. Dann brauchen diese Adressen eine Ausnahme. In Authelia muss sie über der Regel für den Rest der Domain stehen:

```yaml
access_control:
  rules:
    - domain: gigglescope.example.com
      policy: bypass
      resources:
        - '^/api/tile$'
        # Only for the embedded page
        - '^/(tile|tile\.css|tile\.js|lang\.js)([?].*)?$'
```

GiggleScope prüft an diesen Adressen weiterhin Schlüssel oder Anmeldung. Bei einem anderen `TILE_PATH` gehört auch dessen Name in die Liste. Wer sich über die Header des Proxys anmeldet: An diesen Adressen bekommt die Kachel sie nicht mehr und braucht dann immer den Schlüssel. Ein Dashboard auf demselben Server kann GiggleScope auch direkt fragen, ohne den Proxy. Der Name oder die Adresse dafür muss in `ALLOWED_HOSTS` stehen.

Eine Anmeldeseite lässt sich meist nicht einbetten. [examples/bunkerweb-tile-login.conf](examples/bunkerweb-tile-login.conf) zeigt, wie BunkerWeb stattdessen mit einem Anmeldeknopf antworten kann.
