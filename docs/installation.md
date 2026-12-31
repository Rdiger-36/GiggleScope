# Installation

**English** · [Deutsch](installation.de.md)

The short way with `setup.sh` is in the [README](../README.md#setup). This page has the others and what comes afterwards. If something does not work, see [help.md](help.md).

## As a stack

For Portainer, Dockge, Komodo and similar: copy [`docker/stack.yml`](../docker/stack.yml) into a new stack, change the lines marked with `CHANGE`, uncomment what fits the server and deploy. The file needs no others. The one-time code stands in the log of the container `gigglescope`.

If the reverse proxy runs in a container, `BIND` has to be an address of the server that it can reach. This prints it, with the name of the container at the end:

```bash
docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}} {{end}}' traefik
```

## By hand with Compose

```bash
cd GiggleScope/docker
cp .env.example .env && chmod 600 .env
```

Adjust `.env`, then run `docker compose up -d`. The one-time code stands in `docker logs gigglescope`. `COMPOSE_FILE` in `.env` joins the parts, for example `COMPOSE_FILE=compose.yml:compose.docker.yml:compose.zfs.yml`:

| File | Adds |
|---|---|
| `compose.docker.yml` | read-only access to Docker, not needed with a socket proxy of your own |
| `compose.apt.yml` | pending updates on Debian and Ubuntu |
| `compose.crowdsec.yml` | CrowdSec and locations of addresses |
| `compose.selinux.yml` | access on hosts with SELinux, such as Fedora and Red Hat |
| `compose.nvidia.yml` | usage of an NVIDIA card, Intel and AMD need no file |
| `compose.zfs.yml` | state of ZFS pools |
| `compose.terminal.yml` | terminal in the browser |
| `compose.build.yml` | builds GiggleScope from the repository instead of pulling the image |

Btrfs, software RAID and Fail2ban need no extra file. For pending updates on Red Hat, Fedora, SUSE and Arch run `sudo scripts/updates-report.sh on`, which lets the host write a report twice a day.

## Reverse proxy

Forward the domain to `http://BIND:PORT`, with WebSocket for the terminal and the original host name. For Caddy this is enough, with the address `setup.sh` printed:

```
gigglescope.example.com {
    reverse_proxy 172.18.0.1:8420
}
```

A firewall on the server has to let the proxy reach this port.

## Terminal

Optional, a container of its own. In the folder `docker`:

```bash
./setup.sh terminal
```

In a stack, uncomment the block `terminal` instead. Then switch on the terminal in Settings, Views and open it. The first visit asks for a new passphrase and shows one command that allows the key on the server. More in [docs/views.md](views.md#terminal).

## Update

| Installed with | Update |
|---|---|
| the script | `./setup.sh update` |
| a stack | pull the images again and redeploy |
| Compose | `git pull`, `docker compose pull`, `docker compose up -d` |

The images `ghcr.io/rdiger-36/gigglescope` and `ghcr.io/rdiger-36/gigglescope-terminal` exist for amd64 and arm64. The tag `dev` is the newest pre-release, a version such as `0.2.0` pins one, in `.env` through `GIGGLESCOPE_VERSION`. Every 0.x version is a pre-release, `latest` starts with 1.0.0.

The volume `gigglescope_history` holds accounts, settings and history. It belongs into the backup.

## Uninstall

`./setup.sh uninstall` removes the containers and asks separately whether accounts, settings and history go as well. Without that, `docker compose up -d` brings everything back.

For a stack, delete it in the stack manager and, if the data should go, the volumes whose names end in `_history`, `_terminal` and `_terminal-key`. The key of the terminal is removed on the server with `sed -i '/ gigglescope-terminal$/d' ~/.ssh/authorized_keys`.
