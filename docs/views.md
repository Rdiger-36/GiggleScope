# Views and their limits

**English** · [Deutsch](views.de.md)

## Processes and performance

- CPU percentages refer to the whole server, so one busy core of eight shows as 12.5 %.
- Performance, Network has a switch for the virtual networks of Docker. It shows each network with its containers, their addresses and the port of the bridge, and containers with an address of their own (macvlan, ipvlan). The numbers are those of the containers, so traffic between two of them counts on both sides. The port appears once a container had traffic. Nothing is read while the view is closed, and no further permission at the socket proxy is needed.
- Network traffic is known per container. Per process it is known only for system services and containers in the host network, and only for TCP. The rest appears as unassigned traffic.
- Values of containers include traffic within the server.

## Graphics cards

Several cards each have an entry of their own in Performance. The overview, the tile and the history show the one with the most to do.

- **NVIDIA** is read with `nvidia-smi` and needs `compose.nvidia.yml`.
- **Intel** (integrated graphics and Arc) and **AMD** (Radeon cards and processors with graphics) need nothing. The kernel counts what each process does, since Linux 5.19, with the driver `xe` since 6.11. Very old Radeon cards with the driver `radeon` are not supported.
- Intel and Radeon cards since the RX 7000 do not tell encoding from decoding, so there is one value for video.
- What a driver does not tell is left out. Integrated graphics have no memory of their own, shown is what the programs use of the main memory. For Intel cards the size of the memory is missing.
- For Intel the usage of the card is the sum of its processes. A process that starts to use the card later appears after up to ten seconds.
- With processors of AMD the power includes the processor itself.

## File systems

The overview shows one entry per drive and ZFS pool, or what was chosen in Settings, General. Performance, Disks has a switch for all file systems. With `compose.zfs.yml` the numbers of ZFS come from `zfs list` and include snapshots, without it from the mounted datasets. Network drives are listed but only read once they are chosen, because a server that is gone would block GiggleScope.

## Tasks

Crontabs, cron entries in the journal and systemd timers. A comment line `# Command: ...` above an entry in a crontab becomes its description.

## Health and alerts

ZFS is read with the programs of the host, Btrfs and Linux software RAID directly from the kernel. For Btrfs, snapshots appear only if snapper creates them. Websites are checked directly against `SITES_IP`, independent of DNS. Every alert is sent once, followed by an all-clear. Health can mute the messages for 1 hour, 4 hours or a day, for example during maintenance. Alerts still appear on the page, and what is left afterwards is sent then. Websites and containers that never worked since GiggleScope started watching raise no alert. An outage of the whole server goes unnoticed, that needs a check from outside.

## Security

CrowdSec and Fail2ban are read from their SQLite databases every minute. Fail2ban forgets bans after `dbpurgeage`, one day by default, so set that to `7d` for a full week.

On Debian and Ubuntu updates come from `apt-get -s dist-upgrade` against the package lists of the host. Elsewhere a timer on the host writes a report. zypper and pacman do not say which updates concern security. Nothing is blocked, unblocked or installed.

`CVE_LOOKUP`, in Settings, Views, Updates, adds the CVE numbers of pending security updates. On Debian and Ubuntu they come from the changelogs of these packages on the server of the distribution, with dnf from the report. A list by CISA tells which of them are being exploited, these raise an alert. This is no scan: vulnerabilities without an update do not appear, containers are not examined, and not every changelog names its numbers. zypper and pacman have none.

## Visits

One row per hour, address and website. Requested subpages and file names are not stored.

- Requests come from the log of the reverse proxy. The default log of BunkerWeb and nginx does not name the requested site, GiggleScope then derives it from the referring page and from the checks of Authelia. Appending ` site=$server_name` to `LOG_FORMAT` makes it exact. Append it at the end: at the front CrowdSec would read it as well and count attacks per site.
- Sign-ins come from the login service and from SSH, there from `auth.log` or the systemd journal.
- Direct connections are sampled every 30 seconds, shorter ones and UDP are missing.
- For Samba shares with `force user`, `sudo scripts/samba-login-names.sh on` makes Samba log the name used to sign in. `off` takes it back.

## Terminal

The terminal is a container of its own that signs in to the server through SSH. Add it with `./setup.sh terminal` in the folder `docker`, or uncomment the block `terminal` in `stack.yml`. Then switch it on in Settings, Views.

The first visit creates an SSH key, asks for its passphrase and shows one command. Run it on the server as the user who should sign in: it adds the key to `~/.ssh/authorized_keys`, valid only from the network of the terminal and without forwarding. Until then the key opens nothing.

- Close the access: `sed -i '/ gigglescope-terminal$/d' ~/.ssh/authorized_keys`
- Forgotten passphrase: close the access, then `docker exec gigglescope-terminal rm /key/id_ed25519`. The next visit starts over.
- No connection: the firewall of the server has to allow SSH from `TERMINAL_NET`.

With another `CONTAINER_NAME`, the names in these commands change accordingly.

## Tile

`/tile` is a small view for a dashboard. Settings, Tile explains how to embed it and sets its content, heading, address, colors, also of each chart, and what a click opens. The colors of the charts apply to the overview as well. `?only=disks` at the end of the address reduces it to the fill levels, for a second tile. Only the website in `EMBED_IN` may embed it, and it requires the same sign-in as the page or a key.

### Access with a key

Settings, Tile creates a key for dashboards that have no sign-in of GiggleScope. This needs a second factor. The key is shown once and only its digest is stored. It opens the values of the tile and nothing else: load, network, temperature, file systems, number of alerts, name and target of the tile. A new key replaces the old one at once.

- **As an embedded page:** `https://gigglescope.example.com/tile#key=KEY`. This also works if dashboard and GiggleScope have different domains. `EMBED_IN` is still needed. The part after `#` never reaches a server or its log, but whoever can open the dashboard can read it. With `?only=disks` the key comes last: `/tile?only=disks#key=KEY`.
- **As an interface:** `/api/tile` answers with JSON. The dashboard sends the key as a header, so it stays on the server if the dashboard asks from there:

```bash
curl -H "Authorization: Bearer KEY" https://gigglescope.example.com/api/tile
```

`cpu`, `mem` and `gpu` are percentages, `rx` and `tx` bytes per second, `temp` is in °C. `fs` lists the file systems with `name`, `pct`, `free` and `total`, `alerts` is the number of alerts and `points` the course of the last five minutes. An example for Homepage:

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

If the reverse proxy itself asks for a sign-in, for example with Authelia, it refuses the request before GiggleScope sees the key. Then these addresses need an exception. In Authelia it has to stand above the rule for the rest of the domain:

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

GiggleScope still checks the key or the sign-in at these addresses. With another `TILE_PATH`, its name belongs into the list as well. Signed in through the headers of the proxy, the tile no longer gets them at these addresses and then always needs the key. A dashboard on the same server can also ask GiggleScope directly, without the proxy. The name or address it uses has to be in `ALLOWED_HOSTS`.

A login page usually refuses to be embedded. [examples/bunkerweb-tile-login.conf](examples/bunkerweb-tile-login.conf) shows how BunkerWeb can answer with a sign-in button instead.
