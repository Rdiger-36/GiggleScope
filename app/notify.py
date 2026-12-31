"""Sends messages. Every channel whose settings are complete is used, several at the same time.

Gotify, ntfy, Telegram, e-mail and Apprise have settings of their own. WEBHOOK_URL takes Discord, Slack, Mattermost and
anything else that accepts JSON. Apprise passes messages on to more than a hundred further services.
"""
import json
import smtplib
import ssl
import urllib.parse
import urllib.request
from email.message import EmailMessage

import config

LINK = config.PUBLIC_URL and config.PUBLIC_URL + "/#health"
CHAT = ("discord.com", "discordapp.com")   # these want "content", Slack and those modelled on it want "text"
secret = config.secret


def post(url, data, **headers):
    """Sends JSON. The answer is of no interest as long as it is no error."""
    headers = {"Content-Type": "application/json", "User-Agent": "GiggleScope", **{k.replace("_", "-"): v for k, v in headers.items()}}
    with urllib.request.urlopen(urllib.request.Request(url, json.dumps(data).encode(), headers), timeout=10) as r:
        r.read()


def gotify(title, text, priority, url=None, token=None):
    """Gotify, with a link to the page."""
    extra = {"extras": {"client::notification": {"click": {"url": LINK}}}} if LINK else {}
    post((url or config.GOTIFY_URL) + "/message", {"title": title, "message": text, "priority": priority, **extra}, X_Gotify_Key=token or secret("GOTIFY_TOKEN"))


def ntfy(title, text, priority):
    """ntfy. The last part of the address is the topic, priorities go from 1 to 5."""
    base, _, topic = config.NTFY_URL.rpartition("/")
    auth = {"Authorization": "Bearer " + secret("NTFY_TOKEN")} if secret("NTFY_TOKEN") else {}
    post(base, {"topic": topic, "title": title, "message": text or title, "priority": 5 if priority >= 8 else 4 if priority >= 5 else 3, **({"click": LINK} if LINK else {})}, **auth)


def telegram(title, text, priority):
    """A bot in Telegram. Good news arrives without a sound."""
    post(f"https://api.telegram.org/bot{secret('TELEGRAM_TOKEN')}/sendMessage", {"chat_id": config.TELEGRAM_CHAT, "text": f"{title}\n{text}".strip(), "disable_notification": priority < 5})


def webhook(title, text, priority):
    """Discord, Slack, Mattermost or any address that takes JSON."""
    url = secret("WEBHOOK_URL")
    u, line = urllib.parse.urlsplit(url), f"{title}\n{text}".strip()
    if u.hostname in CHAT:
        # Names in a message must not call anybody
        return post(url, {"content": line[:2000], "allowed_mentions": {"parse": []}})
    if u.hostname == "hooks.slack.com" or u.path.startswith("/hooks/"):
        return post(url, {"text": line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")})
    post(url, {"title": title, "message": text, "priority": priority, "link": LINK})


def apprise(title, text, priority):
    """An Apprise API server, the address ends with /notify/ and the name of a configuration."""
    post(config.APPRISE_URL, {"title": title, "body": text or title, "type": "failure" if priority >= 8 else "warning" if priority >= 5 else "success"})


def mail(title, text, priority):
    """E-mail through an SMTP server, always encrypted: port 465 from the start, any other port through STARTTLS."""
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = " ".join(title.split()), config.MAIL_FROM, ", ".join(config.MAIL_TO)
    m.set_content(text + (f"\n\n{LINK}" if LINK else ""))
    host, _, port = config.SMTP_SERVER.partition(":")
    port, safe = int(port or 587), ssl.create_default_context()
    with smtplib.SMTP_SSL(host, port, timeout=15, context=safe) if port == 465 else smtplib.SMTP(host, port, timeout=15) as s:
        if port != 465:
            s.starttls(context=safe)
        if secret("SMTP_USER"):
            s.login(secret("SMTP_USER"), secret("SMTP_PASSWORD"))
        s.send_message(m)


# Name: (how to send, are the settings complete?)
CHANNELS = {
    "Gotify": (gotify, lambda: config.GOTIFY_URL and secret("GOTIFY_TOKEN")),
    "ntfy": (ntfy, lambda: config.NTFY_URL),
    "Telegram": (telegram, lambda: config.TELEGRAM_CHAT and secret("TELEGRAM_TOKEN")),
    "Webhook": (webhook, lambda: secret("WEBHOOK_URL")),
    "Apprise": (apprise, lambda: config.APPRISE_URL),
    "E-Mail": (mail, lambda: config.SMTP_SERVER and config.MAIL_FROM and config.MAIL_TO),
}


def channels():
    """Names of the channels that are set up."""
    return [name for name, (_, ready) in CHANNELS.items() if ready()]


def send(title, text, priority, only=None):
    """Sends through all channels, or only the named ones. Returns {channel: kind of failure}, empty if everything worked."""
    failed = {}
    for name in only or channels():
        try:
            CHANNELS[name][0](title, text, priority)
        except Exception as e:
            # Addresses may contain credentials, so only the kind of failure goes further
            code = getattr(e, "code", None)
            failed[name] = f"HTTP {code}" if code else type(e).__name__
    return failed
