"""Help from the command line when nobody gets in any more: docker exec -it gigglescope python3 manage.py"""
import getpass
import sys

import config
from accounts import Accounts, Refused
from store import Store
from texts import Text

HELP = """Usage: manage.py <command>
  accounts            lists all accounts
  admin NAME          creates an admin, or gives an existing local account a new password and makes it an admin again
  no-factor NAME      removes the second factor of a local account
  sign-out            ends all sessions
  settings            lists the names of stored settings
  unset NAME          removes a stored setting, the default applies again. LOGIN_WAYS brings all ways of signing in back
Settings apply after a restart of the container."""


def new_password():
    """Asks for a password twice."""
    p = getpass.getpass("New password: ")
    if p != getpass.getpass("Repeat: "):
        raise Refused("The passwords differ.")
    return p


def main(args):
    """Runs one command and returns the exit code."""
    store = Store(config.DATA_DIR, config.secret("SECRET_KEY"))
    accounts = Accounts(store, config.SESSION_HOURS)
    local = lambda name: store.row("SELECT * FROM accounts WHERE way = 'local' AND name = ? COLLATE NOCASE", name)
    match args:
        case ["accounts"]:
            for a in store.rows("SELECT * FROM accounts ORDER BY id"):
                print(a["name"], a["way"], a["role"], "second factor" if a["totp"] else "", "blocked" if a["blocked"] else "", sep="\t")
        case ["admin", name]:
            if a := local(name):
                accounts.set_password(a["id"], new_password())
                store.run("UPDATE accounts SET role = 'admin', blocked = 0 WHERE id = ?", a["id"])
            else:
                accounts.create(name, new_password(), "admin")
            store.log("manage.py", Text("Admin “{0}” set", name))
        case ["no-factor", name] if a := local(name):
            accounts.drop_factor(a["id"])
            accounts.end_all(a["id"])
            store.log("manage.py", Text("Second factor of “{0}” removed", name))
        case ["sign-out"]:
            store.run("DELETE FROM sessions")
        case ["settings"]:
            print(*(r["name"] for r in store.rows("SELECT name FROM settings ORDER BY name")), sep="\n")
        case ["unset", name]:
            if not store.run("DELETE FROM settings WHERE name = ?", name).rowcount:
                print("Not stored:", name)
                return 1
            store.log("manage.py", Text("{0} reset", name))
        case _:
            print(HELP)
            return 2
    print("Done.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Refused as e:
        sys.exit(str(e))
