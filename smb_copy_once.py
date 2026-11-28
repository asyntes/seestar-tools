#!/usr/bin/env python3
"""One-shot read-only copy of Seestar MyWorks over SMB (userspace client).

Never writes, deletes, or renames anything on the share.
Does not change Windows SMB/guest/signing policies.
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import time
from pathlib import Path

# Optional local vendor dir next to this script (not committed). Prefer:
#   pip install -r requirements.txt
_LIB = Path(__file__).resolve().parent / "lib"
if _LIB.is_dir():
    sys.path.insert(0, str(_LIB))

from smb.SMBConnection import SMBConnection

from seestar_paths import local_relative_path

DEFAULT_HOST = os.environ.get("SEESTAR_HOST", "192.168.1.39")
DEFAULT_DEST = Path(os.environ.get("SEESTAR_DEST", r"D:\Seestar S50 Pro"))
SHARE = "EMMC Images"
REMOTE_ROOT = "/MyWorks"
MEDIA_EXTS = {".jpg", ".jpeg", ".fit", ".fits", ".mp4", ".mov", ".avi"}
SERVER_NAME = "seestar"


def connect(host: str, client_name: str) -> SMBConnection:
    conn = SMBConnection(
        "guest",
        "",
        client_name,
        SERVER_NAME,
        use_ntlm_v2=True,
        is_direct_tcp=True,
    )
    if not conn.connect(host, 445, timeout=8):
        raise SystemExit("SMB connect failed to " + host + ":445 as guest")
    return conn


def list_dir(conn: SMBConnection, path: str):
    return conn.listPath(SHARE, path, timeout=15)


def walk(conn: SMBConnection, path: str):
    """Yield (remote_path, smb_entry) for every file under path."""
    try:
        entries = list_dir(conn, path)
    except Exception as exc:
        print(f"ERROR listing {path}: {exc}")
        return
    for entry in entries:
        if entry.filename in (".", ".."):
            continue
        child = path.rstrip("/") + "/" + entry.filename
        if entry.isDirectory:
            print(f"  DIR  {child}")
            yield from walk(conn, child)
        else:
            print(f"  FILE {child}  {entry.file_size} bytes")
            yield child, entry


def should_copy(entry, dest: Path) -> str:
    name = entry.filename
    lower = name.lower()
    if lower.endswith("_thn.jpg") or lower.endswith("_thn.jpeg"):
        return "skip-thumb"
    ext = Path(name).suffix.lower()
    if ext not in MEDIA_EXTS:
        return "skip-ext"
    if dest.exists() and dest.stat().st_size == entry.file_size:
        return "skip-exists"
    # Prefer skipping a file that appears to still be growing if timestamps exist
    try:
        mtime = getattr(entry, "last_write_time", None)
        if mtime is not None:
            ts = mtime.timestamp() if hasattr(mtime, "timestamp") else float(mtime)
            if ts > 1e12:  # maybe ms
                ts = ts / 1000.0
            if 0 < ts < 1e11 and (time.time() - ts) < 5:
                return "skip-growing"
    except Exception:
        pass
    return "copy"


def copy_file(conn: SMBConnection, remote: str, dest: Path, size: int) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".partial")
    try:
        with tmp.open("wb") as fh:
            conn.retrieveFile(SHARE, remote, fh, timeout=120)
        if dest.exists():
            dest.unlink()
        tmp.replace(dest)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    got = dest.stat().st_size
    if size and got != size:
        print(f"  WARN size mismatch after copy: {remote} expected {size} got {got}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read-only copy of Seestar MyWorks over SMB (never writes to the share)."
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="Seestar hostname or IP (default: env SEESTAR_HOST or 192.168.1.39)",
    )
    parser.add_argument(
        "--dest",
        default=str(DEFAULT_DEST),
        help=r"Local destination root (default: env SEESTAR_DEST or D:\Seestar S50 Pro)",
    )
    parser.add_argument(
        "--client-name",
        default=None,
        help="SMB client name (default: this computer's hostname)",
    )
    parser.add_argument(
        "--share",
        default=SHARE,
        help='SMB share name (default: "EMMC Images")',
    )
    parser.add_argument(
        "--remote-root",
        default=REMOTE_ROOT,
        help="Remote folder to walk (default: /MyWorks)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    host = args.host
    dest_root = Path(args.dest)
    client_name = args.client_name or socket.gethostname() or "seestar-client"
    share = args.share
    remote_root = args.remote_root
    # Allow --share/--remote-root to override module-level constants used below.
    global SHARE, REMOTE_ROOT
    SHARE = share
    REMOTE_ROOT = remote_root

    print("Seestar SMB read-only copy")
    print(f"Source: \\\\{host}\\{share}{remote_root.replace('/', os.sep)}")
    print(f"Dest:   {dest_root}")
    print("Mode:   copy-only, guest, userspace client (no Windows policy change)")
    print("")
    conn = connect(host, client_name)
    try:
        print("Shares:")
        for s in conn.listShares(timeout=10):
            print(f"  {s.name}  comments={s.comments!r}  hidden={s.isSpecial or s.isTemporary}")
        print("")
        print("Listing " + remote_root + " recursively:")
        files = list(walk(conn, remote_root))
        print("")
        print(f"Found {len(files)} file(s) under {remote_root}")
        copied = skipped = errors = 0
        copied_paths = []
        for remote, entry in files:
            rel = remote[len(remote_root):].lstrip("/")
            mapped = local_relative_path(rel)
            if not mapped.parts:
                skipped += 1
                continue
            dest = dest_root / mapped
            action = should_copy(entry, dest)
            if action != "copy":
                skipped += 1
                continue
            try:
                print(f"COPY {remote} -> {dest} ({entry.file_size} bytes)")
                copy_file(conn, remote, dest, entry.file_size)
                copied += 1
                copied_paths.append((str(dest), entry.file_size))
            except Exception as exc:
                errors += 1
                print(f"ERROR copying {remote}: {exc}")
        print("")
        print(f"Result: copied={copied} skipped={skipped} errors={errors}")
        if copied_paths:
            print("Copied files:")
            for path, size in copied_paths:
                print(f"  {path}  ({size} bytes)")
        return 0 if errors == 0 else 1
    finally:
        try:
            conn.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
