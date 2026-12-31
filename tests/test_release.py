"""Which names a release tag gives the images."""
import os
import subprocess
import unittest

from tests import ROOT
import config


class ReleaseTags(unittest.TestCase):
    """scripts/release-tags.sh."""

    def run_script(self, tag):
        """(exit code, {name: value})."""
        r = subprocess.run(["bash", os.path.join(ROOT, "scripts", "release-tags.sh"), tag, "Owner/GiggleScope"], capture_output=True, text=True)
        return r.returncode, dict(line.split("=", 1) for line in r.stdout.splitlines())

    def test_current_version_can_be_released(self):
        code, out = self.run_script("v" + config.VERSION)
        self.assertEqual((code, out["version"], out["image"]), (0, config.VERSION, "ghcr.io/owner/gigglescope"))
        self.assertEqual("latest" in out["names"].split(), out["prerelease"] == "false")

    def test_other_tags_are_refused(self):
        for tag in ("v9.9.9", config.VERSION, "v1", "vlatest", f"v{config.VERSION}-dev.1", f"v{config.VERSION};id", ""):
            self.assertNotEqual(self.run_script(tag)[0], 0, tag)

    def test_only_a_plain_version_moves_latest(self):
        with open(os.path.join(ROOT, "scripts", "release-tags.sh")) as f:
            script = f.read()
        body = script[script.index("case $version"):script.index("esac") + 4] + '\necho "$names $prerelease"'
        for version, want in (("1.2.3", "1.2.3 latest false"), ("1.2.3-dev.4", "1.2.3-dev.4 dev true"), ("1.2.3-rc.1", "1.2.3-rc.1 true"), ("0.1.0", "0.1.0 dev true"), ("0.10.2-rc.1", "0.10.2-rc.1 true"), ("10.0.0", "10.0.0 latest false")):
            r = subprocess.run(["bash", "-c", body], env={**os.environ, "version": version}, capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), want)
