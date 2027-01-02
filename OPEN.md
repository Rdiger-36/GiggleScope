# Open points

- After saving settings GiggleScope restarts itself. The live samples of the last minutes are lost, the history is not.
- Failed sign-ins are counted in memory, a restart forgets them. They do not appear in the visits yet.
- Signing out of GiggleScope does not sign out of the login service. A user removed there keeps the session until `SESSION_HOURS` is over.
- OIDC was tried with Authelia. authentik and Keycloak are untested.
- The key for the tile was tried in a browser across two sites without a proxy. The rule for Authelia and the example for Homepage in `docs/views.md` are untested.
- Passkeys are not supported.
- Parts are detected at start only. A card or pool added later appears after a restart, which the info area offers.
- Texts written by other programs, such as descriptions of systemd timers or messages of connected services, appear in their own language.
- Texts in descriptions of your own have one language, apart from common words the language files know.
- The terminal was not tried on hosts with SELinux, which may keep it from reading the host key.
- `setup.sh` was tried completely on Ubuntu only. On Debian, Fedora, AlmaLinux, openSUSE, Arch and Alpine its questions and detection ran in a container with a simulated Docker. Systems of NAS makers and rootless Docker are untested.
- Graphics of Intel and AMD were tested with sample data made from the source of the kernel only, never with a real card.
- The terminal container, `nvidia-smi` and the programs of ZFS are not covered by tests. Software RAID, authentik, Keycloak and Nginx Proxy Manager were tested with sample data only.
- The update report was tried on Fedora and openSUSE. Arch was tested with sample output only.
- With Btrfs and software RAID, snapshots of tools other than snapper are not shown.
- Traefik log files and other proxies outside a container cannot be read, the proxy has to run in a container.
- Virtual networks: macvlan and ipvlan were tested with sample data only. Containers without an IPv4 address and networks without a running container and without a bridge do not appear.
- Services described in a file cannot sign in with a request of their own and do not feed the playbacks on the overview.
- Podman was tried with version 6.1 and podman-compose on Fedora only. NVIDIA cards need steps of their own there. Podman does not tell when somebody stops a container, so one that ends with an error code after an ordinary stop counts as a crash.
- LXC, Incus and Kubernetes are not supported. Containers of containerd show up with their id only.

## Ideas

Not decided and not started.

- **Report of known vulnerabilities (CVE) that affect the server.** Useful only if it stays short, because a plain scan of a home server lists hundreds of entries nobody can act on.
  - Shown are entries that fit an installed version and either have a fix or are known to be exploited (CISA KEV), sorted by that, each with what to do: update the package, pull the image, restart.
  - System packages: the security data of the distribution, which knows about backported fixes. A comparison of version numbers alone would raise false alarms.
  - Containers: a scanner such as Trivy or Grype as an optional part. It needs read access to the images and downloads its database, so it stays off until switched on. To be settled: how it gets that access without more rights at the Docker socket.
  - The list of installed software never leaves the server. Databases are downloaded, nothing is looked up online by name.
  - Alerts only for new entries that are exploited or critical with a fix. Entries can be hidden with a reason.
  - The first step is done: `CVE_LOOKUP` shows the numbers of pending security updates without a scanner.
