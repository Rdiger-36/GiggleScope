# GiggleScope

Read-only task manager for a home server. Python with FastAPI in `app/`, vanilla JavaScript in `app/static/`, no build step.

## Layout

| Path | Role |
|---|---|
| `app/config.py` | Every setting. The only module that reads the environment. |
| `app/collector.py` | Samples host, processes, containers and GPU. |
| `app/main.py` | Web server and the addresses for measurements. |
| `app/web.py` | Who is asking, roles, protective headers, checks of every request. |
| `app/api_login.py`, `app/api_settings.py` | Addresses for sign-in, one's own account and the settings page. |
| `app/accounts.py`, `app/oidc.py` | Accounts, second factor and sessions, sign-in through a login service. |
| `app/store.py` | `gigglescope.db` with its migrations and the encryption. |
| `app/manage.py` | Help from the command line when nobody gets in. |
| `app/mounts.py` | File systems: detection, choice and fill levels. |
| `app/networks.py` | Virtual networks and the containers attached to them, on request only. |
| `app/about.py` | Facts about the installation, check for a newer version, diagnostics. |
| `app/history.py` | One row per minute. |
| `app/modules.py` | Which parts and sources are on: detection and wishes. |
| `app/host.py` | Paths on the host. The only module that knows differences between distributions. |
| `app/storage.py`, `app/attacks.py`, `app/updates.py`, `app/backups.py` | Sources of a part, each bringing its programs into one common form. |
| `app/cves.py` | Vulnerabilities behind pending security updates. |
| `app/health.py`, `app/security.py` | Collect what the views Health and Security show. |
| `app/tasks.py`, `app/logs.py`, `app/visits.py` | Cron jobs and timers, logs, visitors. |
| `app/alerts.py` | Rules, state of alerts and what was seen before. |
| `app/texts.py`, `app/lang/` | Texts that know their translation, one file per language. |
| `app/access.py` | Log formats of proxies and login services. |
| `app/notify.py` | Channels for alerts. |
| `app/services.py` | One adapter per service, listed in `KNOWN`. Programs with a plain JSON interface belong into a file in `app/programs` instead. |
| `app/definitions.py` | Reads programs described in YAML: `app/programs`, the settings page, the folder of the user. `app/examples` holds the templates of the editor. |
| `app/static/` | The page, the sign-in and the tile. `base.js` has what all views share, `views/` one file per view, `settings/` the settings, `app.js` starts everything and comes last. `form.js` is shared by sign-in and settings. |
| `docker/` | Everything to install it: images, Compose files, `stack.yml` as one file for stack managers, `setup.sh`, `.env.example`, `services/`. |
| `docker/terminal/` | Separate container for the terminal. |
| `scripts/` | Runs on the host: `configure.py` as a menu for addresses and keys, reports about updates, helpers for Samba and releases. |
| `docs/` | One page per topic, in English and German. `docs/images` shows invented values only. |
| `tests/` | `unittest`, needs `requirements.txt`. `tests/server.py` starts one real server for all. |

## Rules

- **No infrastructure of any real installation** in code, examples, documentation or setup: no domains, addresses, paths, host or user names. Use `example.com` and `192.0.2.0/24`. `tests/test_repository.py` checks for private addresses.
- **Never commit `docker/.env`.**
- A new setting goes into `SETTINGS` in `app/config.py` and into `docs/configuration.md`. A test compares the two.
- A new part goes into `MODULES` in `app/config.py`, `FIND` in `app/modules.py` and the table in `docs/configuration.md`. Its loops, addresses, menu entry (`data-needs`) and alerts (`PART`) depend on it.
- A change to `docker/compose*.yml` goes into `docker/stack.yml` as well. A test compares the two.
- A part is a topic, a product is a source below it (`storage.zfs`). A new product goes into `SOURCES` and returns the form of its siblings, the page stays unchanged.
- Nothing may be taken from the server it was built on: detect sensors, disks, networks and folders, or make them a setting. `tests/test_hosts.py` covers other kinds of servers.
- No path or package manager of a single distribution outside `app/host.py` and `app/updates.py`.
- A setting that must not be changed from the page goes into `ENV_ONLY`. One that decides who gets in goes into `SIGN_IN` in `app/api_settings.py` and needs a second factor.
- Every new address has `signed_in`, `admin` or `factor` as a dependency. `tests/test_access.py` lists them.
- Credentials never leave the server again and stay tied to their address (`BOUND`).
- A released entry of `MIGRATIONS` in `app/store.py` is never changed, append a new one.
- New packages only for what should not be written by hand, such as cryptography and protocols.
- GiggleScope reads only. Whatever would change the server does not belong into `app/`.
- Child processes get `config.child_env()`, which carries no credentials.
- Error texts shown on the page must not contain addresses or keys.
- The version is in `app/config.py` and in `CHANGELOG.md`, change both together.

