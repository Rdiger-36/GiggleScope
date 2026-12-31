# Contributing

Bug reports, translations and support for further programs are welcome. For a new view or a visible change please open an issue first, so that nobody builds something in vain.

The rules for code, texts and design are in [AGENTS.md](AGENTS.md). It is written for people and for coding agents alike.

## Running it from the source

`compose.build.yml` builds the images from the repository. Add it to `COMPOSE_FILE` in `docker/.env`, then run `docker compose up -d --build`. There is no build step for the page: the scripts in `app/static` are served as they are.

## Tests

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt ruff
.venv/bin/python -m unittest discover -s tests -t .
.venv/bin/ruff check .
npx prettier@3 --check "app/static/**/*.js"
```

They run on Linux and macOS, need no server and take a few seconds.

## Adding a program

A program with a JSON interface needs no code, only a file like those in [`app/programs`](app/programs). [docs/services.md](docs/services.md) explains the format, and the editor in Settings, Services tries it out against the real program. Only widely used programs go into the list, everything else fits into a file of your own.

## Adding a language

Copy [`app/lang/de.json`](app/lang/de.json) to a file with the code of the language and translate the values. `tests/test_languages.py` names what is missing. Scripts and logs stay in English.

## Pull requests

- One topic per pull request, with a [conventional](https://www.conventionalcommits.org) title.
- Settings, compose files and documents that belong together are changed together, the tests compare them.
- Documents exist in English and German. If you do not speak one of them, say so and leave it to the review.
- No addresses, names or paths of a real installation, not even in tests. Use `example.com` and `192.0.2.0/24`.

Report security problems privately, see [SECURITY.md](SECURITY.md).
