"""Servers differ in hardware, networks and how Docker is set up. Nothing here may depend on one of them."""
import ipaddress
import os
import tempfile
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import backups
import collector
import config
import health
import tasks

ID = "a1" * 32


class Hardware(unittest.TestCase):
    """Sensors, disks and network ports."""

    def temperatures(self, *chips):
        """What is read from these sensors, each as (name, value of the file)."""
        with tempfile.TemporaryDirectory() as d:
            for i, (name, value) in enumerate(chips):
                os.mkdir(f"{d}/hwmon{i}")
                for file, text in (("name", name), ("temp1_input", value)):
                    with open(f"{d}/hwmon{i}/{file}", "w") as f:
                        f.write(text + "\n")
            return collector.temperatures(d)

    def test_processor_of_any_maker(self):
        for name in ("k10temp", "coretemp", "zenpower", "cpu_thermal"):
            self.assertEqual(self.temperatures(("nvme", "40000"), (name, "51600")), {"NVME 1": 40, "CPU": 52}, name)

    def test_better_sensor_wins(self):
        self.assertEqual(self.temperatures(("acpitz", "27800"), ("coretemp", "60000")), {"ACPITZ 1": 28, "CPU": 60})
        self.assertEqual(self.temperatures(("acpitz", "27800")), {"CPU": 28})

    def test_more_than_ten_sensors_and_broken_ones(self):
        chips = [("nvme", "")] * 11 + [("coretemp", "45000")]
        self.assertEqual(self.temperatures(*chips), {"CPU": 45})
        self.assertEqual(collector.temperatures("/does/not/exist"), {})

    def test_disks(self):
        for name in ("sda", "sdaa", "vda", "xvdb", "nvme0n1", "mmcblk0"):
            self.assertTrue(collector.DISK.fullmatch(name), name)
        for name in ("sda1", "nvme0n1p2", "mmcblk0p1", "dm-0", "loop0", "zd16", "md0", "sr0"):
            self.assertFalse(collector.DISK.fullmatch(name), name)

    def test_port_without_hardware(self):
        head = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
        routes = head + "eth0\t00000000\t010200C0\t3\t0\t0\t0\t00000000\neth0\t000200C0\t0\t1\t0\t0\t0\t00FFFFFF\n"
        with mock.patch.object(collector, "read", lambda path: routes):
            self.assertEqual(collector.default_nic(), ["eth0"])


class Containers(unittest.TestCase):
    """Docker with other drivers, folders and networks."""

    def test_counters(self):
        for group in (f"/system.slice/docker-{ID}.scope", f"/docker/{ID}", f"/custom/{ID}", f"/user.slice/user-1000.slice/user@1000.service/user.slice/docker-{ID}.scope"):
            for inner in ("", "/init"):
                with mock.patch.object(collector, "read", lambda path, text=f"0::{group}{inner}\n": text if path == "/proc/7/cgroup" else ""):
                    self.assertEqual(collector.cgroup(ID, 7), f"{collector.HOST}/sys/fs/cgroup{group}/")

    def test_networks_outside_the_usual_range(self):
        """The gateway of a bridge belongs to the server, the one of a macvlan is the router."""
        bridge = {"Gateway": "198.51.100.1", "IPPrefixLen": 24, "IPv6Gateway": "fd12::1", "GlobalIPv6PrefixLen": 64}
        macvlan = {"Gateway": "192.0.2.1", "IPPrefixLen": 24, "IPv6Gateway": "", "GlobalIPv6PrefixLen": 0}
        asked = []
        own = lambda family="-4": asked.append(family) or ({"198.51.100.1"} if family == "-4" else {"fd12::1"})
        with mock.patch.object(collector, "FOUND_NETS", []) as found, mock.patch.object(collector, "_gateways", set()), mock.patch.object(collector, "host_addresses", own):
            for _ in range(3):
                collector.learn([bridge, macvlan, {}])
            self.assertEqual(sorted(map(str, found)), ["198.51.100.0/24", "fd12::/64"])
            self.assertEqual(asked, ["-4", "-6"], "asked only when there is something new")
            self.assertEqual([collector.scope_of(ipaddress.ip_address(x)) for x in ("198.51.100.9", "192.0.2.50", "fd12::9")], ["internal", "LAN", "internal"])


class Work(unittest.TestCase):
    """Tasks wherever they are kept."""

    def test_own_tasks(self):
        for cmd in ("/srv/tools/sync.sh", "/usr/local/bin/x", "/opt/a/b", "/home/demo/x.py", "docker exec app run"):
            self.assertTrue(tasks.OWN.search(cmd), cmd)
        self.assertFalse(tasks.OWN.search("/usr/libexec/atrun"))

    def test_backup_programs(self):
        self.assertTrue(all(backups.JOB.match(n) for n in ("borgmatic", "restic-home", "kopia")))
        self.assertFalse(backups.JOB.match("logrotate"))

    def test_internet_check_can_be_off(self):
        self.assertEqual(config.remotes("none"), [])
        with mock.patch.object(config, "INTERNET_CHECK", []), mock.patch.object(health.socket, "create_connection", side_effect=AssertionError):
            self.assertIsNone(health.internet())


if __name__ == "__main__":
    unittest.main()
