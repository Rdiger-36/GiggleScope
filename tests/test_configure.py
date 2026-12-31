"""The setup menu must not damage an existing .env."""
import os
import tempfile
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import configure


class EnvFile(unittest.TestCase):
    """Reading and writing .env."""

    def test_round_trip_keeps_comments_and_special_characters(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(configure, "ENV", os.path.join(d, ".env")):
            with open(configure.ENV, "w") as f:
                f.write("# my note\nPORT=8420\nSITES='a.example.com'\n")
            vals = configure.load()
            vals["PIHOLE_PASSWORD"] = 'a$b"c\\d'
            configure.save(vals)
            with open(configure.ENV) as f:
                text = f.read()
            self.assertTrue(text.startswith("# my note\nPORT=8420\nSITES='a.example.com'\n"))
            self.assertEqual(configure.load(), vals)
            self.assertEqual(os.stat(configure.ENV).st_mode & 0o777, 0o600)
