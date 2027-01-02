"""gigglescope.db: settings, services, accounts, sessions and the log of changes. Knows no other module.

Credentials are encrypted with AES-GCM. The key comes from SECRET_KEY or lies next to the database in secret.key.
Encryption protects copies of the database, not against somebody who can read the whole data folder.
"""
import hashlib
import os
import sqlite3
import threading
import time

import texts

FILE = "gigglescope.db"
# Every entry brings the database to the next version. Never change one that was released, append a new one
MIGRATIONS = ["""
CREATE TABLE settings (name TEXT PRIMARY KEY, value BLOB NOT NULL, secret INTEGER NOT NULL);
CREATE TABLE services (id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, url TEXT NOT NULL, container TEXT NOT NULL, secrets BLOB NOT NULL);
CREATE TABLE accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, way TEXT NOT NULL, name TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '', role TEXT NOT NULL,
                       password TEXT NOT NULL DEFAULT '', totp BLOB, step INTEGER NOT NULL DEFAULT 0, blocked INTEGER NOT NULL DEFAULT 0, seen REAL);
CREATE UNIQUE INDEX local_names ON accounts (name COLLATE NOCASE) WHERE way = 'local';
CREATE UNIQUE INDEX oidc_subjects ON accounts (subject) WHERE way = 'oidc';
CREATE TABLE recovery (account INTEGER NOT NULL REFERENCES accounts (id) ON DELETE CASCADE, hash TEXT NOT NULL);
CREATE TABLE sessions (hash TEXT PRIMARY KEY, account INTEGER NOT NULL REFERENCES accounts (id) ON DELETE CASCADE, mfa INTEGER NOT NULL,
                       created REAL NOT NULL, seen REAL NOT NULL, agent TEXT NOT NULL, ip TEXT NOT NULL);
CREATE TABLE changes (id INTEGER PRIMARY KEY, t REAL NOT NULL, who TEXT NOT NULL, what TEXT NOT NULL);
""", """
CREATE TABLE programs (id TEXT PRIMARY KEY, text TEXT NOT NULL);
""", """
UPDATE settings SET name = 'COLORS' WHERE name = 'TILE_COLORS';
"""]


class Vault:
    """Encrypts single values. What a value belongs to is part of the check, so nobody can swap two of them."""

    def __init__(self, folder, key=""):
        """Takes the given key or the one in the folder, which is created on first use."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        path = os.path.join(folder, "secret.key")
        if key:
            raw = hashlib.sha256(key.encode()).digest()
        else:
            try:
                with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                    f.write(os.urandom(32))
            except FileExistsError:
                pass
            with open(path, "rb") as f:
                raw = f.read()
        if len(raw) != 32:
            raise ValueError("secret.key is damaged")
        self.box = AESGCM(raw)

    def close(self, text, use):
        """Encrypts a text for one use."""
        nonce = os.urandom(12)
        return nonce + self.box.encrypt(nonce, text.encode(), use.encode())

    def open(self, data, use):
        """Decrypts a value, ValueError if key or use do not match."""
        from cryptography.exceptions import InvalidTag
        try:
            return self.box.decrypt(data[:12], data[12:], use.encode()).decode()
        except InvalidTag:
            raise ValueError("cannot be decrypted") from None


class Store:
    """The database. All access goes through run() and rows(), one at a time."""

    def __init__(self, folder, key=""):
        """Opens the database, creates it if needed and brings it up to date."""
        self.lock = threading.RLock()
        path = os.path.join(folder, FILE)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.vault = Vault(folder, key)
        self.migrate()

    def migrate(self):
        """Applies the missing migrations, each completely or not at all."""
        with self.lock:
            have = self.db.execute("PRAGMA user_version").fetchone()[0]
            if have > len(MIGRATIONS):
                raise RuntimeError("the database comes from a newer version of GiggleScope")
            for n, script in enumerate(MIGRATIONS[have:], have + 1):
                try:
                    self.db.executescript(f"BEGIN IMMEDIATE; {script} PRAGMA user_version={n}; COMMIT;")
                except sqlite3.Error:
                    if self.db.in_transaction:
                        self.db.rollback()
                    raise

    def run(self, sql, *args):
        """Executes one change and returns the cursor."""
        with self.lock, self.db:
            return self.db.execute(sql, args)

    def rows(self, sql, *args):
        """All rows of a query."""
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def row(self, sql, *args):
        """The first row of a query, None if there is none."""
        return next(iter(self.rows(sql, *args)), None)

    def settings(self):
        """{name: text} of all stored settings, credentials decrypted. What cannot be decrypted is reported and left out."""
        out = {}
        for r in self.rows("SELECT * FROM settings"):
            try:
                out[r["name"]] = self.vault.open(r["value"], "setting:" + r["name"]) if r["secret"] else r["value"]
            except ValueError:
                print(f"{r['name']} cannot be decrypted and has to be entered again.", flush=True)
        return out

    def save(self, values, secrets):
        """Stores several settings at once. None removes one, names in secrets are encrypted."""
        with self.lock, self.db:
            for name, v in values.items():
                if v is None:
                    self.db.execute("DELETE FROM settings WHERE name = ?", (name,))
                else:
                    self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?, ?)", (name, self.vault.close(v, "setting:" + name) if name in secrets else v, int(name in secrets)))

    def log(self, who, what):
        """Notes a change. Never pass a credential."""
        self.run("INSERT INTO changes (t, who, what) VALUES (?, ?, ?)", time.time(), who, texts.remember(what))
        self.run("DELETE FROM changes WHERE id <= (SELECT MAX(id) FROM changes) - 1000")
