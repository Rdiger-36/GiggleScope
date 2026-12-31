"""File systems of the host: which are found, which are shown, and how full a ZFS pool really is."""
import os
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import config
import mounts

INFO = r"""25 1 253:0 / / rw,relatime shared:1 - ext4 /dev/mapper/root rw
26 25 259:2 / /boot rw - ext4 /dev/nvme0n1p2 rw
27 26 259:1 / /boot/efi rw - vfat /dev/nvme0n1p1 rw
28 25 0:5 / /proc rw - proc proc rw
29 25 0:50 / /srv/pool rw - zfs tank rw
30 29 0:51 / /srv/pool/media\040files rw - zfs tank/media rw
31 25 8:1 / /mnt/scratch rw - ext4 /dev/sdc1 rw
32 25 8:1 /folder /home/demo/folder rw - ext4 /dev/sdc1 rw
33 25 0:60 / /mnt/share rw - nfs4 192.0.2.10:/export rw
34 25 0:61 /@ /mnt/fast rw - btrfs /dev/sdd rw
35 25 0:61 /@home /mnt/fast/home rw - btrfs /dev/sdd rw
36 25 0:62 / /var/lib/docker/overlay2/x/merged rw - overlay overlay rw
37 25 0:63 / /var/lib/docker/zfs/graph/y rw - zfs tank/docker/y rw
38 25 0:64 / /mnt/all rw - fuse.mergerfs a:b rw
"""
GB = 10**9


def disk(used, free):
    """What statvfs answers for a file system."""
    return os.statvfs_result((1000, 1000, (used + free) // 1000, free // 1000, free // 1000, 0, 0, 0, 0, 255))


SIZES = {"/": disk(20 * GB, 80 * GB), "/srv/pool": disk(1 * GB, 400 * GB), "/srv/pool/media files": disk(590 * GB, 400 * GB)}


class Mounts(unittest.TestCase):
    """What the page shows without anybody setting it up."""

    def setUp(self):
        """A host with many kinds of file systems."""
        self.m = mounts.Mounts()
        self.m.found, self.m.read_at = mounts.parse(INFO), float("inf")
        p = mock.patch.object(mounts.os, "statvfs", lambda path: SIZES.get(path.removeprefix(mounts.ROOT), disk(GB, GB)))
        p.start()
        self.addCleanup(p.stop)

    def test_only_real_file_systems(self):
        self.assertEqual([m["path"] for m in self.m.found], ["/", "/boot", "/boot/efi", "/mnt/all", "/mnt/fast", "/mnt/fast/home", "/mnt/scratch", "/mnt/share", "/srv/pool", "/srv/pool/media files"])

    def test_one_per_pool_and_device(self):
        self.assertEqual(self.m.shown(), [["System", "/"], ["fast", "/mnt/fast"], ["scratch", "/mnt/scratch"], ["tank", "/srv/pool"]])
        self.assertEqual(mounts.choose([]), [["System", "/"]])

    def test_choice_wins(self):
        with mock.patch.object(config, "MOUNTS", [["Data", "/srv/pool"]]):
            self.assertEqual([(f["name"], f["path"]) for f in self.m.levels()], [("Data", "/srv/pool")])
            self.assertFalse(self.m.snapshot()["auto"])

    def test_a_pool_includes_its_datasets(self):
        self.assertEqual(self.m.level("/"), {"total": 100 * GB, "used": 20 * GB, "free": 80 * GB, "pct": 20.0})
        self.assertEqual((self.m.level("/srv/pool")["used"], self.m.level("/srv/pool")["pct"]), (591 * GB, 59.6))
        self.m.zfs = mounts.parse_zfs(f"tank\t{600 * GB}\t{GB}\t{9 * GB}\t{590 * GB}\t{400 * GB}\ntank/vm\t{5 * GB}\t{5 * GB}\t0\t0\t{400 * GB}\nbroken")
        self.assertEqual(self.m.level("/srv/pool"), {"total": 1000 * GB, "used": 600 * GB, "free": 400 * GB, "pct": 60.0})
        d = self.m.snapshot()
        self.assertEqual(next(m for m in d["mounts"] if m["path"] == "/srv/pool")["snaps"], 9 * GB)
        self.assertEqual([v["name"] for v in d["hidden"]], ["tank/vm"])

    def test_servers_are_offered_but_not_touched(self):
        share = next(m for m in self.m.snapshot()["mounts"] if m["remote"])
        self.assertEqual((share["path"], share["name"], "total" in share), ("/mnt/share", "", False))
