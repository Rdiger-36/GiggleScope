"""Virtual networks from the kernel's files and the list of containers."""
import io
import json
import os
import tempfile
import types
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import collector
import engines
import networks

HEAD = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n"
HOST = HEAD + "eth0\t00000000\t0100A8C0\t3\t0\t0\t0\t00000000\t0\t0\t0\neth0\t000200C0\t0\t1\t0\t0\t0\t00FFFFFF\t0\t0\t0\ndocker0\t000011AC\t0\t1\t0\t0\t0\t0000FFFF\t0\t0\t0\nproxynet\t000012AC\t0\t1\t0\t0\t0\t0000FFFF\t0\t0\t0\n"
INSIDE = HEAD + "eth0\t00000000\t010011AC\t3\t0\t0\t0\t00000000\t0\t0\t0\neth0\t000011AC\t0\t1\t0\t0\t0\t0000FFFF\t0\t0\t0\neth1\t000012AC\t0\t1\t0\t0\t0\t0000FFFF\t0\t0\t0\n"


def dev(**counters):
    """A net/dev file with received and sent bytes per interface."""
    return "a\nb\n" + "".join(f"  {n}: {rx} 0 0 0 0 0 0 0 {tx} 0 0 0 0 0 0 0\n" for n, (rx, tx) in counters.items())


class Bridges(unittest.TestCase):
    """Reading interfaces."""

    def test_only_virtual_ports(self):
        with tempfile.TemporaryDirectory() as d:
            for p in ("br0/bridge", "br0/brif/eth0", "br0/brif/veth1", "eth0/device", "veth1", "lo"):
                os.makedirs(f"{d}/{p}")
            self.assertEqual(networks.bridges(d), {"br0": ["veth1"]})
        self.assertEqual(networks.bridges("/does/not/exist"), {})

    def test_routes(self):
        with mock.patch.object(networks, "read", return_value=HOST):
            self.assertEqual([(n, str(net)) for n, net in networks.routes("x")], [("eth0", "192.0.2.0/24"), ("docker0", "172.17.0.0/16"), ("proxynet", "172.18.0.0/16")])

    def test_traffic_as_the_containers_see_it(self):
        old, new = {"v1": (0, 0), "v2": (500, 0), "gone": (1, 1)}, {"v1": (100, 2000), "v2": (0, 0), "new": (9999, 9999)}
        self.assertEqual(networks.traffic(old, new, ["v1", "v2", "gone", "new"], 2), (1000, 50))
        self.assertEqual(networks.traffic(old, new, ["v1"], 0), (0, 0))


class Overview(unittest.TestCase):
    """Who is attached where."""

    def setUp(self):
        """Two bridges, one of them with a name of its own, and four containers."""
        c = lambda name, mode="x", **nets: {"name": name, "netmode": mode, "nets": [{"name": n, "id": n * 20, "ip": ip} for n, ip in nets.items()]}
        self.files = {"/proc/net/route": HOST, "/proc/10/net/route": INSIDE, "/proc/net/dev": dev(v1=(70, 30), v2=(5, 6)), "/proc/10/net/dev": dev(lo=(1, 1), eth0=(30, 70), eth1=(8, 9))}
        self.col = types.SimpleNamespace(
            containers={"a" * 64: c("web", bridge="172.17.0.2", front="172.18.0.2"), "b" * 64: c("lan", tv="192.0.2.50"), "c" * 64: c("agent", "host"), "d" * 64: c("helper", "container:" + "a" * 64)},
            snap={"groups": [{"id": "a" * 12, "kind": "container", "pid": 10}]}, netraw=[(100, {"v1": (0, 0)}), (102, {"v1": (200, 4000)})])
        self.nets = networks.Networks(self.col)
        for p in (mock.patch.object(networks, "read", lambda path, default="": self.files.get(path, default)), mock.patch("collector.read", lambda path, default="": self.files.get(path, default)),
                  mock.patch.object(networks, "bridges", lambda: {"docker0": ["v1"], "proxynet": ["v2"], "virbr0": []})):
            p.start()
            self.addCleanup(p.stop)

    def test_containers_and_networks(self):
        d = self.nets._build()
        by = {n["name"] or n["iface"]: n for n in d["networks"]}
        self.assertEqual({k: ([c["name"] for c in n["containers"]], n["iface"], n["kind"]) for k, n in by.items()},
                         {"bridge": (["web"], "docker0", "bridge"), "front": (["web"], "proxynet", "bridge"), "tv": (["lan"], "", "direct"), "virbr0": ([], "virbr0", "bridge")})
        self.assertEqual(d["networks"][-1]["iface"], "virbr0", "empty ones come last")
        self.assertEqual((by["bridge"]["rx"], by["bridge"]["tx"], by["bridge"]["subnet"]), (2000, 100, "172.17.0.0/16"))
        web = by["bridge"]["containers"][0]
        self.assertEqual((web["iface"], web["port"], web["rx"], web["shared"]), ("eth0", "v1", None, ["helper"]))
        self.assertEqual((by["front"]["containers"][0]["iface"], by["front"]["containers"][0]["port"]), ("eth1", ""), "different numbers prove nothing")
        self.assertEqual((d["host"], d["points"]), (["agent"], [{"t": 102, "nets": {"docker0": (2000, 100)}}]))

    def test_rates_and_remembered_port(self):
        with mock.patch.object(networks.time, "time", return_value=1000):
            self.nets._build()
        self.files["/proc/10/net/dev"] = dev(eth0=(2030, 170), eth1=(8, 9))
        with mock.patch.object(networks.time, "time", return_value=1002):
            web = next(n for n in self.nets._build()["networks"] if n["name"] == "bridge")["containers"][0]
        self.assertEqual((web["rx"], web["tx"], web["port"]), (1000, 50, "v1"))

    def test_ambiguous_ports(self):
        self.files["/proc/net/dev"] = dev(v1=(70, 30), v3=(70, 30))
        with mock.patch.object(networks, "bridges", lambda: {"docker0": ["v1", "v3"]}):
            self.assertEqual(self.nets._build()["networks"][0]["containers"][0]["port"], "")

    def test_viewers_share_one_result(self):
        self.assertIs(self.nets.snapshot(), self.nets.snapshot())


class Containers(unittest.TestCase):
    """The answer of Docker."""

    def test_details_can_be_sent_to_the_browser(self):
        """A value JSON does not know breaks the details of every container."""
        answer = [{"Id": "a" * 64, "Names": ["/web"], "Image": "web", "Status": "Up", "Labels": {"traefik.http.routers.web.rule": "Host(`b.example.com`) || Host(`a.example.com`)"},
                   "HostConfig": {"NetworkMode": "front"}, "NetworkSettings": {"Networks": {"front": {"NetworkID": "n1", "IPAddress": "172.18.0.2"}, "none": {"IPAddress": ""}}},
                   "Ports": [{"IP": "0.0.0.0", "PrivatePort": 80, "PublicPort": 8080, "Type": "tcp"}], "Mounts": []}]
        col = types.SimpleNamespace(containers={})
        with mock.patch.object(engines.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(answer).encode())):
            collector.Collector.poll_docker(col)
        c = json.loads(json.dumps(col.containers))["a" * 64]
        self.assertEqual((c["hosts"], c["nets"]), (["a.example.com", "b.example.com"], [{"name": "front", "id": "n1", "ip": "172.18.0.2"}]))
