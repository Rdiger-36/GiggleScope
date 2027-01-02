# Changelog

Every 0.x version is a pre-release. The first stable version will be 1.0.0.

Version 0.2.5

Breaking:

- `TILE_COLORS` is now called `COLORS`. Colors chosen on the settings page are taken over, only the environment has to be changed

New:

- Settings, Colors: an accent color for every page, and the colors of the charts, now also for disks
- Overview, Performance and History use the colors of the charts as well. Settings, Colors chooses which views do

---

Version 0.2.4

New:

- Every chart of the tile has a color of its own, and Settings, Tile or `TILE_COLORS` can change each of them

---

Version 0.2.3

New:

- Key for the tile: dashboards show it without a sign-in, also on another domain, or read its values as JSON from `/api/tile`. Settings, Tile creates the key. It opens the values of the tile and nothing else

---

Version 0.2.2

New:

- Podman: containers of root, of single users, in pods and from Quadlet appear like those of Docker, with state, crashes, logs and networks. `docker/setup.sh` sets GiggleScope up with Podman as well
- `DOCKER_URL` can name several addresses, for example Docker and Podman on the same server

Changed:

- GiggleScope recognizes containers even if it does not run with `cgroup: host`

---

Version 0.2.1

The first public version.

- Processes grouped by container and service, performance of processor, memory, network, disks and graphics, and a history with the main causes
- Graphics of NVIDIA, Intel and AMD, integrated or as a card. Intel and AMD were not tried on real hardware yet, reports are welcome
- Playbacks and downloads of well-known programs, and any other program through a small description of your own
- State of ZFS, Btrfs, software RAID, backups, containers, websites, certificates, tasks and updates, with alerts to your phone
- CrowdSec, Fail2ban, visits, logs and a terminal, the last three off until you switch them on
- Local accounts with a second factor, OIDC or the headers of a reverse proxy
- `docker/setup.sh` for the installation, or `docker/stack.yml` for Portainer, Dockge and similar
- English and German
