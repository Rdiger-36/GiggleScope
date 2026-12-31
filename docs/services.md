# Services of your own

**English** · [Deutsch](services.de.md)

GiggleScope knows some programs. For everything else there are two ways:

- **Any service:** choose "Other service" in Settings, Services and enter name and address. GiggleScope shows whether it answers, how fast, and the load of its container if it runs on this server.
- **A description of your own:** says in YAML which values of a program with a JSON interface to show. The program then appears in the list like the built-in ones.

## On the settings page

Choose "Describe your own program …" in the list of programs, or "Add your own program" below. The editor starts with a template, checks the text while you type and has a short guide. "Try it" asks the program once and shows the finished card and every field of the answer with its path, so nothing has to be looked up. Nothing is stored before "Save".

Many programs in the list are such descriptions themselves. They can be adapted there as well, and used as a template. All of this needs a sign-in with a second factor.

## As a file

Instead, a description can lie in the folder `docker/services`, one per program, for example `services/lidarr.yml`. The file name is the id: lowercase letters, digits and underscores. A file wins over a description from the settings page with the same id and can only be changed on the server. New and changed files appear when the settings page is opened again. A service that is already connected uses a changed file after a restart, see Settings, Info.

## Example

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

`app/programs` contains more.

## The description

| Name | Meaning |
|---|---|
| `name` | Name shown on the page, required. A description with nothing but a name checks only whether the service answers. |
| `container` | Usual container name, by default the id. |
| `every` | Seconds between two queries, by default 30. |
| `secrets` | Names of up to five credentials and what the page calls them. |
| `headers` | Headers of every request. `{api_key}` stands for the credential of that name. |
| `login` | Two names from `secrets`, user and password, for basic or digest authentication. |
| `requests` | Up to eight paths below the address, each with a name. Credentials can be used as in `headers`. |
| `texts` | Translations for the format `text`. |
| `values` | Key figures, see below. |
| `lists` | Lists of entries, see below. |

A key figure has a `name` and one of these: `value` with a text, `count` with a path to a list, optionally limited by `where` and followed by the total with `of`, or `marked` with `bad`, `warn` or `all` for the number of marked entries in the lists.

| Name in `lists` | Meaning |
|---|---|
| `from` | Path to a list or an object, required. |
| `title`, `text`, `right` | Texts of an entry, `title` is required. |
| `where` | Only entries this applies to. |
| `bad`, `warn` | When an entry is marked red or yellow. |
| `bad_text` | Replaces `text` for entries marked red. |
| `percent` | Progress: a value from 0 to 100, or `total` with `done` or `left`. |
| `sort` | Value to sort by. |
| `key` | Text that identifies an entry for `rate`, by default its title. |
| `limit` | Number of entries, at most 50. |
| `overview` | `downloads` shows the entries on the overview as well. `live` names the channel (`title`), the viewer (`host`) and the data rate of live TV, which completes the entry of Plex. |
| `speed`, `host` | Values for `overview`, `speed` in bytes per second. |

## Values

A path leads through the answer with dots: `queue.records.0.title`. A star stands for every entry: `status.accounts.*.in_use`. In `values` and `from` a path begins with the name of a request, inside of a list with a field of the entry. There, `_` is the entry itself and `_key` its name in an object. `{first or second}` takes the first one that is not empty.

In texts, paths stand in braces. Parts of a text that are separated by ` · ` disappear if all their values are missing.

Formats follow after a `|` and are applied in order:

| Format | Result |
|---|---|
| `0` to `9` | number with that many decimals |
| `*8`, `/1000`, `+1`, `-1` | calculation |
| `sum`, `count`, `min`, `max`, `first` | one value from a list |
| `bytes` | size in words |
| `bits` | bytes per second as Mbit/s |
| `rate` | growth per second of a counter |
| `date` | date from seconds, milliseconds or an ISO date |
| `days` | days from now until then, negative in the past |
| `text` | translation from `texts` |
| `raw` | `true` and `false` instead of `yes` and `no`, for a translation |
| `else …` | this text if there is no value |

Conditions compare a path with a value: `status != Active`, `speed|/1000 > 5`, `entity_id starts update.` Without a comparison the path has to have a value. `and` joins conditions, of a list one has to apply. A comparison with a missing value never applies.

## Credentials

The description contains only names, the values are entered in the settings and stored encrypted, or come from the environment: A program with the id `lidarr` and the credential `api_key` reads `LIDARR_URL`, `LIDARR_CONTAINER` and `LIDARR_API_KEY`.

## Language

Common words such as `Queue` or `reachable` follow the language of the page if they are written in English, because GiggleScope knows them. All other texts appear as they are written in the description.

## Limits

- Only GET requests that return JSON, only below the entered address. Redirects to other hosts are refused.
- Programs that need a sign-in request first, cannot be described.
- Playbacks on the overview come from the built-in programs only.
- References with `&` and `*` are not possible in the YAML.
- If a description has a mistake, the settings page names it. The other services keep working.

## When a service does not answer

GiggleScope tries five more times, after 10 seconds, 30 seconds, 1, 2 and 5 minutes. Then an alert follows and the service is asked every 10 minutes, so it comes back by itself. If the container is stopped, the alert for containers applies instead.

Refused credentials are tried again after 1, 5, 15, 30 and 60 minutes and then no more, because many programs lock out an address after a few wrong passwords. New credentials or "Try now" under Services start again.
