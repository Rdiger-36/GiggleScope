<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.png">
    <img src="docs/images/banner-light.png" alt="GiggleScope" width="800">
  </picture>
</p>

<p align="center">
  A task manager for your whole home server, in the browser.<br/>
  See which process, container or service is using CPU, memory, network, disks and GPU, now and over the last days.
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
  <b>English</b> · <a href="README.de.md">Deutsch</a>
</p>

---

## What it does

A home server runs dozens of containers, and when it gets slow or a fan spins up, the question is always the same: who is it? GiggleScope answers that on one page. It groups every process by its container or system service, adds what connected programs such as Jellyfin or qBittorrent are doing right now, and remembers the causes for later.

It also keeps an eye on what is easily forgotten: disks and snapshots, backups, certificates, pending updates and sign-ins. If something is wrong, it sends a message to your phone.

GiggleScope only reads. Besides its own settings and accounts it changes nothing on the server.

![Overview with sample values](docs/images/overview.png)

> [!NOTE]
> Every 0.x version is a pre-release. Settings and names may still change, the [changelog](CHANGELOG.md) says what to do.

## Features

- **Live:** processes grouped by container and service, performance down to single cores, disks and container networks
- **Services:** playbacks and downloads of well-known programs, and any other program through a small [description](docs/services.md) of your own
- **History:** one sample per minute with its main causes
- **Storage:** ZFS, Btrfs and software RAID with errors, scrubs and the age of snapshots
- **Backups:** Borg, restic, Kopia, Duplicati, Proxmox Backup or any other folder
- **Maintenance:** containers that stop or crash, websites and certificates, cron jobs and systemd timers, logs
- **Alerts:** Gotify, ntfy, Telegram, e-mail, Apprise and webhooks for Discord, Slack and others, muted for a while when you work on the server
- **Security:** CrowdSec, Fail2ban, pending updates and on request the vulnerabilities they fix
- **Visits:** who opens which site, signs in or uses a Samba share
- **Sign-in:** local accounts with a second factor, OIDC, or the headers of a reverse proxy
- **Terminal** in the browser, optional and in a container of its own
- **Tile** for dashboards
- English and German, usable on a phone

![Processes with sample values](docs/images/processes.png)

## Requirements

- Any Linux distribution with systemd, such as Debian, Ubuntu, Fedora, Red Hat and its relatives, openSUSE or Arch
- Docker with Compose, or [Podman](docs/installation.md#podman) with podman-compose, and cgroup v2, which current distributions have
- For more than a trial: a domain and a reverse proxy with HTTPS, for example Traefik, Caddy, nginx or BunkerWeb

GiggleScope looks for things where Linux distributions usually keep them and detects hardware, networks and file systems itself. Nothing depends on a certain brand of processor, folder layout or domain. Where a distribution differs, a [setting](docs/configuration.md) names the place. Systems without the usual folders, such as NixOS, are not supported. Graphics cards and integrated graphics of NVIDIA, Intel and AMD are measured, the latter two not yet tried on real hardware.

Everything runs in containers, nothing is installed on the server. All files for it are in the folder [`docker`](docker).

## Getting started

```bash
git clone https://github.com/Rdiger-36/GiggleScope.git
cd GiggleScope/docker
./setup.sh
```

It asks for the domain and the reverse proxy and detects the rest: free port, time zone, ZFS, NVIDIA, apt, SELinux and CrowdSec. Before anything starts it shows the result and asks. At the end it prints the one-time code and where the reverse proxy has to point. Without a domain GiggleScope is only reachable on the server itself, good for a first look.

Afterwards the page takes over: it asks for the one-time code, creates the first admin with a second factor and lets you choose the views. Services, alerts and further accounts follow in the settings.

![Settings with the views and their sources](docs/images/settings.png)

Logs, visits and the terminal stay off until you switch them on.

For Portainer, Dockge and similar there is one file, [`docker/stack.yml`](docker/stack.yml).

`./setup.sh update` updates, `./setup.sh terminal` adds the terminal and `./setup.sh uninstall` removes everything again. The volume `gigglescope_history` holds accounts, settings and history and belongs into the backup.

➡️ **[Installation](docs/installation.md)**: stack, Compose by hand, reverse proxy, terminal, update and removal

## Documentation

| Page | Content |
|---|---|
| [Installation](docs/installation.md) | stack, Compose, reverse proxy, terminal, update, uninstall |
| [Views](docs/views.md) | what they show and where their limits are |
| [Configuration](docs/configuration.md) | all settings, sign-in through OIDC or a proxy |
| [Services](docs/services.md) | your own programs, described in a file |
| [Help](docs/help.md) | page not reachable, locked out, something not found |
| [Contributing](CONTRIBUTING.md) | tests, translations, new programs |

## What leaves the server

GiggleScope sends no usage data. It connects to the outside only for this:

| Target | When | Switch |
|---|---|---|
| GitHub | an admin opens Settings, Info: asks for the newest version | `UPDATE_CHECK=off` |
| Distribution and CISA | looks up vulnerabilities, names the packages with security updates to the distribution | off, `CVE_LOOKUP=on` |
| Channels for messages | an alert starts or ends | only those you set up |
| Login service | sign-in through OIDC | only if you set it up |
| Your websites | checks whether they answer | view Websites |
| `1.1.1.1` and `9.9.9.9` | with the checks of your websites, tells an outage of the line from one of the site | `INTERNET_CHECK=none` |
| DNS server of the host | names for addresses in the network details | |

## Security

> [!IMPORTANT]
> GiggleScope sees all processes, command lines and logs of the server. Treat access to it like access to the server itself, and never publish its port. It belongs behind a reverse proxy with HTTPS.

- `compose.docker.yml` lets every program on the server read the list and settings of all containers through `127.0.0.1:2375`. It cannot change anything.
- `BIND` belongs on an address only the reverse proxy can reach.
- Logs, the terminal and everything about sign-in need a second factor. Read-only accounts see neither these nor command lines.
- Allow the way `proxy` only if the proxy signs users in and overwrites the headers with user and groups.
- Credentials of services are stored encrypted and never shown again. The key lies next to the database unless you set `SECRET_KEY`.
- Credentials in command lines and logs are masked by patterns. That does not catch every case.
- The terminal runs in a container of its own, without port or internet access, and asks for the passphrase of its SSH key on every connection.

Report security problems privately, see [SECURITY.md](SECURITY.md).

## Translations

The page and its messages speak English and German. Scripts, logs and the terminal stay English on purpose, so that bug reports read the same everywhere. Another language is one file, see [Contributing](CONTRIBUTING.md#adding-a-language).

## Feedback

Found a bug or missing something? [Let me know](https://github.com/Rdiger-36/GiggleScope/issues). [Help](docs/help.md) has the most common problems.

## License

[GPL-3.0](LICENSE)

## Support me

<a href="https://ko-fi.com/rdiger36"><img src="https://storage.ko-fi.com/cdn/kofi2.png?v=3" alt="Buy Me a Coffee at ko-fi.com" height="36" /></a>

A big thank you to all my [supporters](https://github.com/Rdiger-36/Rdiger-36/blob/main/SUPPORTERS.md)!