## Design

- New screens follow the existing look in `app/static/style.css`: its colors, 4 to 8 px corners, plain lines and tables.
- No stock look: no rounded chips or badges as decoration, no gradients, no glow, no emoji as icons, no icon library. Icons are drawn as simple lines in the style of the navigation.
- Discuss new screens and visible changes before building them.

## Language

- Identifiers, comments, doc comments, commit messages and pull requests are in English. So is everything a terminal or a log shows: scripts, `configure.py`, `manage.py`, the terminal container, log lines.
- Texts of the page and of messages are written in English where they are used, and translated through `app/lang/<code>.json`. In Python `Text("{0} of {1}", a, b)`, in scripts of the page `say("{0} of {1}", a, b)`, in HTML files `[[Text]]`. Use whole sentences with places for values, never glue translated pieces together. Join lists with `texts.join`. Numbers and dates go through `Number` and `Day`.
- If one English word needs two translations, add a hint after a bar: `Text("Memory|short")`. The hint is never shown.
- Pass on the reason of an error with `texts.reason(e)`, `str(e)` loses the translation. Texts that go into the database are packed with `texts.remember` and read with `texts.recall`.
- A new text needs an entry in every file in `app/lang`, `tests/test_languages.py` names missing and unused ones. A new language is one more file there, copied from `de.json`.
- README and the files in `docs` exist in English and as `*.de.md` in German. Change both together.
- Every function has a doc comment that says what it does. One line is enough for simple ones, go into depth where behavior is not obvious.
- Inline comments only explain why: a hidden constraint, a workaround, a bug the line prevents. Preserve them when editing nearby.
- The scripts are plain ones that share their names. A new file goes into `index.html`, before `app.js`. Prettier formats them: `npx prettier@3 --write "app/static/**/*.js"`. A line break after `${` lets it break long templates.

## Punctuation

Never use a dash as punctuation, neither an em dash, an en dash nor a standalone hyphen. This covers interface texts, comments, log messages, commits and pull requests. Rephrase, or use a comma, colon or full stop. Write ranges with "to". Hyphens inside compound words, bullet lists and a dash as a visible "no value" are fine.

## Scope

- Changes to the interface or its design, and larger changes that touch many places, are discussed and approved before they are made.
- Nothing is tied to one product or distribution. Plan for alternatives from the start.

## Git

- Conventional Commits.
- Never work on `main` directly, create a branch first. Name it after everything it ends up holding and rename it when the scope grows.
- Commits and pull requests carry only the name of the maintainer: no `Co-Authored-By` line and no note about the tool that wrote them.
- Never open a pull request on your own. Commit, push, report the branch and wait for an explicit go-ahead for that specific pull request. It does not count for the next one.
- Every pull request carries a label before it is merged, because `.github/release.yml` groups the release notes by it: `enhancement`, `bug`, `deprecation`, `documentation` or `maintenance` (refactor, build, CI, dependencies, version). One that does two things takes both. `ignore-for-release` leaves it out.
- `breaking` goes on top whenever an existing installation can stop working the way it did, for example through a renamed setting or a new requirement to sign in. `CHANGELOG.md` then says the same under a `Breaking:` heading.
- `OPEN.md` lists known gaps and unverified paths. Read it before assuming something is finished, and keep it current.

## Release

A tag `vX.Y.Z` publishes both images and the GitHub release (`.github/workflows/publish.yml`). It has to match `app/config.py` and a section in `CHANGELOG.md`. Every 0.x version and every suffix is a pre-release and never moves `latest`, 0.x and `-dev` move `dev`. With 1.0.0 the Compose files switch from `dev` to `latest`. Never create a tag on your own.

## Tests

`pip install -r requirements.txt`, then `python3 -m unittest discover -s tests -t .` and `ruff check .`
