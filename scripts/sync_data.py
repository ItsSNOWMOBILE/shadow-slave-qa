#!/usr/bin/env python3
"""sync_data.py — Sync the data/ directory with the remote SFTP host.

Reads connection details automatically from .vscode/sftp.json.

Usage:
    python scripts/sync_data.py pull            # download host → local
    python scripts/sync_data.py push            # upload local → host
    python scripts/sync_data.py pull --dry-run  # preview without transferring

Password:
    Set the SFTP_PASSWORD environment variable, or you'll be prompted.

Requires:
    pip install paramiko
"""

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SFTP_JSON    = PROJECT_ROOT / ".vscode" / "sftp.json"
LOCAL_DATA   = PROJECT_ROOT / "data"

# SQLite WAL/SHM sidecar files — never transfer, they're meaningless cross-machine
SKIP_EXTENSIONS = {".shm", ".wal"}


def _load_sftp_config() -> dict:
    if not SFTP_JSON.exists():
        sys.exit(f"❌  {SFTP_JSON} not found.")
    with open(SFTP_JSON, encoding="utf-8") as f:
        return json.load(f)


def _connect(cfg: dict, password: str):
    try:
        import paramiko
    except ImportError:
        sys.exit("❌  paramiko is not installed.\n   Run: pip install paramiko")

    transport = paramiko.Transport((cfg["host"], cfg["port"]))
    try:
        transport.connect(username=cfg["username"], password=password)
    except Exception as exc:
        transport.close()
        sys.exit(f"❌  Connection failed: {exc}")
    return transport


def _should_skip(filename: str) -> bool:
    return Path(filename).suffix in SKIP_EXTENSIONS


def _pull(sftp, remote_data: str, dry_run: bool) -> int:
    LOCAL_DATA.mkdir(parents=True, exist_ok=True)

    try:
        entries = sftp.listdir_attr(remote_data)
    except FileNotFoundError:
        print(f"⚠️   Remote path '{remote_data}' not found — nothing to pull.")
        return 0

    transferred = 0
    for entry in sorted(entries, key=lambda e: e.filename):
        name = entry.filename
        if _should_skip(name):
            print(f"  skip   {name}  (sidecar file)")
            continue

        remote_file = f"{remote_data}/{name}"
        local_file  = LOCAL_DATA / name
        tag = "[dry] " if dry_run else "↓      "
        print(f"  {tag}{name}")

        if not dry_run:
            sftp.get(remote_file, str(local_file))
            transferred += 1

    return transferred


def _push(sftp, remote_data: str, dry_run: bool) -> int:
    if not LOCAL_DATA.exists():
        print("⚠️   Local data/ directory does not exist — nothing to push.")
        return 0

    # Ensure remote data/ directory exists
    if not dry_run:
        try:
            sftp.stat(remote_data)
        except FileNotFoundError:
            sftp.mkdir(remote_data)

    transferred = 0
    for local_file in sorted(LOCAL_DATA.iterdir()):
        if not local_file.is_file():
            continue
        if _should_skip(local_file.name):
            print(f"  skip   {local_file.name}  (sidecar file)")
            continue

        remote_file = f"{remote_data}/{local_file.name}"
        tag = "[dry] " if dry_run else "↑      "
        print(f"  {tag}{local_file.name}")

        if not dry_run:
            sftp.put(str(local_file), remote_file)
            transferred += 1

    return transferred


def main():
    parser = argparse.ArgumentParser(
        description="Sync data/ directory with the remote SFTP host.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python scripts/sync_data.py pull\n"
            "  python scripts/sync_data.py push --dry-run\n"
            "  SFTP_PASSWORD=mypass python scripts/sync_data.py pull"
        ),
    )
    parser.add_argument("mode", choices=["pull", "push"],
                        help="pull = host→local, push = local→host")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be transferred without doing it")
    args = parser.parse_args()

    cfg = _load_sftp_config()
    remote_root = cfg.get("remotePath", "/").rstrip("/")
    remote_data = f"{remote_root}/data"

    password = os.environ.get("SFTP_PASSWORD") or getpass.getpass(
        f"Password for {cfg['username']}@{cfg['host']}: "
    )

    import paramiko  # already checked in _connect
    transport = _connect(cfg, password)
    sftp = paramiko.SFTPClient.from_transport(transport)

    arrow = "↓ Pulling" if args.mode == "pull" else "↑ Pushing"
    prefix = "[DRY RUN] " if args.dry_run else ""
    print(f"\n{prefix}{arrow}  {remote_data}  ↔  {LOCAL_DATA}\n")

    try:
        if args.mode == "pull":
            n = _pull(sftp, remote_data, args.dry_run)
        else:
            n = _push(sftp, remote_data, args.dry_run)
    finally:
        sftp.close()
        transport.close()

    if args.dry_run:
        print("\n✅  Dry run complete — no files were transferred.")
    else:
        print(f"\n✅  Done — {n} file(s) transferred.")


if __name__ == "__main__":
    main()
