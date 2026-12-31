"""Where things are on the host. Distributions differ in paths, this module is the only one that knows them.

The host's file system is visible through pid: host.
"""
import glob
import os
import subprocess

ROOT = "/proc/1/root"
BIN = ("/usr/sbin", "/usr/bin", "/sbin", "/bin", "/usr/local/sbin", "/usr/local/bin")
LOADER = ("/lib64/ld-linux-x86-64.so.2", "/usr/lib64/ld-linux-x86-64.so.2", "/usr/lib/ld-linux-x86-64.so.2", "/lib/ld-linux-aarch64.so.1", "/usr/lib/ld-linux-aarch64.so.1")
# Debian and Ubuntu, then Red Hat and SUSE, then Arch
LIBS = ("/lib/*-linux-gnu", "/usr/lib/*-linux-gnu", "/lib64", "/usr/lib64", "/lib", "/usr/lib")


def find(*paths):
    """The first of the paths that exists on the host, as seen from the container. None if there is none."""
    return next((ROOT + p for p in paths if os.path.exists(ROOT + p)), None)


def program(name):
    """Path of a program on the host, None if it is missing."""
    return find(*(f"{d}/{name}" for d in BIN))


def run(name, *args):
    """Output of a program of the host, an error if it fails.

    It runs with the libraries of the host, so it always matches the host's kernel modules and the image needs no copy.
    """
    path, loader = program(name), find(*LOADER)
    if not path or not loader:
        raise FileNotFoundError(f"{name} is missing on the server")
    libs = ":".join(d for p in LIBS for d in sorted(glob.glob(ROOT + p)))
    r = subprocess.run([loader, "--library-path", libs, path, *args], capture_output=True, text=True, timeout=20)
    if r.returncode:
        raise OSError(r.stderr.strip()[:200])
    return r.stdout


def journal():
    """Folder of the systemd journal. Without the one in /var it lives in memory until the next restart."""
    # Some distributions create the folder in /var without using it
    return next((ROOT + d for d in ("/var/log/journal", "/run/log/journal") if glob.glob(f"{ROOT}{d}/*/*.journal")), ROOT + "/var/log/journal")


def cron_unit():
    """The systemd unit of cron: cron on Debian and SUSE, crond on Red Hat, cronie on Arch."""
    return next((u for u in ("cron.service", "crond.service", "cronie.service") if find(f"/usr/lib/systemd/system/{u}", f"/lib/systemd/system/{u}", f"/etc/systemd/system/{u}")), "cron.service")
