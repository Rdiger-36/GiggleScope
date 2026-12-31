# Help

**English** · [Deutsch](help.de.md)

Commands assume the container name `gigglescope`. The log is the first place to look: `docker logs gigglescope`. With Podman every `docker` becomes `sudo podman`. It names every setting that cannot be used.

## The page does not open

- **At all:** check with `docker ps` that the container runs and is healthy. `BIND` decides which address it listens on. With `127.0.0.1` only the server itself reaches it, and a reverse proxy in a container does not. [installation.md](installation.md#as-a-stack) shows how to find the right address.
- **502 or 504 from the proxy:** the proxy does not reach `BIND:PORT`. Often a firewall on the server blocks the way from the Docker network to the port.
- **"Host not allowed":** the name in the address bar is missing in `ALLOWED_HOSTS`.

## Setup and sign-in

- **The one-time code has expired:** it is valid for 30 minutes, `docker restart gigglescope` prints a new one.
- **The code of the authenticator app is refused:** the clocks of server and phone have to agree.
- **Too many failed tries:** wait 15 minutes. If this hits everybody at once, `PROXY_CONTAINER` is missing.
- **Locked out:** `docker exec -it gigglescope python3 manage.py` lists what helps, such as a new password or removing the second factor. See [configuration.md](configuration.md#locked-out).

## Something is not found

Settings, Views names the Compose file a source needs, if this server has something to show. The script adds such files on `./setup.sh`, in a stack the matching lines are uncommented.

- **No containers:** GiggleScope has no access to Docker or Podman, `compose.docker.yml` is missing. With Podman, `podman.socket` has to run as well.
- **No updates on Fedora, Red Hat, SUSE or Arch:** `sudo scripts/updates-report.sh on` is missing.
- **Permission denied on Fedora or Red Hat:** `compose.selinux.yml` is missing.
- **All visitors have the same address:** `PROXY_CONTAINER` is missing, or the proxy itself sees only one address.
- **A service does not answer:** its address has to be reachable from the server. "Check connection" in Settings, Services shows the reason.

## No messages arrive

Settings, Alerts sends a test message through every channel. Health shows whether messages are muted.

## Asking for help

Settings, Info has diagnostics to copy. They contain no addresses or keys, look through them before you publish them anyway. Then [open an issue](https://github.com/Rdiger-36/GiggleScope/issues). Report security problems as described in [SECURITY.md](../SECURITY.md) instead.
