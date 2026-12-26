#!/usr/bin/env python3
"""Install the MFGUnlocker/Wine nvcuda.dll into Proton builds.

Usage:
  ./patch-proton-nvcuda.py --list
  ./patch-proton-nvcuda.py --all
  ./patch-proton-nvcuda.py --proton "/path/to/GE-Proton11-20"
  ./patch-proton-nvcuda.py --proton "/path/to/Proton - Experimental"
  ./patch-proton-nvcuda.py --all --undo

The replacement DLL is nvcuda.dll next to this script (override with --dll).
Original files are kept as nvcuda.dll.proton-stub.
"""
import argparse
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

DLL_NAME = "nvcuda.dll"
BACKUP_NAME = "nvcuda.dll.proton-stub"
REL = Path("files/lib/wine/x86_64-windows") / DLL_NAME


def home():
    return Path(os.path.expanduser("~"))


def steam_roots():
    candidates = [
        home() / ".steam/steam",
        home() / ".steam/root",
        home() / ".local/share/Steam",
        home() / ".steam/debian-installation",
        home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
        home() / ".var/app/com.valvesoftware.Steam/data/Steam",
    ]
    out = []
    seen = set()
    for p in candidates:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if (rp / "config/config.vdf").is_file() and rp not in seen:
            seen.add(rp)
            out.append(rp)
    return out


def library_dirs(root):
    libs = [root]
    vdf = root / "steamapps/libraryfolders.vdf"
    try:
        text = vdf.read_text(errors="ignore")
    except OSError:
        return libs
    for m in re.finditer(r'"path"\s+"([^"]+)"', text):
        p = Path(m.group(1).replace("\\\\", "\\"))
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp.is_dir() and rp not in libs:
            libs.append(rp)
    return libs


def candidate_protons():
    out = []
    seen = set()
    roots = steam_roots()
    for root in roots:
        dirs = []
        for lib in library_dirs(root):
            dirs.append(lib / "steamapps/common")
        dirs += [
            root / "compatibilitytools.d",
            home() / ".steam/root/compatibilitytools.d",
            home() / ".local/share/Steam/compatibilitytools.d",
        ]
        for base in dirs:
            try:
                children = sorted(base.iterdir())
            except OSError:
                continue
            for child in children:
                if not child.is_dir():
                    continue
                dst = child / REL
                if not dst.is_file():
                    continue
                if "proton" not in child.name.lower():
                    continue
                try:
                    rp = dst.resolve()
                except OSError:
                    continue
                if rp in seen:
                    continue
                seen.add(rp)
                out.append(dst)
        # Proton path explicitly installed through compatibilitytools.d may
        # resolve outside common; covered above.
    return out


def explicit_targets(paths):
    out = []
    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_file() and p.name.lower() == DLL_NAME:
            dst = p
        elif (p / REL).is_file():
            dst = p / REL
        elif (p / "nvcuda.dll").is_file():
            dst = p / "nvcuda.dll"
        else:
            raise SystemExit("error: no nvcuda.dll under %s" % raw)
        out.append(dst)
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def status(dst, src_hash):
    if not dst.exists():
        return "missing"
    if dst.read_bytes()[:2] != b"MZ":
        return "invalid"
    if sha256(dst) == src_hash:
        return "patched"
    backup = dst.with_name(BACKUP_NAME)
    if backup.exists() and sha256(backup) == sha256(dst):
        return "original"
    if backup.exists():
        return "other (backup=%s)" % BACKUP_NAME
    return "unpatched"


def install(dst, src):
    backup = dst.with_name(BACKUP_NAME)
    if dst.exists() and sha256(dst) == sha256(src):
        print("  already patched: %s" % dst)
        return False
    if not backup.exists():
        if not dst.exists():
            raise SystemExit("error: missing original %s" % dst)
        shutil.copy2(dst, backup)
        print("  backup: %s" % backup)
    if dst.exists() and sha256(dst) != sha256(backup):
        print("  note: replacing existing modified file: %s" % dst)
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o755)
    print("  patched: %s" % dst)
    return True


def undo(dst):
    backup = dst.with_name(BACKUP_NAME)
    if not backup.exists():
        print("  no backup, skipped: %s" % dst)
        return False
    shutil.copy2(backup, dst)
    os.chmod(dst, 0o755)
    print("  restored: %s" % dst)
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true", help="patch/undo every discovered Proton build")
    ap.add_argument("--proton", action="append", default=[], help="Proton directory or nvcuda.dll path (repeatable)")
    ap.add_argument("--dll", default=None, help="source nvcuda.dll (default: beside this script)")
    ap.add_argument("--list", action="store_true", help="list discovered Proton builds and state")
    ap.add_argument("--undo", action="store_true", help="restore saved .proton-stub backups")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent
    src = Path(args.dll).expanduser().resolve() if args.dll else (here / DLL_NAME)
    if not src.is_file():
        raise SystemExit("error: source DLL not found: %s" % src)
    if src.read_bytes()[:2] != b"MZ":
        raise SystemExit("error: source is not a PE DLL: %s" % src)
    src_hash = sha256(src)

    if args.proton:
        targets = explicit_targets(args.proton)
    elif args.all or args.list:
        targets = candidate_protons()
    else:
        ap.print_help()
        return 2
    if not targets:
        roots = steam_roots()
        msg = "no Proton nvcuda.dll found"
        if not roots:
            msg += " (no Steam root found; pass --proton DIR)"
        print(msg)
        return 1

    if args.list:
        for dst in targets:
            print("%-14s %s" % (status(dst, src_hash), dst))
        return 0

    print("source: %s" % src)
    for dst in targets:
        if args.undo:
            undo(dst)
        else:
            install(dst, src)
    return 0


if __name__ == "__main__":
    sys.exit(main())
