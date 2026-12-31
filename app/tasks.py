"""Scheduled tasks: cron jobs and systemd timers with their last and next run. Only reads."""
import datetime as dt
import json
import os
import re
import subprocess
import threading
import time

import backups
import config
from collector import from_cron, mask, read
from host import ROOT, journal
from texts import Text

ENV = config.child_env(DBUS_SYSTEM_BUS_ADDRESS=f"unix:path={ROOT}/run/dbus/system_bus_socket", SYSTEMD_COLORS="0", SYSTEMD_IGNORE_CHROOT="1")
# Ids of the systemd messages for starting, finished and failed
STARTING, ENDED = "7d4958e842da4a758f6c1cdc7b36dcc5", ("7ad2d189f7e94e70a38c781354912448", "d9b373ed55a64feb8242e02dbe79a49c")
OWN = re.compile(r"/(opt|srv|home|root|mnt|media|usr/local)/|\$HOME|\b(?:docker|podman) exec\b")
DAYS = ["Sundays {0}", "Mondays {0}", "Tuesdays {0}", "Wednesdays {0}", "Thursdays {0}", "Fridays {0}", "Saturdays {0}"]
MACROS = {"@hourly": "0 * * * *", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@weekly": "0 0 * * 0",
          "@monthly": "0 0 1 * *", "@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *"}
NAMES = {n: str(i) for names in ("sun mon tue wed thu fri sat", "- jan feb mar apr may jun jul aug sep oct nov dec")
         for i, n in enumerate(names.split()) if n != "-"}


def field(text, lo, hi):
    """All values one field of a cron expression stands for."""
    res = set()
    for part in text.lower().split(","):
        rng, _, step = part.partition("/")
        if rng == "*":
            a, b = lo, hi
        else:
            a, _, b = rng.partition("-")
            a = int(NAMES.get(a, a))
            b = int(NAMES.get(b, b)) if b else (hi if step else a)
        res |= set(range(a, b + 1, int(step or 1)))
    return res


def next_run(expr, now=None):
    """Next time of a cron expression in local time, None if there is none within a year."""
    mi, ho, dom, mo, dow = expr.split()
    M, H, D, O = field(mi, 0, 59), field(ho, 0, 23), field(dom, 1, 31), field(mo, 1, 12)
    W = {d % 7 for d in field(dow, 0, 7)}
    start = dt.datetime.fromtimestamp(now or time.time()).replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
    for n in range(367):
        day = start.date() + dt.timedelta(days=n)
        in_dom, in_dow = day.day in D, day.isoweekday() % 7 in W
        # If day of month and day of week are both restricted, cron is satisfied by either
        ok = in_dom or in_dow if not dom.startswith("*") and not dow.startswith("*") else in_dom and in_dow
        if day.month not in O or not ok:
            continue
        for h in sorted(H):
            for m in sorted(M):
                t = dt.datetime.combine(day, dt.time(h, m))
                if t >= start:
                    return t.timestamp()
    return None


def describe(expr):
    """The schedule in words. Rare forms keep the expression."""
    mi, ho, dom, mo, dow = expr.split()
    if mo != "*":
        return expr
    if ho == dom == dow == "*":
        if mi == "*":
            return Text("every minute")
        if re.fullmatch(r"\*/\d+", mi):
            return Text("every {0} minutes", mi[2:])
        if re.fullmatch(r"[\d,]+", mi):
            return Text("every hour at {0}", ", ".join(f":{int(m):02d}" for m in mi.split(",")))
        return expr
    if not mi.isdigit():
        return expr
    if re.fullmatch(r"\*/\d+", ho) and dom == dow == "*":
        return Text("every {0} hours at :{1}", ho[2:], f"{int(mi):02d}") if int(mi) else Text("every {0} hours", ho[2:])
    if not re.fullmatch(r"[\d,]+", ho):
        return expr
    at = ", ".join(f"{int(h):02d}:{int(mi):02d}" for h in ho.split(","))
    if dom == dow == "*":
        return Text("daily {0}", at)
    if dom == "*" and dow.isdigit():
        return Text(DAYS[int(dow) % 7], at)
    if dow == "*" and dom.isdigit():
        return Text("monthly on day {0} at {1}", dom, at)
    return expr


def norm(cmd):
    """A command as cron logs it."""
    return " ".join(cmd.replace("\\%", "%").split())


def title(cmd, path):
    """The name of the script says more than the whole command line. In cron.d the file name helps otherwise."""
    m = re.search(r"(?:docker|podman) exec (?:-\S+ (?:[\w-]+ )?)*([\w.-]+) .*?([\w.-]+\.(?:php|sh|py))", cmd)
    if m:
        return f"{m[1]}: {m[2]}"
    m = re.search(r"run-parts .*?/etc/(cron\.\w+)", cmd)
    if m:
        return m[1]
    m = re.search(r"/([\w.-]+\.(?:sh|py|php|pl))\b", cmd)
    if m:
        return m[1]
    if "/cron.d/" in path:
        return path.rsplit("/", 1)[1]
    m = re.search(r"/([\w.-]+)(?=\s|$)", cmd)
    return m[1] if m else cmd.split()[0]


