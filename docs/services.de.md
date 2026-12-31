# Eigene Dienste

[English](services.md) · **Deutsch**

Einige Programme kennt GiggleScope. Für alles andere gibt es zwei Wege:

- **Jeder Dienst:** unter Einstellungen, Dienste „Anderer Dienst“ wählen und Name und Adresse eintragen. GiggleScope zeigt, ob er antwortet, wie schnell, und die Last seines Containers, falls er auf diesem Server läuft.
- **Eine eigene Beschreibung:** Sie legt in YAML fest, welche Werte eines Programms mit JSON-Schnittstelle gezeigt werden. Das Programm steht danach in der Liste wie die eingebauten.

## Auf der Einstellungsseite

In der Liste der Programme „Eigenes Programm beschreiben …“ wählen, oder darunter „Eigenes Programm hinzufügen“. Der Editor beginnt mit einer Vorlage, prüft den Text beim Tippen und hat eine kurze Anleitung. „Ausprobieren“ fragt das Programm einmal ab und zeigt die fertige Karte und jedes Feld der Antwort mit seinem Pfad, nachschlagen muss man also nichts. Vor „Speichern“ wird nichts gespeichert.

Viele Programme in der Liste sind selbst solche Beschreibungen. Auch sie lassen sich dort anpassen und als Vorlage nutzen. All das braucht eine Anmeldung mit zweitem Faktor.

## Als Datei

Stattdessen kann eine Beschreibung im Ordner `docker/services` liegen, eine je Programm, zum Beispiel `services/lidarr.yml`. Der Dateiname ist die Kennung: kleine Buchstaben, Ziffern und Unterstriche. Eine Datei geht einer Beschreibung von der Einstellungsseite mit derselben Kennung vor und lässt sich nur auf dem Server ändern. Neue und geänderte Dateien erscheinen beim nächsten Öffnen der Einstellungen. Ein schon verbundener Dienst nutzt eine geänderte Datei nach einem Neustart, siehe Einstellungen, Info.

## Beispiel

```yaml
name: Lidarr
every: 15
secrets:
  api_key: API key
headers:
  X-Api-Key: "{api_key}"
requests:
  queue: /api/v1/queue?pageSize=30
  health: /api/v1/health
texts:
  downloading: being downloaded
  completed: finished
values:
  - {name: Queue, value: "{queue.totalRecords}"}
  - {name: Messages, count: health}
lists:
  - from: health
    title: "{message}"
    text: System message
    bad: type == error
    warn: type != error
  - from: queue.records
    title: "{title}"
    text: "{status|text}"
    right: "{timeleft}"
    percent: {left: sizeleft, total: size}
```

Weitere stehen in `app/programs`.

## Die Beschreibung

| Name | Bedeutung |
|---|---|
| `name` | Name auf der Seite, nötig. Eine Beschreibung nur mit Namen prüft allein, ob der Dienst antwortet. |
| `container` | Üblicher Name des Containers, sonst gilt die Kennung. |
| `every` | Sekunden zwischen zwei Abfragen, sonst 30. |
| `secrets` | Namen von bis zu fünf Zugangsdaten und wie die Seite sie nennt. |
| `headers` | Header jeder Anfrage. `{api_key}` steht für die Zugangsdaten dieses Namens. |
| `login` | Zwei Namen aus `secrets`, Benutzer und Passwort, für Basic- oder Digest-Anmeldung. |
| `requests` | Bis zu acht Pfade unterhalb der Adresse, jeder mit einem Namen. Zugangsdaten gehen wie in `headers`. |
| `texts` | Übersetzungen für das Format `text`. |
| `values` | Kennzahlen, siehe unten. |
| `lists` | Listen von Einträgen, siehe unten. |

Eine Kennzahl hat einen `name` und eines davon: `value` mit einem Text, `count` mit dem Pfad zu einer Liste, auf Wunsch eingeschränkt durch `where` und mit `of` gefolgt von der Gesamtzahl, oder `marked` mit `bad`, `warn` oder `all` für die Zahl der markierten Einträge in den Listen.

