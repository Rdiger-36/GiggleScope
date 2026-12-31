"""The files for the installation: both ways lead to the same containers, and the setup script calculates correctly."""
import os
import re
import subprocess
import tempfile
import unittest

import yaml

from tests import ROOT

DOCKER = os.path.join(ROOT, "docker")


def read(name):
    """Text of a file in the folder docker."""
    with open(os.path.join(DOCKER, name), encoding="utf-8") as f:
        return f.read()


def parts(*names):
    """Services of several Compose files, every variable replaced by its default."""
    out = {}
    for name in names:
        text = re.sub(r"\$\{[A-Z_]+(?::[-?]([^}]*))?\}", lambda m: m[1] or "", read(name))
        for service, new in yaml.safe_load(text)["services"].items():
            old = out.setdefault(service, {})
            for k, v in new.items():
                old[k] = {**old.get(k, {}), **v} if isinstance(v, dict) else old.get(k, []) + v if isinstance(v, list) else v
    return out


def with_terminal():
    """The stack after somebody removed the comment signs in front of the terminal."""
    head, block = read("stack.yml").split("  # terminal:\n")
    block, tail = block.split("  # END\n")
    return yaml.safe_load(head + "  terminal:\n" + re.sub(r"^  # ", "  ", block, flags=re.M) + tail)


class Stack(unittest.TestCase):
    """stack.yml repeats the Compose files, a change must reach both."""

    def test_same_containers_as_compose(self):
        stack, compose = with_terminal()["services"], parts("compose.yml", "compose.docker.yml", "compose.terminal.yml")
        self.assertEqual(set(stack), set(compose))
        for name, want in compose.items():
            have = stack[name]
            for key in set(want) - {"env_file", "environment", "volumes", "depends_on"}:
                self.assertEqual(have[key], want[key], f"{name}: {key}")
            volumes = [v for v in want["volumes"] if not str(v).startswith("./")]
            self.assertCountEqual(map(str, have["volumes"]), map(str, volumes), name)
            if name != "gigglescope":
                self.assertEqual(set(have["environment"]), set(want["environment"]), name)

    def test_works_without_the_terminal(self):
        stack = yaml.safe_load(read("stack.yml"))
        self.assertEqual(set(stack["services"]), {"gigglescope", "docker-proxy"})
        named = {str(v).split(":")[0] for s in stack["services"].values() for v in s["volumes"] if not str(v).startswith("/")}
        self.assertLessEqual(named, set(stack["volumes"]))

    def test_optional_lines_match_their_parts(self):
        text = read("stack.yml")
        for name in ("compose.apt.yml", "compose.crowdsec.yml", "compose.nvidia.yml", "compose.selinux.yml", "compose.zfs.yml"):
            part = parts(name)["gigglescope"]
            for line in part.get("volumes", []) + part.get("devices", []) + part.get("security_opt", []):
                self.assertRegex(text, rf"# +- {re.escape(line)}(\s|$)", name)


class Setup(unittest.TestCase):
    """Functions of setup.sh. Nothing is started."""

    def bash(self, code, cwd=None):
        """Runs code after loading the functions."""
        return subprocess.run(["bash", "-c", f'source "{DOCKER}/setup.sh"; set +e; {code}'], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()

    def test_podman(self):
        """Without Docker every command goes to Podman, also if Podman calls itself docker. Compose gets the files from .env."""
        with tempfile.TemporaryDirectory() as d:
            def program(name, text):
                """A command that prints something."""
                with open(os.path.join(d, name), "w") as f:
                    f.write("#!/bin/sh\n" + text + "\n")
                os.chmod(os.path.join(d, name), 0o755)
            with open(os.path.join(d, ".env"), "w") as f:
                f.write("COMPOSE_FILE=compose.yml:compose.podman.yml\n")
            run = 'PATH="$PWD:/usr/bin:/bin"; hash -r; choose_engine; echo $ENGINE; compose up'
            program("podman", 'echo "podman $* $COMPOSE_FILE $COMPOSE_PROJECT_NAME"')
            program("docker", 'echo "podman version 6"')
            self.assertEqual(self.bash(run, d), "podman\npodman compose up compose.yml:compose.podman.yml gigglescope")
            program("docker", 'echo "Docker $*"')
            self.assertEqual(self.bash(run, d), "docker\nDocker compose up")

    def test_overlapping_networks(self):
        for a, b, want in (("172.30.242.0/24", "172.30.0.0/16", 0), ("172.30.0.0/16", "172.30.242.0/24", 0), ("172.30.242.0/24", "172.30.243.0/24", 1), ("172.30.242.0/24", "0.0.0.0/0", 0)):
            self.assertEqual(self.bash(f"overlap {a} {b}; echo $?"), str(want), (a, b))

    def test_free_network(self):
        self.assertEqual(self.bash("free_net ''"), "172.30.242.0/24")
        self.assertEqual(self.bash("free_net $'172.30.242.0/24\\n172.17.0.0/16'"), "172.30.243.0/24")
        self.assertEqual(self.bash("free_net 172.30.0.0/16"), "172.29.242.0/24")

    def test_only_the_key_of_the_terminal_is_forgotten(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "authorized_keys")
            for before, after in (("ssh-ed25519 A me\n\nx B gigglescope-terminal\nx C gigglescope-dev-terminal\n", "ssh-ed25519 A me\n\nx C gigglescope-dev-terminal\n"), ("x B gigglescope-terminal\n", "")):
                with open(path, "w") as f:
                    f.write(before)
                self.bash("forget gigglescope-terminal authorized_keys", d)
                with open(path) as f:
                    self.assertEqual(f.read(), after)

    def test_env_keeps_everything_else(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, ".env"), "w") as f:
                f.write("# note\nPORT=1\n#TERMINAL_USER=\nTZ='Etc/UTC'\nCOMPOSE_FILE=compose.yml\n")
            self.bash(r"put PORT 2; put TERMINAL_USER 'a&b\1'; put NEW x; add_part compose.zfs.yml; add_part compose.zfs.yml", d)
            with open(os.path.join(d, ".env")) as f:
                self.assertEqual(f.read(), "# note\nPORT=2\nTERMINAL_USER=a&b\\1\nTZ='Etc/UTC'\nCOMPOSE_FILE=compose.yml:compose.zfs.yml\nNEW=x\n")
            self.assertEqual(self.bash("setting TZ", d), "Etc/UTC")
            self.assertEqual(os.stat(os.path.join(d, ".env")).st_mode & 0o777, 0o600)
