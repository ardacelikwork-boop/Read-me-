"""V9.1 scheduled backup: make, copy to a second place, thin out old ones, and prove once a week that a restore works.

  python3 backup_job.py run DIR SECOND_DIR owner=/data/owner.db members=/data/members.db ...   (ARDORA_BACKUP_KEY in the environment)
  python3 backup_job.py restore-test DIR

SECOND_DIR is a mounted folder of another provider or region (for example object storage). This project has not rented one: until
then the job runs with a second local folder and reports "second_place": "same machine" as an open risk, not as done.
Kept: every backup of the last 48 hours, one per day for 30 days, one per week for 26 weeks. Nothing is deleted while the newest
backup is missing or damaged.
"""
import calendar
import json
import os
import re
import shutil
import sys
import tempfile
import time

import backup as B
import vault as V


def made_at(name):
    return calendar.timegm(time.strptime(B.NAME.fullmatch(name).group(1), "%Y%m%dT%H%M%S"))


def keep_list(names, now):
    """The files that stay: all of 48 h, the newest of each day for 30 days, the newest of each ISO week for 26 weeks."""
    keep, days, weeks = {max(names)} if names else set(), set(), set()
    for n in sorted(names, reverse=True):
        t = made_at(n)
        age, day, week = now - t, time.strftime("%Y-%m-%d", time.gmtime(t)), time.strftime("%G-%V", time.gmtime(t))
        if age <= 48 * 3600 or (age <= 30 * 86400 and day not in days) or (age <= 26 * 7 * 86400 and week not in weeks):
            keep.add(n)
        days.add(day)
        weeks.add(week)
    return keep


def copy_checked(src, folder, key):
    """Copy, then read the copy back and open it with the key: a broken upload never counts as a second copy."""
    os.makedirs(folder, mode=0o700, exist_ok=True)
    dst = os.path.join(folder, os.path.basename(src))
    tmp = dst + ".part"
    try:
        shutil.copyfile(src, tmp)
        os.chmod(tmp, 0o600)
        B.verify(tmp, key)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return dst


def run(databases, folder, second, key, clock=time.time):
    made = B.create(databases, folder, key, clock=clock)
    out = {"backup": os.path.basename(made["path"]), "sha256": made["sha256"], "removed": 0}
    copy_checked(made["path"], second, key)
    out["second_place"] = "same machine" if os.stat(folder).st_dev == os.stat(second).st_dev else "other volume"
    for d in (folder, second):
        names = B.listing(d)
        for n in set(names) - keep_list(names, int(clock())):
            os.remove(os.path.join(d, n))
            out["removed"] += 1
    return out


def restore_test(folder, key):
    """Restore the newest backup into a temporary folder; restore() compares hashes, rows and totals with the manifest."""
    names = B.listing(folder)
    if not names:
        raise B.BackupError("no backup to test")
    with tempfile.TemporaryDirectory() as t:
        r = B.restore(os.path.join(folder, names[-1]), os.path.join(t, "restored"), key)
    return {"backup": names[-1], "seconds": r["seconds"], "databases": sorted(r["manifest"]["databases"])}


def main(argv):
    try:
        key = V.load_key(os.environ.get("ARDORA_BACKUP_KEY"))
        if len(argv) >= 4 and argv[0] == "run" and all(re.fullmatch(r"[a-z]+=.+", x) for x in argv[3:]):
            print(json.dumps(run(dict(x.split("=", 1) for x in argv[3:]), argv[1], argv[2], key)))
        elif len(argv) == 2 and argv[0] == "restore-test":
            print(json.dumps(restore_test(argv[1], key)))
        else:
            print(__doc__, file=sys.stderr)
            return 2
        return 0
    except (B.BackupError, V.VaultError, OSError, ValueError) as e:
        print("FAILED:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
