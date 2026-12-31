"""Graphics cards of Intel and AMD, with files as the drivers of the kernel write them."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import graphics

NAMES = """# comment
1002  Advanced Micro Devices, Inc. [AMD/ATI]
\t73bf  Navi 21 [Radeon RX 6800/6800 XT / 6900 XT]
\t\t1002 0e3a  Radeon RX 6900 XT
\t1681  Rembrandt [Radeon 680M]
8086  Intel Corporation
\t3e92  CoffeeLake-S GT2 [UHD Graphics 630]
\t56a0  DG2 [Arc A770]
"""


class Server(unittest.TestCase):
    """A server made of files."""
    def setUp(self):
        """Creates empty folders."""
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        os.makedirs(self.dir + "/proc")
        os.makedirs(self.dir + "/drm")
        self.write("pci.ids", NAMES)
        self.cards = 0

    def write(self, path, text):
        """Writes a file with its folders."""
        os.makedirs(os.path.dirname(f"{self.dir}/{path}"), exist_ok=True)
        with open(f"{self.dir}/{path}", "w") as f:
            f.write(str(text))

    def card(self, pci, driver, vendor, device, **files):
        """Adds a card. Two underscores in the name of a file stand for a slash."""
        for name, text in {"vendor": "0x" + vendor, "device": "0x" + device, **files}.items():
            self.write(f"pci/{pci}/{name.replace('__', '/')}", text)
        os.makedirs(f"{self.dir}/drivers/{driver}", exist_ok=True)
        os.symlink(f"{self.dir}/drivers/{driver}", f"{self.dir}/pci/{pci}/driver")
        os.makedirs(f"{self.dir}/drm/card{self.cards}")
        os.makedirs(f"{self.dir}/drm/card{self.cards}-DP-1")
        os.symlink(f"{self.dir}/pci/{pci}", f"{self.dir}/drm/card{self.cards}/device")
        self.cards += 1

    def client(self, pid, fd, pci, driver, client, *lines, target="/dev/dri/renderD128"):
        """A process with an open graphics device."""
        self.write(f"proc/{pid}/fdinfo/{fd}", "\n".join(["pos:\t0", "flags:\t02100002", f"drm-driver:\t{driver}", f"drm-client-id:\t{client}", f"drm-pdev:\t{pci}", *lines]) + "\n")
        os.makedirs(f"{self.dir}/proc/{pid}/fd", exist_ok=True)
        if not os.path.lexists(f"{self.dir}/proc/{pid}/fd/{fd}"):
            os.symlink(target, f"{self.dir}/proc/{pid}/fd/{fd}")

    def kernel(self):
        """The reader for this server."""
        return graphics.Kernel(self.dir + "/proc", self.dir + "/drm", self.dir + "/pci.ids")


class Intel(Server):
    """The drivers i915 and xe."""
    PCI = "0000:00:02.0"

    def test_integrated(self):
        """One kind of video, usage from the time the engines were busy, memory from the main memory."""
        self.card(self.PCI, "i915", "8086", "3e92")
        lines = lambda render, video: (f"drm-engine-render:\t{render} ns", "drm-engine-copy:\t99 ns", f"drm-engine-video:\t{video} ns", "drm-engine-capacity-video:\t2",
                                       "drm-total-system0:\t90 MiB", "drm-resident-system0:\t51200 KiB", "drm-resident-stolen-system0:\t7 MiB")
        self.client(7, 5, self.PCI, "i915", 3, *lines(0, 0))
        k = self.kernel()
        self.assertEqual(k.read(100)[0][0]["name"], "Intel UHD Graphics 630")
        self.client(7, 5, self.PCI, "i915", 3, *lines(500_000_000, 2_000_000_000))
        (card,), procs = k.read(102)
        self.assertEqual(procs, {self.PCI: {7: {"sm": 25.0, "enc": 0, "dec": 0, "vid": 50.0, "mem": 50.0}}})
        self.assertEqual((card["video"], card["util"], card["vid"], card["mem"], card["mem_total"], card["temp"], card["power"], card["old"]), (True, 25.0, 50.0, 50.0, None, None, None, False))

    def test_xe(self):
        """xe counts in its own clock. Its card has memory, and the power comes from an energy meter."""
        self.card(self.PCI, "xe", "8086", "56a0", hwmon__hwmon3__energy1_input=1_000_000, hwmon__hwmon3__temp2_input=48_000)
        self.client(9, 4, self.PCI, "xe", 1, "drm-cycles-rcs:\t0", "drm-total-cycles-rcs:\t1000", "drm-cycles-vcs:\t100", "drm-total-cycles-vcs:\t1000", "drm-engine-capacity-vcs:\t2")
        k = self.kernel()
        self.assertIsNone(k.read(100)[0][0]["power"])
        self.client(9, 4, self.PCI, "xe", 1, "drm-cycles-rcs:\t100", "drm-total-cycles-rcs:\t2000", "drm-cycles-vcs:\t1100", "drm-total-cycles-vcs:\t2000", "drm-engine-capacity-vcs:\t2",
                    "drm-resident-vram0:\t2 MiB", "drm-resident-gtt:\t192 KiB")
        self.write(f"pci/{self.PCI}/hwmon/hwmon3/energy1_input", 61_000_000)
        (card,), procs = k.read(102)
        self.assertEqual(procs[self.PCI][9], {"sm": 10.0, "enc": 0, "dec": 0, "vid": 50.0, "mem": 2.0})
        self.assertEqual((card["name"], card["temp"], card["power"]), ("Intel Arc A770", 48, 30.0))

    def test_old_kernel(self):
        """Without counters the page says why, unless the distribution brought them to its older kernel."""
        self.card(self.PCI, "i915", "8086", "3e92")
        with mock.patch.object(os, "uname", lambda: mock.Mock(release="5.14.0-503.el9.x86_64")):
            k = self.kernel()
        self.assertTrue(k.read(100)[0][0]["old"])
        self.client(7, 5, self.PCI, "i915", 3, "drm-engine-render:\t5 ns")
        self.assertFalse(k.read(102)[0][0]["old"])


class Amd(Server):
    """The driver amdgpu."""
    PCI = "0000:03:00.0"
    MIB = 1048576

    def test_card(self):
        """The driver tells the usage, memory, temperature and power of the whole card."""
        self.card(self.PCI, "amdgpu", "1002", "73bf", gpu_busy_percent=42, mem_info_vram_total=16384 * self.MIB, mem_info_vram_used=2048 * self.MIB, mem_info_gtt_used=64 * self.MIB,
                  hwmon__hwmon1__temp1_input=51_000, hwmon__hwmon1__power1_average=87_000_000, power__runtime_status="active")
        self.client(7, 5, self.PCI, "amdgpu", 3, "drm-memory-vram:\t1024 KiB", "drm-memory-gtt: \t1024 KiB")   # an engine without work is missing
        k = self.kernel()
        k.read(100)
        self.client(7, 5, self.PCI, "amdgpu", 3, "drm-memory-vram:\t1024 KiB", "drm-memory-gtt: \t1024 KiB", "drm-engine-enc:\t10 ns")
        k.read(102)
        self.client(7, 5, self.PCI, "amdgpu", 3, "drm-memory-vram:\t1024 KiB", "drm-memory-gtt: \t1024 KiB", "drm-engine-enc:\t1000000010 ns", "drm-engine-dec:\t5 ns")
        (card,), procs = k.read(104)
        self.assertEqual(procs[self.PCI][7], {"sm": 0, "enc": 50.0, "dec": 0, "vid": 0, "mem": 2.0})
        self.assertEqual({k: card[k] for k in ("name", "util", "enc", "mem", "mem_total", "shared", "temp", "power", "video")},
                         {"name": "AMD Radeon RX 6800/6800 XT / 6900 XT", "util": 42, "enc": 50.0, "mem": 2048, "mem_total": 16384, "shared": 64, "temp": 51, "power": 87.0, "video": False})

    def test_one_engine_for_video(self):
        """New cards count decoding as encoding, so it is called video."""
        self.card(self.PCI, "amdgpu", "1002", "1681", ip_discovery__die__0__UVD__0__major=4)
        self.client(7, 5, self.PCI, "amdgpu", 3, "drm-engine-enc:\t0 ns")
        k = self.kernel()
        k.read(100)
        self.client(7, 5, self.PCI, "amdgpu", 3, "drm-engine-enc:\t1000000000 ns")
        (card,), procs = k.read(102)
        self.assertEqual((card["video"], card["vid"], card["enc"], procs[self.PCI][7]["vid"]), (True, 50.0, 0, 50.0))

    def test_asleep(self):
        """A card that sleeps is not woken up."""
        self.card(self.PCI, "amdgpu", "1002", "73bf", power__runtime_status="suspended\n", gpu_busy_percent=42)
        self.assertEqual(self.kernel().read(100)[0][0]["util"], 0)


class Clients(Server):
    """Which processes use a card."""
    PCI = "0000:00:02.0"

    def test_shared_device(self):
        """A device that a process shares with its children counts once, two devices of one process add up."""
        self.card(self.PCI, "i915", "8086", "3e92")
        def busy(ns):
            """Everybody was busy that long."""
            self.client(7, 5, self.PCI, "i915", 3, f"drm-engine-render:\t{ns} ns")
            self.client(8, 5, self.PCI, "i915", 3, f"drm-engine-render:\t{ns} ns")
            self.client(7, 6, self.PCI, "i915", 4, f"drm-engine-render:\t{ns} ns")
        busy(0)
        k = self.kernel()
        k.read(100)
        busy(200_000_000)
        self.assertEqual({p: u["sm"] for p, u in k.read(102)[1][self.PCI].items()}, {7: 20.0})

    def test_found_later(self):
        """New processes appear at once, others at the next look through all files. Counters that fall back count as zero."""
        self.card(self.PCI, "i915", "8086", "3e92")
        self.write("proc/7/comm", "server")
        k = self.kernel()
        k.read(100)
        self.client(9, 3, self.PCI, "i915", 1, "drm-engine-render:\t500 ns", target="/renderD128")   # seen from outside its container
        self.client(7, 3, self.PCI, "i915", 2, "drm-engine-render:\t500 ns")
        self.assertEqual(set(k.read(102)[1][self.PCI]), {9})
        self.client(9, 3, self.PCI, "i915", 1, "drm-engine-render:\t400 ns")
        self.assertEqual({p: u["sm"] for p, u in k.read(111)[1][self.PCI].items()}, {7: 0, 9: 0})

    def test_other_files(self):
        """Other drivers and files are left alone."""
        self.card(self.PCI, "nouveau", "10de", "1b80")
        self.assertEqual((self.kernel().cards, self.kernel().read(100)), ({}, ([], {})))
        for text in ("", "pos:\t0\n", "drm-driver:\tnvidia-drm\ndrm-client-id:\t4\n"):
            self.assertIsNone(graphics.counters(text))
        self.assertEqual(graphics.cards("/does/not/exist"), [])


class Together(Server):
    """Several cards in one server."""

    def graphics(self):
        """One card of NVIDIA and one of Intel, a process uses both."""
        g = graphics.Graphics(False)
        for line in ("0, 5, 80, 20, 500, 8192, 60, 40.5, 2, NVIDIA GeForce GTX 1070", "1, 1, 0, 0, 10, 8192, 40, [N/A], 0, NVIDIA T400", "broken"):
            g.nvidia.card(line)
        g.nvidia.procs = {"nvidia0": {7: {"sm": 5, "enc": 80, "dec": 20, "vid": 0, "mem": 500}}}
        g.kernel = mock.Mock(read=lambda: ([{"id": "0000:00:02.0", "util": 90, "enc": 0, "dec": 0, "vid": 0}], {"0000:00:02.0": {7: {"sm": 90, "enc": 0, "dec": 0, "vid": 0, "mem": 20}}}))
        return g

    def test_cards(self):
        """All are there, the busiest one is on the overview, and a process has its part per card."""
        g = self.graphics()
        cards, procs = g.read()
        self.assertEqual([c["id"] for c in cards], ["nvidia0", "nvidia1", "0000:00:02.0"])
        self.assertEqual((g.busiest()["id"], cards[1]["power"]), ("0000:00:02.0", 0))
        self.assertEqual((procs[7]["sm"], procs[7]["enc"], procs[7]["mem"], procs[7]["cards"]["nvidia0"]["enc"], set(procs[7]["cards"])), (95, 80, 520, 80, {"nvidia0", "0000:00:02.0"}))
        group = graphics.add(graphics.add(None, procs[7]), procs[7])
        self.assertEqual((group["enc"], group["cards"]["nvidia0"]["enc"]), (160, 160))
        self.assertEqual(procs[7]["cards"]["nvidia0"]["enc"], 80)

    def test_one_card(self):
        """With one card there is nothing to split, without any everything is empty."""
        g = self.graphics()
        g.kernel = None
        del g.nvidia.now["nvidia1"]
        self.assertNotIn("cards", g.read()[1][7])
        g = graphics.Graphics(False)
        self.assertEqual((g.read(), g.busiest()), (([], {}), {}))


if __name__ == "__main__":
    unittest.main()