def pretty(cmd):
    """A command for display, credentials hidden."""
    # curl is often followed by keys in headers or addresses
    return re.sub(r"\bcurl\b.*", "curl …", mask(cmd))[:300]


def cron_jobs():
    """All entries of the crontabs. A comment "# Command: ..." above an entry becomes its description."""
    files = [("/etc/crontab", None)]
    for folder, user in (("/etc/cron.d", False), ("/var/spool/cron/crontabs", True), ("/var/spool/cron/tabs", True), ("/var/spool/cron", True)):
        try:
            names = sorted(e.name for e in os.scandir(ROOT + folder) if e.is_file())
        except OSError:
            names = []
        # cron skips files in cron.d whose name contains a dot
        files += [(f"{folder}/{n}", n if user else None) for n in names if user or re.fullmatch(r"[\w-]+", n)]
    jobs = []
    for path, owner in files:
        note = ""
        for line in read(ROOT + path).splitlines():
            line = line.strip()
            m = re.match(r"#\s*(?:Command|Befehl):\s*(.+)", line)
            if m:
                note = m[1]
            if not line or line[0] == "#" or re.match(r"[A-Za-z_]\w*\s*=", line):
                continue
            n = 1 if line[0] == "@" else 5
            parts = line.split(None, n + (0 if owner else 1))
            if len(parts) < n + (1 if owner else 2):
                continue
            expr, user, cmd = " ".join(parts[:n]), owner or parts[n], parts[-1]
            # These entries do nothing while systemd or anacron does the same work
            if "/run/systemd/system" in cmd or ("test -x /usr/sbin/anacron" in cmd and os.path.exists(ROOT + "/usr/sbin/anacron")):
                continue
            expr = MACROS.get(expr, expr)
            jobs.append({"id": f"{user} {norm(cmd)}", "kind": "cron", "name": title(cmd, path), "note": note, "user": user, "cmd": pretty(cmd),
                         "source": path, "expr": expr, "plan": Text("when the server starts") if expr == "@reboot" else describe(expr),
                         "own": bool(owner or OWN.search(cmd))})
            note = ""
    return jobs


def systemctl(*args):
    """Output of systemctl on the host."""
    r = subprocess.run(["systemctl", "--no-pager", *args], env=ENV, capture_output=True, text=True, timeout=10)
    if r.returncode:
        raise OSError(r.stderr.strip()[:200])
    return r.stdout


def show(units, props):
    """Properties of several systemd units."""
    out = {}
    for block in systemctl("show", "--timestamp=unix", "-p", "Id," + props, *units).split("\n\n"):
        d = dict(l.split("=", 1) for l in block.splitlines() if "=" in l)
        if d.get("Id"):
            out[d["Id"]] = d
    return out


def stamp(v):
    """A systemd timestamp in seconds, None if unset."""
    return int(v[1:]) if re.fullmatch(r"@\d+", v or "") and v != "@0" else None


def plan_of(calendar):
    """The schedule of a timer in words."""
    exprs = re.findall(r"OnCalendar=(.*?) ;", calendar)
    if not exprs:
        return Text("at intervals")
    e = exprs[0]
    m = re.fullmatch(r"(?:(\w{3}) )?\*-\*-(\*|01) (\d\d):(\d\d):\d\d", e)
    if m and len(exprs) == 1:
        day = {"Sun": 0, "Mon": 1, "Tue": 2, "Wed": 3, "Thu": 4, "Fri": 5, "Sat": 6}.get(m[1])
        return describe(f"{int(m[4])} {int(m[3])} {'*' if m[2] == '*' else 1} * {'*' if day is None else day}")
    return ", ".join(exprs)


def timers():
    """All systemd timers with the result of their service."""
    rows = [r for r in json.loads(systemctl("list-timers", "--all", "-o", "json")) if r.get("activates")]
    t = show([r["unit"] for r in rows], "FragmentPath,DropInPaths,TimersCalendar")
    s = show([r["activates"] for r in rows], "Description,ActiveState,Result,ExecMainStartTimestamp,ExecMainExitTimestamp,ExecMainStatus")
    res = []
    for r in rows:
        a, b = t.get(r["unit"], {}), s.get(r["activates"], {})
        start, end = stamp(b.get("ExecMainStartTimestamp")), stamp(b.get("ExecMainExitTimestamp"))
        running = b.get("ActiveState") in ("activating", "active", "deactivating") and bool(start) and not (end and end >= start)
        name = r["unit"].removesuffix(".timer")
        res.append({"id": r["unit"], "kind": "timer", "name": name, "note": b.get("Description", ""), "user": "", "cmd": r["activates"],
                    "source": a.get("FragmentPath", ""), "plan": plan_of(a.get("TimersCalendar", "")),
                    "own": a.get("FragmentPath", "").startswith("/etc/") or bool(a.get("DropInPaths")) or bool(backups.JOB.match(name)),
                    "next": (r.get("next") or 0) / 1e6 or None, "last": start or (r.get("last") or 0) / 1e6 or None,
                    "took": end - start if start and end and end >= start else None, "since": start if running else None,
                    "failed": b.get("Result", "success") not in ("success", "")})
    return res