| Name in `lists` | Bedeutung |
|---|---|
| `from` | Pfad zu einer Liste oder einem Objekt, nötig. |
| `title`, `text`, `right` | Texte eines Eintrags, `title` ist nötig. |
| `where` | Nur Einträge, auf die das zutrifft. |
| `bad`, `warn` | Wann ein Eintrag rot oder gelb markiert ist. |
| `bad_text` | Ersetzt `text` bei rot markierten Einträgen. |
| `percent` | Fortschritt: ein Wert von 0 bis 100, oder `total` mit `done` oder `left`. |
| `sort` | Wert, nach dem sortiert wird. |
| `key` | Text, der einen Eintrag für `rate` erkennbar macht, sonst sein Titel. |
| `limit` | Zahl der Einträge, höchstens 50. |
| `overview` | `downloads` zeigt die Einträge auch auf der Übersicht. `live` nennt Sender (`title`), Zuschauer (`host`) und Datenrate von Live-TV und ergänzt damit den Eintrag von Plex. |
| `speed`, `host` | Werte für `overview`, `speed` in Bytes pro Sekunde. |

## Werte

Ein Pfad führt mit Punkten durch die Antwort: `queue.records.0.title`. Ein Stern steht für jeden Eintrag: `status.accounts.*.in_use`. In `values` und `from` beginnt ein Pfad mit dem Namen einer Anfrage, innerhalb einer Liste mit einem Feld des Eintrags. Dort ist `_` der Eintrag selbst und `_key` sein Name in einem Objekt. `{first or second}` nimmt den ersten, der nicht leer ist.

In Texten stehen Pfade in geschweiften Klammern. Teile eines Textes, die durch ` · ` getrennt sind, verschwinden, wenn alle ihre Werte fehlen.

Formate folgen nach einem `|` und werden der Reihe nach angewendet:

| Format | Ergebnis |
|---|---|
| `0` bis `9` | Zahl mit so vielen Nachkommastellen |
| `*8`, `/1000`, `+1`, `-1` | Rechnung |
| `sum`, `count`, `min`, `max`, `first` | ein Wert aus einer Liste |
| `bytes` | Größe in Worten |
| `bits` | Bytes pro Sekunde als Mbit/s |
| `rate` | Zuwachs eines Zählers pro Sekunde |
| `date` | Datum aus Sekunden, Millisekunden oder einem ISO-Datum |
| `days` | Tage von jetzt bis dahin, negativ in der Vergangenheit |
| `text` | Übersetzung aus `texts` |
| `raw` | `true` und `false` statt `ja` und `nein`, für eine Übersetzung |
| `else …` | dieser Text, wenn es keinen Wert gibt |

Bedingungen vergleichen einen Pfad mit einem Wert: `status != Active`, `speed|/1000 > 5`, `entity_id starts update.` Ohne Vergleich muss der Pfad einen Wert haben. `and` verbindet Bedingungen, von einer Liste muss eine zutreffen. Ein Vergleich mit einem fehlenden Wert trifft nie zu.

## Zugangsdaten

Die Beschreibung enthält nur Namen, die Werte werden in den Einstellungen eingetragen und verschlüsselt gespeichert, oder sie kommen aus der Umgebung: Ein Programm mit der Kennung `lidarr` und den Zugangsdaten `api_key` liest `LIDARR_URL`, `LIDARR_CONTAINER` und `LIDARR_API_KEY`.

## Sprache

Geläufige Wörter wie `Queue` oder `reachable` folgen der Sprache der Seite, weil GiggleScope sie kennt. Dafür müssen sie auf Englisch in der Beschreibung stehen. Alle anderen Texte erscheinen so, wie sie dort stehen.

## Grenzen

- Nur GET-Anfragen, die JSON liefern, nur unterhalb der eingetragenen Adresse. Weiterleitungen zu anderen Hosts werden abgelehnt.
- Programme, die zuerst eine Anmeldeanfrage brauchen, lassen sich nicht beschreiben.
- Wiedergaben auf der Übersicht kommen nur von den eingebauten Programmen.
- Verweise mit `&` und `*` sind im YAML nicht möglich.
- Hat eine Beschreibung einen Fehler, nennt ihn die Einstellungsseite. Die übrigen Dienste laufen weiter.

## Wenn ein Dienst nicht antwortet

GiggleScope versucht es noch fünfmal, nach 10 Sekunden, 30 Sekunden, 1, 2 und 5 Minuten. Dann folgt eine Warnung, und der Dienst wird alle 10 Minuten gefragt, kommt also von selbst zurück. Ist der Container gestoppt, gilt stattdessen die Warnung für Container.

Abgelehnte Zugangsdaten werden nach 1, 5, 15, 30 und 60 Minuten noch einmal versucht und dann nicht mehr, weil viele Programme eine Adresse nach einigen falschen Passwörtern sperren. Neue Zugangsdaten oder „Jetzt versuchen“ unter Dienste beginnen von vorn.
