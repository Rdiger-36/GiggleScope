"""Messages: every channel gets what it expects, and no failure reveals an address."""
import json
import os
import unittest
import urllib.error
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import config
import notify


class Channels(unittest.TestCase):
    """Sending without a network."""

    def sent(self, secrets, fail=None, **settings):
        """Sends one message. Returns ({address: content}, failures)."""
        out = {}

        def catch(request, timeout):
            """Notes the request instead of sending it."""
            if fail:
                raise fail
            out[request.full_url] = (json.loads(request.data), dict(request.header_items()))
            return mock.MagicMock()
        with mock.patch.dict(os.environ, secrets), mock.patch.multiple(config, **{"GOTIFY_URL": "", **settings}), mock.patch("urllib.request.urlopen", catch):
            failed = notify.send("Titel <@1>", "Text", 8)
        return out, failed

    def test_nothing_is_set_up(self):
        self.assertEqual(self.sent({}), ({}, {}))

    def test_ntfy_splits_the_topic_off(self):
        (body, head), = self.sent({"NTFY_TOKEN": "t"}, NTFY_URL="https://ntfy.example.com/server")[0].values()
        self.assertEqual((body["topic"], body["priority"], head["Authorization"]), ("server", 5, "Bearer t"))

    def test_webhook_formats(self):
        for url, key in (("https://discord.com/api/webhooks/1/x", "content"), ("https://hooks.slack.com/services/x", "text"),
                         ("https://chat.example.com/hooks/x", "text"), ("https://example.com/in", "message")):
            out, failed = self.sent({"WEBHOOK_URL": url})
            self.assertIn(key, out[url][0])
            self.assertEqual(failed, {})

    def test_discord_calls_nobody(self):
        (body, _), = self.sent({"WEBHOOK_URL": "https://discord.com/api/webhooks/1/x"})[0].values()
        self.assertEqual(body["allowed_mentions"], {"parse": []})

    def test_failure_names_channel_but_no_address(self):
        error = urllib.error.HTTPError("https://api.telegram.org/botSECRET/sendMessage", 401, "no", {}, None)
        self.assertEqual(self.sent({"TELEGRAM_TOKEN": "SECRET"}, error, TELEGRAM_CHAT="1")[1], {"Telegram": "HTTP 401"})

    def test_mail_is_always_encrypted(self):
        with mock.patch.multiple(config, SMTP_SERVER="mail.example.com", MAIL_FROM="a@example.com", MAIL_TO=["b@example.com"]), mock.patch("smtplib.SMTP") as smtp:
            self.assertEqual(notify.send("Zeile\nzwei", "Text", 5), {})
        s = smtp.return_value.__enter__.return_value
        self.assertEqual([c[0] for c in s.method_calls], ["starttls", "send_message"])
        self.assertEqual(s.send_message.call_args[0][0]["Subject"], "Zeile zwei")
