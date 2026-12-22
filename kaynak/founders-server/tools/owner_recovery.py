"""Emergency way back into the owner panel after a lost phone and access key. Run on the server itself, never over the web.

  SHOP_DOMAIN=... ARDORA_SECRET_KEY=... python3 tools/owner_recovery.py --db /data/owner.db --owner STAFF_ID --yes

Prints one new access key. The next sign-in sets up the second step again; all older sessions of this owner are ended and the
action stays in the audit log. Without --yes nothing is changed."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import opsadmin as O  # noqa: E402
import vault as V  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--owner", required=True)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.db):
        print("No such database.", file=sys.stderr)
        return 2
    if not a.yes:
        print(f"Would give {a.owner} a new key, reset the second step and end all sessions. Add --yes to do it.")
        return 0
    try:
        s = O.OpsStore(a.db, os.environ.get("SHOP_DOMAIN", ""), env=os.environ.get("ARDORA_ENV", "development"),
                       secret_key=V.load_key(os.environ.get("ARDORA_SECRET_KEY")))
        print("New access key (shown once):", s.auth.recover_owner(a.owner))
        return 0
    except (O.OpsError, V.VaultError, ValueError) as e:
        print("Not done:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
