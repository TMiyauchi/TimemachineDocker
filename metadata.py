"""Supervise smbd and snapshot its local xattr database to the NAS."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import uuid

DB = Path("/var/lib/tm-metadata/xattr.tdb")
ARCHIVE = Path("/backups/.tm-metadata")
NAME = re.compile(r"xattr-(\d{20})-([0-9a-f]{64})\.tdb")
KEEP = 3
stopping = False


def checksum(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def copy_synced(src, dst):
    with src.open("rb") as source, dst.open("xb") as target:
        shutil.copyfileobj(source, target)
        target.flush()
        os.fsync(target.fileno())


def generations():
    if ARCHIVE.is_symlink():
        raise RuntimeError("Refusing symlink for metadata directory")
    ARCHIVE.mkdir(mode=0o700, exist_ok=True)
    return sorted((p for p in ARCHIVE.iterdir() if NAME.fullmatch(p.name)), reverse=True)


def snapshot(db):
    # tdbbackup locks the database while copying and verifies the resulting TDB.
    dest = db.with_name(db.name + ".snapshot")
    dest.unlink(missing_ok=True)
    subprocess.run(["tdbbackup", "-r", "-s", ".snapshot", str(db)], check=True)
    return dest


def restore():
    copies = generations()
    if DB.exists():
        # Refuse to overwrite an unreadable local DB. It may contain newer data.
        snapshot(DB).unlink()
        print("Keeping local xattr.tdb")
        return
    if not copies:
        print("No existing xattr.tdb or snapshots; first start")
        return
    with tempfile.TemporaryDirectory(dir=DB.parent) as tmp:
        candidate = Path(tmp) / "restore.tdb"
        for src in copies:
            if src.is_symlink() or not src.is_file():
                raise RuntimeError(f"Invalid metadata file: {src}")
            candidate.unlink(missing_ok=True)
            copy_synced(src, candidate)
            if checksum(candidate) != NAME.fullmatch(src.name)[2]:
                print(f"Checksum mismatch: {src.name}")
                continue
            try:
                snapshot(candidate).unlink()
            except subprocess.CalledProcessError:
                print(f"Unreadable TDB: {src.name}")
                continue
            candidate.replace(DB)
            print(f"Restored xattr.tdb from {src.name}")
            return
    raise RuntimeError("No valid NAS snapshot; refusing to start with empty metadata")


def backup(reason):
    if not DB.exists():
        print(f"{reason}: no xattr.tdb yet")
        return
    copies = generations()
    seq = int(NAME.fullmatch(copies[0].name)[1]) + 1 if copies else 1
    local = snapshot(DB)
    pending = ARCHIVE / (".pending-" + uuid.uuid4().hex)
    try:
        digest = checksum(local)
        dest = ARCHIVE / f"xattr-{seq:020d}-{digest}.tdb"
        copy_synced(local, pending)
        if checksum(pending) != digest:
            raise RuntimeError("NAS snapshot failed checksum verification")
        pending.rename(dest)
        print(f"{reason}: backed up {dest.name}")
        for old in copies[KEEP - 1:]:
            old.unlink()
    finally:
        local.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)


def request_stop(*_):
    global stopping
    stopping = True


def main():
    os.umask(0o077)
    interval = int(os.environ.get("TM_BACKUP_INTERVAL", "3600"))
    if interval < 1:
        raise ValueError("TM_BACKUP_INTERVAL must be positive seconds")
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, request_stop)
    restore()
    if stopping:
        return
    daemon = subprocess.Popen(["smbd", "--foreground", "--no-process-group", "--debug-stdout"],
                              start_new_session=True)
    try:
        due = 0
        while not stopping and daemon.poll() is None:
            if time.monotonic() >= due:
                try:
                    backup("startup" if not due else "periodic")
                except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
                    print(f"Metadata backup failed: {exc}")
                due = time.monotonic() + interval
            time.sleep(0.5)
    finally:
        if daemon.poll() is None:
            daemon.terminate()
        daemon.wait()
    if not stopping:
        raise SystemExit(f"smbd exited unexpectedly: {daemon.returncode}")
    backup("shutdown")


if __name__ == "__main__":
    main()