class Tasks:
    """Combines schedules and actual runs."""
    def __init__(self, active=True):
        """Follows the journal and refreshes the schedules in the background."""
        self.jobs, self.timers, self.errors = [], [], {}
        self.runs, self.open = {}, {}   # last run per cron job, runs still open per session
        self.lock = threading.Lock()
        if not active:
            return
        threading.Thread(target=self._journal, daemon=True).start()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        """Reads crontabs and timers every 15 seconds."""
        while True:
            for key, fn in (("jobs", cron_jobs), ("timers", timers)):
                try:
                    setattr(self, key, fn())
                    self.errors.pop(key, None)
                except (OSError, ValueError, subprocess.SubprocessError) as e:
                    if key not in self.errors:
                        print(f"Tasks ({key}): {e}", flush=True)
                    self.errors[key] = True
            time.sleep(15)

    def _journal(self):
        """cron logs start and end of every run, systemd those of the services."""
        # With -f journalctl only covers the time since boot, so the first pass goes without it
        follow, since = [], "-32 days"
        while True:
            try:
                p = subprocess.Popen(["journalctl", "-D", journal(), *follow, "--since", since, "-o", "json",
                                      "--output-fields=MESSAGE,MESSAGE_ID,UNIT,_PID,_AUDIT_SESSION", *(f"SYSLOG_IDENTIFIER={n}" for n in ("CRON", "CROND", "crond", "cron")), "+", "_PID=1",
                                      *(f"MESSAGE_ID={m}" for m in (STARTING, *ENDED))],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                for line in p.stdout:
                    try:
                        self._event(json.loads(line))
                    except (ValueError, KeyError, TypeError):
                        pass
                p.wait()
            except OSError:
                pass
            if follow:
                time.sleep(30)
            follow, since = ["-f", "--no-tail"], "-1 hour"

    def _event(self, d):
        """Assigns a journal entry to a run."""
        t, msg, unit = int(d["__REALTIME_TIMESTAMP"]) / 1e6, d["MESSAGE"], d.get("UNIT")
        if unit:
            session, start, end = unit, d["MESSAGE_ID"] == STARTING, d["MESSAGE_ID"] in ENDED
            key = unit
        else:
            # cron reports start and end under different PIDs but within the same session
            m = re.match(r"\((\S+)\) CMD \((.*)\)$", msg, re.S)
            done = re.match(r"\((\S+)\) CMDEND \((.*)\)$", msg, re.S)   # cronie on Red Hat and Arch names the command again
            session, start, end = (d["__BOOT_ID"] if "__BOOT_ID" in d else d.get("_BOOT_ID"), d.get("_AUDIT_SESSION") or d["_PID"]), bool(m), "session closed" in msg
            key = m and f"{m[1]} {norm(m[2])}"
            if done:
                key = f"{done[1]} {norm(done[2])}"
                session, end = next((s for s, (k, _) in self.open.items() if k == key), None), True
        with self.lock:
            if start:
                old = self.runs.get(key, {})
                if t >= old.get("last", 0):
                    self.runs[key] = {"last": t, "took": old.get("took"), "pid": int(d["_PID"])}
                    self.open[session] = key, t
            elif end and session in self.open:
                key, begun = self.open.pop(session)
                if self.runs[key]["last"] == begun:
                    self.runs[key].update(took=t - begun, pid=None)

    def snapshot(self):
        """All tasks for the page, the next one on top."""
        now, res = time.time(), []
        with self.lock:
            runs = {k: dict(v) for k, v in self.runs.items()}
        for j in self.jobs:
            r = runs.get(j["id"], {})
            alive = r.get("pid") and from_cron(r["pid"])
            res.append({**{k: v for k, v in j.items() if k != "expr"}, "next": None if j["expr"][0] == "@" else next_run(j["expr"], now),
                        "last": r.get("last"), "took": r.get("took"), "since": r["last"] if alive else None, "failed": False})
        for t in self.timers:
            r = runs.get(t["cmd"], {})
            res.append({**t, "last": max(t["last"] or 0, r.get("last") or 0) or None, "took": t["took"] if t["took"] is not None else r.get("took")})
        return {"tasks": sorted(res, key=lambda x: (x["next"] is None, x["next"] or 0)), "tasks_error": sorted(self.errors)}
