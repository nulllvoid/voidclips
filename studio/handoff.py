"""Read-only preflight for a single approved browser upload. Never publishes anything."""
import argparse
import re
from . import projects as db


def verify(name):
    match = re.fullmatch(r"([0-9a-f]{16})-([0-9a-f]{16})-v([1-9][0-9]*)", name)
    if not match:
        raise ValueError("Specify one Studio export folder name.")
    pid, rid, revision = match.groups()
    p = db.load(pid)
    r = db.reel(p, rid)
    if (not r or p["kind"] == "practice" or db.has_busy(p) or r["state"] != "approved"
            or r.get("export") != name or r["rev"] != int(revision) or not r.get("approved")):
        raise ValueError("There is no current approval for this export.")
    folder = db.delivery.verify(p,r,legacy=True)
    db.delivery.ensure_unique(p,r)
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", help="Only the folder name inside Exports")
    args = parser.parse_args()
    try:
        approved = verify(args.folder)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"Stop. {exc}\n")
    print(f"Current approval and matching video and caption for @{db.instagram.USERNAME}.")
    print(approved)
    print("Check the signed-in account and recent posts for duplicates before sharing.")
