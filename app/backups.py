"""Age of backup repositories, told from their files. No program, no password and nothing is opened."""
import glob
import os
import re

from host import ROOT
from texts import Text

# Program: (what makes the folder a repository, files that change with every backup)
KNOWN = [
    ("restic", ("config", "snapshots", "keys"), "snapshots/*"),
    ("Borg", ("config", "data", "README"), "index.*"),
    ("Kopia", ("kopia.repository*",), "[mnx]*"),
    ("Duplicati", ("duplicati-*.dlist.*",), "duplicati-*.dlist.*"),
    ("Proxmox Backup", (".chunks",), "*/*/*T*Z"),
]
# Any other folder, for example of rsnapshot, rsync or a dump: its newest entry counts
OTHER = "*"
JOB = re.compile(r"(?i)^(borg(matic)?|restic|autorestic|resticprofile|rustic|kopia|duplicity|duplicati|rsnapshot|btrbk|proxmox-backup-client)\b")


def look(folder):
    """(program, time of the latest change) of a repository. The time is None if there is nothing."""
    base = glob.escape(ROOT + folder.rstrip("/")) + "/"
    kind, pattern = next(((name, p) for name, need, p in KNOWN if all(glob.glob(base + n) for n in need)), (Text("Folder"), OTHER))
    times = []
    for path in glob.iglob(base + pattern):
        try:
            times.append(os.stat(path).st_mtime)
        except OSError:
            pass   # just being replaced
    return kind, max(times, default=None)
