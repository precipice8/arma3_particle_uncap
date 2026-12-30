#!/usr/bin/env python3
"""
build.py — compile particle_uncap.dll from source and install it. DLL only:
no PBO packing, no pattern changes (patterns come from patterns_generated.h;
use rederive.py after a game update if the auto-search fails).

    python build.py                # build + install (auto-detects the Arma 3 folder)
    python build.py --no-install   # build only; particle_uncap.dll stays next to this script
    python build.py --root PATH    # explicit Arma 3 root folder

Requirements: Python 3 + the ziglang package (pip install ziglang).
The Arma 3 folder is auto-detected (--root arg, ARMA3_ROOT env var, script
location, Steam registry + libraryfolders.vdf, common default paths), so this
kit works on any PC — no hardcoded paths.

Installs to the Arma 3 root as both particle_uncap.dll and particle_uncap_x64.dll
(the x64 game loads the _x64 name) and refreshes the distribution copies in
..\\dll\\ when present. Close the game first — loaded DLLs are locked.
After installing, relaunch and check:  "particle_uncap" callExtension "report"
"""

import os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------------------
# Arma 3 location detection (same logic as rederive.py — kept self-contained
# so each script works on its own)
# ----------------------------------------------------------------------------

def _has_exe(d):
    return bool(d) and os.path.isfile(os.path.join(d, "arma3_x64.exe"))

def find_arma_root(root_arg=None):
    cands = []
    if root_arg:
        cands.append(root_arg)
    env = os.environ.get("ARMA3_ROOT")
    if env:
        cands.append(env)
    d = HERE
    for _ in range(6):
        d = os.path.dirname(d)
        cands.append(d)
    try:
        import winreg
        steam_paths = []
        for root_key, sub, val in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Valve\Steam", "SteamPath"),
        ):
            try:
                with winreg.OpenKey(root_key, sub) as k:
                    steam_paths.append(winreg.QueryValueEx(k, val)[0])
            except OSError:
                pass
        for p in steam_paths:
            p = p.replace(chr(92), "/")
            cands.append(p + "/steamapps/common/Arma 3")
            vdf = p + "/steamapps/libraryfolders.vdf"
            if os.path.isfile(vdf):
                txt = open(vdf, "r", errors="replace").read()
                for m in re.finditer(r'"path"\s*"([^"]+)"', txt):
                    lib = m.group(1).replace(chr(92) * 2, chr(92)).replace(chr(92), "/")
                    cands.append(lib + "/steamapps/common/Arma 3")
    except ImportError:
        pass
    for drv in "CDEF":
        cands.append(drv + ":/Program Files (x86)/Steam/steamapps/common/Arma 3")
        cands.append(drv + ":/Program Files/Steam/steamapps/common/Arma 3")
        cands.append(drv + ":/SteamLibrary/steamapps/common/Arma 3")
    seen = set()
    for c in cands:
        if not c:
            continue
        c = os.path.normpath(c)
        if c in seen:
            continue
        seen.add(c)
        if _has_exe(c):
            return c
    return None

# ----------------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    no_install = "--no-install" in args
    root_arg = args[args.index("--root") + 1] if "--root" in args else None

    print("=== build.py ===")
    src = os.path.join(HERE, "particle_uncap.cpp")
    dll = os.path.join(HERE, "particle_uncap.dll")
    if not os.path.isfile(src):
        print("ERROR: particle_uncap.cpp not found next to this script")
        return 1

    zig = [sys.executable, "-m", "ziglang", "c++", "-target", "x86_64-windows-gnu",
           "-shared", "-O2", "-o", dll, src]
    print("building particle_uncap.dll ...")
    r = subprocess.run(zig, capture_output=True, text=True)
    if r.returncode != 0:
        print("ERROR: build failed (is ziglang installed? pip install ziglang):")
        print(r.stderr[-2000:])
        return 1
    print("built", dll, "(%d bytes)" % os.path.getsize(dll))

    if no_install:
        print("install skipped (--no-install)")
        return 0

    root = find_arma_root(root_arg)
    if root is None:
        print("ERROR: cannot locate the Arma 3 root folder.")
        print("Searched: --root arg, ARMA3_ROOT env, script location, Steam registry")
        print("+ library folders, common default paths. Use --root <Arma 3 folder>.")
        print("Built DLL is at", dll)
        return 1
    print("Arma 3 root:", root)

    running = subprocess.run(["tasklist", "/FI", "IMAGENAME eq arma3_x64.exe"],
                             capture_output=True, text=True).stdout
    if "arma3_x64.exe" in running:
        print("WARNING: game is running - root DLL files may be locked")

    targets = [os.path.join(root, n) for n in ("particle_uncap.dll", "particle_uncap_x64.dll")]
    dlls_dir = os.path.normpath(os.path.join(HERE, "..", "dll"))
    if os.path.isdir(dlls_dir):
        targets += [os.path.join(dlls_dir, n) for n in ("particle_uncap.dll", "particle_uncap_x64.dll")]
    ok = True
    for dst in targets:
        try:
            with open(dll, "rb") as fsrc, open(dst, "wb") as fdst:
                fdst.write(fsrc.read())
            print("installed", dst)
        except PermissionError:
            ok = False
            print("LOCKED:", dst, "- close the game and re-run build.py")
    if not ok:
        return 1
    print('DONE. Relaunch and check:  "particle_uncap" callExtension "report"')
    return 0

if __name__ == "__main__":
    sys.exit(main())
