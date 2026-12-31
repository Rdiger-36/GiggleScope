"""Programs GiggleScope reads from: every one has its own format, the page sees only one."""
import json
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import access
import attacks
import backups
import host
import storage
import updates
import visits


def put(root, files):
    """Writes {path: content} below a folder."""
    for path, text in files.items():
        full = root + path
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)


class Folder(unittest.TestCase):
    """A test with a file system of its own."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name


class Proxies(unittest.TestCase):
    """A request looks the same no matter which proxy logged it."""
    TAIL = 200, 512, "https://a.example.com/x", "Browser 1.0"

    def check(self, line, user="", host="a.example.com"):
        """Compares the parsed line with the expected request."""
        self.assertEqual(access.request(line), ("192.0.2.7", user, *self.TAIL, host))

    def test_combined(self):
        line = '192.0.2.7 - anna [04/Jan/2026:01:24:01 +0100] "GET / HTTP/2.0" 200 512 "https://a.example.com/x" "Browser 1.0"'
        self.check(line, "anna", None)
        self.check(line + " site=a.example.com", "anna")
        self.check(line + ' 17 "web@docker" "http://192.0.2.9:80" 3ms', "anna", None)   # Traefik adds more
        self.assertEqual(access.when(line), 1767486241 * 10**9)

    def test_traefik(self):
        self.check(json.dumps({"ClientHost": "192.0.2.7", "ClientUsername": "-", "DownstreamStatus": 200, "DownstreamContentSize": 512, "RequestHost": "a.example.com",
                               "request_User-Agent": "Browser 1.0", "request_Referer": "https://a.example.com/x", "time": "2026-01-04T00:24:01Z"}), "-")

    def test_caddy(self):
        line = json.dumps({"ts": 1767486241.5, "request": {"remote_ip": "192.0.2.1", "client_ip": "192.0.2.7", "host": "a.example.com:443",
                           "headers": {"User-Agent": ["Browser 1.0"], "Referer": ["https://a.example.com/x"]}}, "user_id": "", "status": 200, "size": 512})
        self.check(line)
        self.assertEqual(access.when(line), 1767486241500000000)

    def test_nginx_proxy_manager(self):
        self.check('[04/Jan/2026:01:24:01 +0100] - 200 200 - GET https a.example.com "/" [Client 192.0.2.7] [Length 512] [Gzip -] [Sent-to 192.0.2.9] "Browser 1.0" "https://a.example.com/x"')

    def test_anything_else_is_ignored(self):
        for line in ("", "starting", "{", "[]", "{}", '{"request": 1, "status": 200}', '{"DownstreamStatus": null, "ClientHost": "x"}'):
            self.assertIsNone(access.request(line), line)


class Logins(unittest.TestCase):
    """Sign-ins of different login services."""

    def test_authelia(self):
        self.assertEqual(access.login('level=error msg="Unsuccessful 1FA authentication attempt by user \'anna\'" method=POST path=/api/firstfactor remote_ip=192.0.2.7'),
                         ("login", "anna", "192.0.2.7", "password", False, "Authelia"))

    def test_authentik(self):
        good = {"event": "Created Event", "action": "login", "client_ip": "192.0.2.7", "user": {"username": "anna"}, "context": {}}
        self.assertEqual(access.login(json.dumps(good)), ("login", "anna", "192.0.2.7", "sign-in", True, "authentik"))
        self.assertEqual(access.login(json.dumps({**good, "action": "login_failed", "user": {"username": "AnonymousUser"}, "context": {"username": "bert"}}))[1:5:3], ("bert", False))
        self.assertIsNone(access.login(json.dumps({**good, "action": "logout"})))

    def test_keycloak(self):
        for q in ("", '"'):
            line = f'WARN [org.keycloak.events] (executor-thread-1) type={q}LOGIN_ERROR{q}, realmId={q}1{q}, userId={q}null{q}, ipAddress={q}192.0.2.7{q}, error={q}user_not_found{q}, username={q}anna{q}'
            self.assertEqual(access.login(line), ("login", "anna", "192.0.2.7", "sign-in", False, "Keycloak"))

    def test_ssh(self):
        self.assertEqual(visits.ssh_event("Accepted publickey for anna from 192.0.2.7 port 50000 ssh2: ED25519 SHA256:x"), ("anna", "192.0.2.7", "SSH: key", 1))
        self.assertEqual(visits.ssh_event("Failed password for bert from 192.0.2.7 port 50000 ssh2")[::3], ("bert", 0))
        self.assertIsNone(visits.ssh_event("Failed password for invalid user bert from 192.0.2.7 port 50000 ssh2"))   # already counted as "Invalid user"


class Sites(Folder):
    """Websites from the configuration of the proxy."""

    def test_folders_of_bunkerweb_come_first(self):
        put(self.root, {"/etc/nginx/a.example.com/server.conf": "", "/etc/nginx/conf.d/x.conf": "server_name b.example.com;"})
        self.assertEqual(access.sites(self.root, "example.com"), {"a.example.com"})

    def test_configuration_files(self):
        put(self.root, {"/etc/nginx/conf.d/x.conf": "server {\n  server_name a.example.com *.example.com b.example.org;\n}",
                        "/config/caddy/autosave.json": '{"match":[{"host":["c.example.com"]}]}'})
        labels = {"traefik.http.routers.web.rule": "Host(`d.example.com`) && PathPrefix(`/x`)", "traefik.enable": "true"}
        self.assertEqual(access.sites(self.root, "example.com", access.rule_hosts(labels)), {"a.example.com", "c.example.com", "d.example.com"})


class Stores(Folder):
    """Btrfs and software RAID from sysfs."""

    def setUp(self):
        super().setUp()
        for target, value in (("SYS", self.root + "/sys"), ("ROOT", self.root)):
            p = mock.patch.object(storage, target, value)
            p.start()
            self.addCleanup(p.stop)

    def test_btrfs(self):
        base = "/sys/fs/btrfs/11111111-2222-3333-4444-555555555555"
        stats = "write_errs 0\nread_errs 2\nflush_errs 0\ncorruption_errs 1\ngeneration_errs 0\n"
        put(self.root, {base + "/label": "data\n", base + "/devices/sda1/x": "", base + "/devices/sdb1/x": "", base + "/devinfo/1/missing": "0", base + "/devinfo/1/error_stats": stats,
                        base + "/devinfo/2/missing": "1", "/var/lib/btrfs/scrub.status.11111111-2222-3333-4444-555555555555":
                        "scrub status:1\nid:1|corrected_errors:3|uncorrectable_errors:0|super_errors:0|t_start:1000|duration:50|canceled:0|finished:1\n"})
        (pool,), _ = storage.btrfs()
        self.assertEqual((pool["name"], pool["state"], pool["devs"][0]["err"], pool["devs"][1]["state"]), ("data", "DEGRADED", [2, 0, 1], "UNAVAIL"))
        self.assertEqual((pool["scrub"]["t"], pool["scrub"]["repaired"], pool["scrub"]["errors"]), (1050, "3 errors", 0))

    def test_unfinished_scrub_does_not_count(self):
        self.assertIsNone(storage.parse_scrub("scrub status:1\nid:1|t_start:1000|duration:50|finished:0\n"))

    def test_mounts(self):
        self.assertEqual(storage.btrfs_mounts("36 1 0:32 /@home /my\\040home rw - btrfs /dev/sda1 rw\n37 1 8:1 / /x rw - ext4 /dev/sdb1 rw"), {"/dev/sda1": ["/my home"]})

    def test_snapper(self):
        put(self.root, {"/m/.snapshots/1/info.xml": "<date>2026-01-04 00:00:00</date><cleanup>timeline</cleanup>", "/m/.snapshots/2/info.xml": "<date>2026-01-05 00:00:00</date>"})
        self.assertEqual(storage.snapper(self.root + "/m"), (1767484800, 2))

    def test_mdraid(self):
        put(self.root, {"/sys/block/md0/size": "2048", "/sys/block/md0/md/array_state": "clean", "/sys/block/md0/md/level": "raid1", "/sys/block/md0/md/degraded": "1",
                        "/sys/block/md0/md/sync_action": "recover", "/sys/block/md0/md/sync_completed": "50 / 200", "/sys/block/md0/md/dev-sda1/state": "in_sync",
                        "/sys/block/md0/md/dev-sdb1/state": "faulty", "/sys/block/md1/md/array_state": "inactive"})
        (raid,), _ = storage.mdraid()
        self.assertEqual((raid["state"], raid["size"], raid["scan"], [d["state"] for d in raid["devs"]]), ("DEGRADED", 1048576, "recovery running, 25 %", ["ONLINE", "FAULTED"]))


class Repositories(Folder):
    """The program behind a backup is told from its files."""

    def test_kinds(self):
        with mock.patch.object(backups, "ROOT", self.root):
            for name, files in {"restic": ("config", "keys/k", "snapshots/new"), "Borg": ("config", "README", "data/0/1", "index.7"), "Kopia": ("kopia.repository.f", "n01"),
                                "Duplicati": ("duplicati-1.dlist.zip.aes",), "Proxmox Backup": (".chunks/x", "vm/100/2026-01-04T00:00:00Z/x"), "Folder": ("daily.0/x",)}.items():
                put(self.root, {f"/{name}/{f}": "" for f in files})
                kind, t = backups.look("/" + name)
                self.assertEqual(kind, name)
                self.assertLess(abs(time.time() - t), 60)
            self.assertEqual(backups.look("/missing"), ("Folder", None))

    def test_jobs(self):
        self.assertTrue(all(backups.JOB.match(n) for n in ("borgmatic", "restic-backup", "resticprofile-backup@profile", "btrbk")))
        self.assertFalse(any(backups.JOB.match(n) for n in ("resticky", "logrotate", "cyborg")))


class Fail2ban(Folder):
    """Bans from the database of Fail2ban."""

    def test_database(self):
        path, now = self.root + "/f.db", 2_000_000
        db = sqlite3.connect(path)
        db.executescript("CREATE TABLE bans(jail TEXT, ip TEXT, timeofban INTEGER, bantime INTEGER, bancount INTEGER, data JSON);"
                         "CREATE TABLE bips(ip TEXT, jail TEXT, timeofban INTEGER, bantime INTEGER, bancount INTEGER, data JSON);")
        data = json.dumps({"matches": ["Failed password\u202e", ["a", "b", "c"]], "failures": 5})
        db.execute("INSERT INTO bans VALUES('sshd', '1.1.1.1', ?, 600, 1, ?)", (now - 60, data))
        db.executemany("INSERT INTO bips VALUES(?, 'sshd', ?, ?, 1, '{}')", [("1.1.1.1", now - 60, 600), ("8.8.8.8", now - 900, 600), ("fd00::5", now - 900, -1)])
        db.commit()
        db.close()
        r = attacks.fail2ban(now, path)
        self.assertEqual(({b["ip"] for b in r["bans"]}, r["own_net"], r["hour"], r["shared"]), ({"1.1.1.1", "fd00::5"}, ["fd00::5"], 1, None))
        self.assertEqual((r["last"][0]["what"], r["last"][0]["hits"], r["last"][0]["reqs"][1]["path"], r["last"][0]["until"]), ("sshd", 5, "abc", now + 540))


class Distributions(Folder):
    """Paths, kernels and packages outside Debian."""

    def test_report(self):
        r = updates.parse_report("# security yes\nb\t1\t2\t0\na\t1\t2\t1\nbroken\n")
        self.assertEqual(([p["name"] for p in r["list"]], r["sec_known"]), (["a", "b"], True))
        self.assertFalse(updates.parse_report("# security no\nb\t1\t2\t-\n")["sec_known"])

    def test_red_hat_kernel(self):
        put(self.root, {"/boot/vmlinuz-6.1.9-100.fc40.x86_64": "", "/boot/vmlinuz-6.1.10-100.fc40.x86_64": "", "/boot/vmlinuz-0-rescue-abc": ""})
        k = updates.kernel("6.1.9-100.fc40.x86_64", self.root)
        self.assertEqual((k["newest"], bool(k["reboot"])), ("6.1.10-100.fc40.x86_64", True))

    def test_arch_removes_the_running_kernel(self):
        put(self.root, {"/usr/lib/modules/6.1.10-arch1-1/vmlinuz": "", "/usr/lib/modules/6.0.1-1-lts/vmlinuz": ""})
        self.assertTrue(updates.kernel("6.1.9-arch1-1", self.root)["reboot"])
        self.assertFalse(updates.kernel("6.1.10-arch1-1", self.root)["reboot"])

    def test_journal_in_memory(self):
        os.makedirs(self.root + "/var/log/journal/1")
        put(self.root, {"/run/log/journal/1/system.journal": ""})
        with mock.patch.object(host, "ROOT", self.root):
            self.assertEqual(host.journal(), self.root + "/run/log/journal")

    def test_cron_unit(self):
        with mock.patch.object(host, "ROOT", self.root):
            self.assertEqual(host.cron_unit(), "cron.service")
            put(self.root, {"/usr/lib/systemd/system/crond.service": ""})
            self.assertEqual(host.cron_unit(), "crond.service")
