"""The programs that run containers: Docker, or Podman through the interface it has in common with Docker.

DOCKER_URL can name several, for example Docker next to Podman, or the Podman of single users. Everything here only reads.
"""
import http.client
import json
import os
import re
import urllib.request

import config
from host import ROOT

# How the control group of a container is called: Docker, Podman, Podman through systemd (Quadlet). Others use the bare id.
# The helper conmon has a group of its own, libpod-conmon-ID, and does not belong to the container
GROUP = re.compile(r"/(?:docker-|libpod-(?:payload-)?)?([0-9a-f]{64})(?:\.scope)?(?:/|$)", re.M)
# Programs that carry Podman containers. What the network helpers pass on already counts for the container
HELPERS = ("podman", "conmon", "catatonit", "aardvark-dns", "netavark")
FORWARDERS = ("docker-proxy", "rootlessport", "rootlessport-ch", "pasta", "pasta.avx2", "slirp4netns")
FAILED = (OSError, ValueError, http.client.HTTPException)

_home = {}    # id or name of a container: address of its engine
_names = {}   # address: Docker or Podman
_own = None   # folder of the own control group, looked up once


def _own_folder(inside="/sys/fs/cgroup", outside=ROOT + "/sys/fs/cgroup"):
    """The control group GiggleScope runs in, seen from the host. Empty if it sees the whole tree itself.

    A container with a view of its own takes its group for the root. Both are the same folder, so they have the same number.
    """
    try:
        number = os.stat(inside).st_ino
        if number == os.stat(outside).st_ino:
            return ""
        return next((path.removeprefix(outside) for path, _, _ in os.walk(outside) if os.stat(path).st_ino == number), "")
    except OSError:
        return ""


def group(pid="self"):
    """The line 0::/path with the control group of a process, always from the root of the host.

    cgroup: host in the Compose file does the same, but podman-compose ignores it.
    """
    global _own
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            text = f.read()
    except OSError:
        return ""
    if _own is None:
        _own = _own_folder()
    m = _own and re.search(r"^0::(/.*)$", text, re.M)
    return "0::" + os.path.normpath(f"{_own}/{m[1]}") + "\n" if m else text


def container_id(group):
    """The id of the container a control group belongs to, empty if it is none."""
    m = GROUP.search(group)
    return m[1] if m else ""


def name(url):
    """What answers at this address: Docker or Podman."""
    if url not in _names:
        try:
            with urllib.request.urlopen(url + "/version", timeout=5) as r:
                _names[url] = "Podman" if "podman" in r.read().decode(errors="replace").lower() else "Docker"
        except FAILED:
            return "Docker"   # a proxy may forbid the question
    return _names[url]


def listing(stopped=False):
    """(containers, {address: error}). Every container carries the address of its engine as Engine."""
    out, errors = [], {}
    for url in config.DOCKER_URL:
        try:
            with urllib.request.urlopen(f"{url}/containers/json{'?all=1' if stopped else ''}", timeout=8) as r:
                found = json.load(r)
        except FAILED as e:
            errors[url] = str(e)
            continue
        for c in found:
            c["Engine"] = url
            # Docker writes a failed health check into the status, Podman next to it
            if (c.get("Health") or {}).get("Status") == "unhealthy" and "(unhealthy)" not in c["Status"]:
                c["Status"] += " (unhealthy)"
            # The container that holds the network of a pod has a random name
            if c["Names"][0].endswith("-infra") and not c["Image"]:
                nets = (c.get("NetworkSettings") or {}).get("Networks") or {}
                pod = next((a for n in nets.values() for a in n.get("Aliases") or [] if not c["Id"].startswith(a)), "")
                c["Names"] = [f"/{pod}-infra"] if pod else c["Names"]
            _home[c["Id"]] = _home[c["Names"][0].lstrip("/")] = url
        out += found
    return out, errors


def ask(container, path, timeout=10):
    """Opens an address below a container, given by id or name, at the engine that runs it."""
    url = _home.get(container) or next((u for k, u in list(_home.items()) if len(container) >= 12 and k.startswith(container)), config.DOCKER_URL[0])
    return urllib.request.urlopen(f"{url}/containers/{container}/{path}", timeout=timeout)
