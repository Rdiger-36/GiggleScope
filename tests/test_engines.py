"""Docker and Podman. The answers of Podman are shortened ones of version 6.1."""
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import config
import engines
import health
import logs

ID, POD = "a1" * 32, "b2" * 32
DOCKER, PODMAN = "http://127.0.0.1:2375", "http://127.0.0.1:2376"


def container(cid, name, status="Up 3 seconds", health="none", image="web", **nets):
    """A container as Podman lists it."""
    return {"Id": cid, "Names": ["/" + name], "Image": image, "State": "running", "Status": status, "Health": {"Status": health}, "HostConfig": {"NetworkMode": "bridge"},
            "NetworkSettings": {"Networks": nets or None}}


class Groups(unittest.TestCase):
    """Which container a process belongs to."""

    def test_names_of_groups(self):
        """Docker, Podman, a pod, a user, Quadlet and others."""
        user = "/user.slice/user-1000.slice/user@1000.service/user.slice"
        for path in (f"/system.slice/docker-{ID}.scope", f"/docker/{ID}", f"/machine.slice/libpod-{ID}.scope/container", f"/machine.slice/machine-libpod_pod_{POD}.slice/libpod-{ID}.scope/container",
                     f"{user}/libpod-{ID}.scope/container", f"/system.slice/web.service/libpod-payload-{ID}", f"/kubepods/pod1/{ID}"):
            self.assertEqual(engines.container_id(f"0::{path}\n"), ID, path)
        for path in ("/", "/system.slice/ssh.service", f"/machine.slice/libpod-conmon-{ID}.scope", f"/machine.slice/machine-libpod_pod_{POD}.slice"):
            self.assertEqual(engines.container_id(f"0::{path}\n"), "", path)

    def test_own_view(self):
        """A container that takes its own group for the root still gets the path from the root of the host."""
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(f"{d}/machine.slice/libpod-{ID}.scope/container")
            self.assertEqual(engines._own_folder(f"{d}/machine.slice/libpod-{ID}.scope/container", d), f"/machine.slice/libpod-{ID}.scope/container")
            self.assertEqual((engines._own_folder(d, d), engines._own_folder("/does/not/exist", d)), ("", ""))
        own = f"/machine.slice/libpod-{ID}.scope/container"
        for own_folder, text, want in ((own, "0::/\n", own), (own, "0::/../../../system.slice/ssh.service\n", "/system.slice/ssh.service"), ("", "0::/init.scope\n", "/init.scope")):
            with mock.patch.object(engines, "_own", own_folder), mock.patch("builtins.open", mock.mock_open(read_data=text)):
                self.assertEqual(engines.group(7), f"0::{want}\n")


class Lists(unittest.TestCase):
    """Several engines next to each other."""

    def setUp(self):
        """Docker runs web, Podman a pod with a container that is ill."""
        self.answers = {DOCKER: [container(ID, "web", "Up 3 seconds (unhealthy)", "unhealthy")],
                        PODMAN: [container("c" * 64, "ill", health="unhealthy"), container(POD, "b2b2-infra", image="", podman={"Aliases": [POD[:12], "shop"]})]}
        self.asked = []
        for p in (mock.patch.object(config, "DOCKER_URL", (DOCKER, PODMAN)), mock.patch.object(engines.urllib.request, "urlopen", self.urlopen), mock.patch.dict(engines._home, clear=True),
                  mock.patch.dict(engines._names, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def urlopen(self, url, timeout=0):
        """Answers like the two engines."""
        self.asked.append(url)
        engine = url[:21]
        if engine not in self.answers:
            raise ConnectionRefusedError("refused")
        return io.BytesIO(json.dumps({"Components": [{"Name": "Podman Engine" if engine == PODMAN else "Engine"}]} if url.endswith("/version") else self.answers[engine]).encode())

    def test_both(self):
        """All containers with their engine, a failed health check in the status, a pod under its name."""
        found, errors = engines.listing()
        self.assertEqual([(c["Names"][0], c["Status"], c["Engine"]) for c in found],
                         [("/web", "Up 3 seconds (unhealthy)", DOCKER), ("/ill", "Up 3 seconds (unhealthy)", PODMAN), ("/shop-infra", "Up 3 seconds", PODMAN)])
        self.assertEqual((errors, engines.name(DOCKER), engines.name(PODMAN)), ({}, "Docker", "Podman"))
        for who, url in (("ill", PODMAN), ("c" * 64, PODMAN), ("c" * 12, PODMAN), (ID[:12], DOCKER), ("unknown", DOCKER)):
            engines.ask(who, "json")
            self.assertEqual(self.asked[-1], f"{url}/containers/{who}/json")

    def test_one_is_gone(self):
        """The other one still answers."""
        del self.answers[DOCKER]
        found, errors = engines.listing(stopped=True)
        self.assertEqual((len(found), list(errors), engines.name(DOCKER)), (2, [DOCKER], "Docker"))

    def test_setting(self):
        """One address or several."""
        self.assertEqual((config.urls(DOCKER + "/"), config.urls(f"{DOCKER}, {PODMAN},")), ((DOCKER,), (DOCKER, PODMAN)))
        for wrong in ("", "unix:///run/podman/podman.sock"):
            with self.assertRaises(ValueError):
                config.urls(wrong)


class Ends(unittest.TestCase):
    """Podman does not announce that somebody stops a container."""

    def end(self, code, oom=False, podman=ID):
        """What is noted after a container ended with this code."""
        h = mock.Mock(kill={}, crash={}, intended={}, ooms=[])
        h._event = lambda *a: health.Health._event(h, *a)
        with mock.patch.object(engines, "ask", lambda *a: io.BytesIO(json.dumps({"State": {"OOMKilled": oom}}).encode())):
            h._event("die", "web", 1000, {"exitCode": code}, podman)
        return h.intended["web"], len(h.crash.get("web", [])), len(h.ooms)

    def test_podman(self):
        """A stop, a crash and a lack of memory."""
        self.assertEqual((self.end("137"), self.end("143"), self.end("3"), self.end("0"), self.end("137", oom=True)), ((True, 0, 0), (True, 0, 0), (False, 1, 0), (False, 0, 0), (False, 1, 1)))

    def test_docker(self):
        """Docker sends a signal first, so without one it is a crash."""
        self.assertEqual(self.end("137", podman=""), (False, 1, 0))

    def test_time_of_logs(self):
        """Docker writes UTC, Podman the time of the server."""
        text = "2026-12-31T16:18:46.123456789Z one\n2026-12-31T17:18:46.123456789+01:00 two"
        with mock.patch.object(logs, "container", lambda *a: (text, [])):
            self.assertEqual(logs.fetch("container", ID), [["2026-12-31T16:18:46Z", "one"], ["2026-12-31T17:18:46+01:00", "two"]])


if __name__ == "__main__":
    unittest.main()
