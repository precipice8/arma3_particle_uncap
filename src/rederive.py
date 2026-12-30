#!/usr/bin/env python3
"""
rederive.py — one-command re-derivation, rebuild, test and install for particle_uncap.dll.

Run this after an Arma update when the DLL's auto-search fails (in-game
"particle_uncap" callExtension "report" shows notfound/conflict/mismatch), or
anytime you want to re-validate the patterns against the current exe.

    python rederive.py                # validate current patterns; rediscover only if broken
    python rederive.py --force        # always run full rediscovery (tests the fallback path)
    python rederive.py --no-install   # derive + rebuild + test, but don't copy anywhere
    python rederive.py --root PATH    # explicit Arma 3 root folder
    python rederive.py --exe PATH     # use a different arma3_x64.exe

Requirements: Python 3 with capstone and ziglang (pip install capstone ziglang).
The Arma 3 folder is auto-detected (--root/--exe args, ARMA3_ROOT env var,
script location, Steam registry + libraryfolders.vdf, common default paths),
so this kit works on any PC — no hardcoded paths.

What it does:
  1. Builds the loaded-image layout of the exe.
  2. Runs the DLL's current detection (patterns from patterns_generated.h).
     If all three cap globals resolve unambiguously, the patterns are still valid.
  3. Otherwise (or with --force): extended discovery —
       - full .text decode -> rip-relative xref index (cached next to this script)
       - candidate globals: xref targets in writable sections, clustered into
         consecutive-dword trios; plus exact/relaxed data-trio value scans
       - role classification: disassemble around each candidate's xref sites;
         [rax+0x14] context => hard ceiling, [rax+0x10] => soft ceiling,
         leaf `sub eax,[rcx+0x1c10]; ret` => spawn budget. Must be unambiguous.
       - pattern generation: byte windows around the classified rip-ref sites,
         disp32 wildcarded (survives address shifts, breaks only on code-shape changes)
  4. Writes patterns_generated.h + test_expected.h.
  5. Rebuilds the DLL and the test harness with zig, runs the harness against the
     exe — must PASS, otherwise nothing is installed.
  6. Installs the DLL to the Arma root as both particle_uncap.dll and
     particle_uncap_x64.dll (game must be closed; otherwise prints instructions)
     and refreshes the distribution copies in ..\\dll\\ when present.

If discovery is ambiguous or classification fails, the tool aborts WITHOUT touching
the installed DLL and tells you manual reverse-engineering is needed.
"""

import os, re, struct, subprocess, sys, time, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------------------
# Arma 3 location detection (portable — no hardcoded paths)
# ----------------------------------------------------------------------------

def _has_exe(d):
    return bool(d) and os.path.isfile(os.path.join(d, "arma3_x64.exe"))

def find_arma_root(exe_arg=None, root_arg=None):
    """Locate the Arma 3 root folder (the directory containing arma3_x64.exe).
    Returns None if not found."""
    cands = []
    if root_arg:
        cands.append(root_arg)
    if exe_arg:
        cands.append(os.path.dirname(os.path.abspath(exe_arg)))
    env = os.environ.get("ARMA3_ROOT")
    if env:
        cands.append(env)
    # script location: walk up from this file looking for arma3_x64.exe
    d = HERE
    for _ in range(6):
        d = os.path.dirname(d)
        cands.append(d)
    # Steam registry + library folders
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
    # common default paths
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
# PE / image helpers
# ----------------------------------------------------------------------------

def load_pe(path):
    data = open(path, "rb").read()
    lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, lfanew + 6)[0]
    opt_size = struct.unpack_from("<H", data, lfanew + 20)[0]
    opt = lfanew + 24
    size_image = struct.unpack_from("<I", data, opt + 56)[0]
    secs = []
    for i in range(nsec):
        off = opt + opt_size + i * 40
        name = data[off:off + 8].rstrip(b"\x00").decode(errors="replace")
        vsize, va, raw_size, raw_ptr = struct.unpack_from("<IIII", data, off + 8)
        chars = struct.unpack_from("<I", data, off + 36)[0]
        secs.append(dict(name=name, vsize=vsize, va=va, raw_size=raw_size,
                         raw_ptr=raw_ptr, chars=chars))
    return data, size_image, secs

def build_image(data, size_image, secs):
    img = bytearray(size_image)
    for s in secs:
        n = min(s["raw_size"], s["vsize"]) if s["vsize"] else s["raw_size"]
        n = min(n, s["raw_size"])
        if s["va"] + n <= size_image and s["raw_ptr"] + n <= len(data):
            img[s["va"]:s["va"] + n] = data[s["raw_ptr"]:s["raw_ptr"] + n]
    return img

IMAGE_SCN_MEM_WRITE = 0x80000000

def writable_ranges(secs):
    out = []
    for s in secs:
        if s["chars"] & IMAGE_SCN_MEM_WRITE:
            hi = s["va"] + max(s["vsize"], s["raw_size"])
            out.append((s["va"], hi, s["raw_size"]))
    return out

def in_ranges(rva, ranges):
    return any(lo <= rva < hi for lo, hi, _ in ranges)

# ----------------------------------------------------------------------------
# Pattern table <-> patterns_generated.h
# ----------------------------------------------------------------------------

DEFAULT_PATTERNS = {
    "H": [ (bytes([0x8B,0x50,0x14,0x8B,0x05,0,0,0,0,0x3B,0xD0,0x0F,0x4C,0xC2]),
            [0,0,0,0,0,1,1,1,1,0,0,0,0,0], 14, 5, 9),
           (bytes([0x8B,0x48,0x14,0x8B,0x05,0,0,0,0,0x3B,0xC8,0x0F,0x4C,0xC1]),
            [0,0,0,0,0,1,1,1,1,0,0,0,0,0], 14, 5, 9) ],
    "S": [ (bytes([0x8B,0x48,0x10,0x8B,0x05,0,0,0,0,0x3B,0xC8,0x0F,0x4C,0xC1]),
            [0,0,0,0,0,1,1,1,1,0,0,0,0,0], 14, 5, 9) ],
    "A": [ (bytes([0x8B,0x05,0,0,0,0,0x2B,0x81,0x10,0x1C,0x00,0x00,0xC3]),
            [0,0,1,1,1,1,0,0,0,0,0,0,0], 13, 2, 6) ],
}
DEFAULT_TRIO = bytes([0x38,0x4A,0x00,0x00,0x50,0x46,0x00,0x00,0x80,0x3E,0x00,0x00])

def parse_patterns_header(path):
    """Parse patterns_generated.h back into {role: [(bytes, wild, len, dispOff, endOff)]}, trio."""
    if not os.path.exists(path):
        return None, None
    txt = open(path, "r", errors="replace").read()
    patterns = {}
    for role in ("H", "S", "A"):
        m = re.search(r"PATS_%s\[\]\s*=\s*\{(.*?)\};" % role, txt, re.S)
        if not m:
            return None, None
        block = m.group(1)
        pats = []
        for pm in re.finditer(r"\{\s*\{([^}]*)\},\s*\{([^}]*)\},\s*(\d+),\s*(-?\d+),\s*(-?\d+)\s*\}", block):
            def toks(s):
                out = []
                for t in s.split(","):
                    t = t.strip()
                    if not t:
                        continue
                    out.append(int(t, 16) if t.lower().startswith("0x") else int(t))
                return out
            byts = bytes(toks(pm.group(1)))
            wild = toks(pm.group(2))
            pats.append((byts, wild, int(pm.group(3)), int(pm.group(4)), int(pm.group(5))))
        if not pats:
            return None, None
        patterns[role] = pats
    m = re.search(r"TRIO\[12\]\s*=\s*\{([^}]*)\}", txt)
    trio = bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", m.group(1))) if m else None
    return patterns, trio

def fmt_pattern(p):
    byts, wild, ln, doff, eoff = p
    b = ",".join("0x%02X" % c for c in byts) + "," + ",".join(["0"] * (16 - len(byts)))
    w = ",".join(str(x) for x in wild) + "," + ",".join(["0"] * (16 - len(wild)))
    return "    { {%s},\n      {%s}, %d, %d, %d }" % (b, w, ln, doff, eoff)

def write_patterns_header(path, patterns, trio):
    L = []
    L.append("#ifndef PATTERNS_GENERATED_H")
    L.append("#define PATTERNS_GENERATED_H")
    L.append("")
    L.append("// GENERATED FILE - regenerate with rederive.py after game updates.")
    L.append("// Do not edit by hand; rederive.py overwrites this file.")
    L.append("// Requires windows.h (BYTE) to be included first.")
    L.append("")
    L.append("struct Pattern {")
    L.append("    BYTE bytes[16];")
    L.append("    bool wild[16];")
    L.append("    int len;")
    L.append("    int dispOff;  // offset of rip-relative disp32 within pattern (-1 = none)")
    L.append("    int endOff;   // offset of end of the rip-relative instruction within pattern")
    L.append("};")
    L.append("")
    comments = {"H": "Hard-ceiling global: clamp sites reading settings->hard ([rax+0x14]).",
                "S": "Soft-ceiling global: clamp sites reading settings->soft ([rax+0x10]).",
                "A": "Spawn-budget global: leaf returning global - [rcx+0x1c10]."}
    for role in ("H", "S", "A"):
        L.append("// " + comments[role])
        L.append("static const Pattern PATS_%s[] = {" % role)
        L.append(",\n".join(fmt_pattern(p) for p in patterns[role]))
        L.append("};")
        L.append("static const int PATS_%s_N = %d;" % (role, len(patterns[role])))
        L.append("")
    L.append("// Exact data trio (budget, hard, soft) in .data - regenerated from discovered values.")
    L.append("static const BYTE TRIO[12] = {%s};" % ",".join("0x%02X" % c for c in trio))
    L.append("")
    L.append("#endif")
    with open(path, "w", newline="\r\n") as f:
        f.write("\n".join(L) + "\n")

def write_expected_header(path, H, S, A):
    with open(path, "w", newline="\r\n") as f:
        f.write("#ifndef TEST_EXPECTED_H\r\n#define TEST_EXPECTED_H\r\n\r\n")
        f.write("// GENERATED FILE - written by rederive.py. Expected global RVAs for the harness.\r\n")
        f.write("#define EXPECTED_H 0x%X\r\n#define EXPECTED_S 0x%X\r\n#define EXPECTED_A 0x%X\r\n\r\n#endif\r\n" % (H, S, A))

# ----------------------------------------------------------------------------
# Detection (python port of the DLL scan logic)
# ----------------------------------------------------------------------------

def scan_pat(img, size, pat, out):
    byts, wild, ln, doff, eoff = pat
    first = byts[0]
    i = img.find(bytes([first]))
    while i != -1 and i + ln <= size:
        ok = True
        for j in range(1, ln):
            if not wild[j] and img[i + j] != byts[j]:
                ok = False
                break
        if ok:
            disp = struct.unpack_from("<i", img, i + doff)[0]
            tgt = i + eoff + disp
            if 0 <= tgt and tgt + 4 <= size and tgt not in out:
                out.append(tgt)
        i = img.find(bytes([first]), i + 1)

def detect(img, size, patterns, trio):
    """Returns dict role -> list of candidate RVAs, plus trio info."""
    res = {"H": [], "S": [], "A": []}
    for role in ("H", "S", "A"):
        for pat in patterns[role]:
            scan_pat(img, size, pat, res[role])
    trio_exact = []
    i = img.find(trio)
    while i != -1:
        trio_exact.append(i)
        i = img.find(trio, i + 1)
    trio_relaxed = []
    for i in range(4, size - 16, 4):
        d0, d1, d2 = struct.unpack_from("<III", img, i)
        if (5000 <= d0 <= 500000 and d0 % 1000 == 0 and
            5000 <= d1 <= 500000 and d1 % 1000 == 0 and
            5000 <= d2 <= 500000 and d2 % 1000 == 0 and
            struct.unpack_from("<I", img, i - 4)[0] == 1 and
            struct.unpack_from("<I", img, i + 12)[0] == 0):
            trio_relaxed.append(i)
    return res, trio_exact, trio_relaxed

def resolve(res, trio_exact, trio_relaxed):
    """Mirror of the DLL's resolveGlobal. Returns (H, S, A, status)."""
    def one(cands, off):
        if len(cands) > 1:
            return None, "conflict-code"
        code = cands[0] if cands else None
        trio = None
        if len(trio_exact) == 1:
            trio = trio_exact[0] + off
        elif len(trio_relaxed) == 1:
            trio = trio_relaxed[0] + off
        elif len(trio_exact) > 1 or len(trio_relaxed) > 1:
            return None, "trio?"
        if code is not None and trio is not None and code != trio:
            return None, "mismatch"
        if code is not None:
            return code, "code"
        if trio is not None:
            return trio, "trio"
        return None, "notfound"
    H, hs = one(res["H"], 4)
    S, ss = one(res["S"], 8)
    A, as_ = one(res["A"], 0)
    ok = H and S and A and hs != "conflict-code" and ss != "conflict-code" and as_ != "conflict-code"
    return (H, S, A), ok, (hs, ss, as_)

# ----------------------------------------------------------------------------
# Extended discovery (xref index + classification + pattern generation)
# ----------------------------------------------------------------------------

def build_xref_index(img, size, secs, cache_path):
    """Full .text decode -> list of (site, target, insn_len). Cached by exe fingerprint."""
    if os.path.exists(cache_path):
        try:
            raw = open(cache_path, "rb").read()
            n = struct.unpack_from("<I", raw, 0)[0]
            out = []
            for i in range(n):
                site, tgt, ln = struct.unpack_from("<IIH", raw, 4 + i * 10)
                out.append((site, tgt, ln))
            print("  xref cache loaded: %d refs" % len(out))
            return out
        except Exception:
            pass
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    from capstone.x86 import X86_OP_MEM, X86_REG_RIP
    text = next((s for s in secs if s["name"] == ".text"), None)
    if text is None:
        raise RuntimeError("no .text section")
    code = bytes(img[text["va"]:text["va"] + min(text["raw_size"], text["vsize"] or text["raw_size"])])
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    md.detail = True
    md.skipdata = True
    t0 = time.time()
    out = []
    for insn in md.disasm(code, text["va"]):
        if insn.id == 0:
            continue
        for op in insn.operands:
            if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP:
                tgt = insn.address + insn.size + op.mem.disp
                if 0 <= tgt < size:
                    out.append((insn.address, tgt, insn.size))
    print("  decoded .text in %.1fs: %d rip-relative refs" % (time.time() - t0, len(out)))
    with open(cache_path, "wb") as f:
        f.write(struct.pack("<I", len(out)))
        for site, tgt, ln in out:
            f.write(struct.pack("<IIH", site, tgt, ln))
    return out

def classify_role(img, sites, xrefs_by_target, md):
    """Vote a role (H/S/A) for a candidate global from its xref-site contexts."""
    from capstone.x86 import X86_OP_MEM, X86_REG_RAX, X86_REG_RCX
    votes = {"H": 0, "S": 0, "A": 0}
    for site, tgt, ln in sites:
        lo = max(0, site - 16)
        hi = min(len(img), site + ln + 24)
        seen = set()
        for insn in md.disasm(bytes(img[lo:hi]), lo):
            if insn.id == 0:
                continue
            if insn.address in seen:
                continue
            seen.add(insn.address)
            for op in insn.operands:
                if op.type != X86_OP_MEM:
                    continue
                if op.mem.base == X86_REG_RAX and op.mem.disp == 0x14:
                    votes["H"] += 1
                elif op.mem.base == X86_REG_RAX and op.mem.disp == 0x10:
                    votes["S"] += 1
                elif op.mem.base == X86_REG_RCX and op.mem.disp == 0x1C10 and insn.mnemonic == "sub":
                    votes["A"] += 1
    best = max(votes, key=votes.get)
    if votes[best] == 0:
        return None, votes
    others = [r for r in votes if r != best and votes[r] > 0]
    if others and votes[best] <= max(votes[r] for r in others):
        return None, votes  # tie / conflict
    return best, votes

def generate_pattern(img, site, insn_len):
    """Byte window around a rip-ref instruction, disp32 wildcarded."""
    start = max(0, site - 3)
    end = min(len(img), site + insn_len + 7, start + 16)
    byts = bytes(img[start:end])
    wild = [0] * len(byts)
    disp_off = (site - start) + insn_len - 4
    for k in range(disp_off, disp_off + 4):
        wild[k] = 1
    return (byts, wild, len(byts), disp_off, site - start + insn_len)

# ----------------------------------------------------------------------------
# Install helper (shared logic with build.py)
# ----------------------------------------------------------------------------

def install_dll(dll, root):
    """Copy dll to the Arma root under both names + refresh ..\\dll\\ copies.
    Returns True if every copy succeeded."""
    running = subprocess.run(["tasklist", "/FI", "IMAGENAME eq arma3_x64.exe"],
                             capture_output=True, text=True).stdout
    if "arma3_x64.exe" in running:
        print("    WARNING: game is running - root DLL files may be locked")
    targets = [os.path.join(root, n) for n in ("particle_uncap.dll", "particle_uncap_x64.dll")]
    dlls_dir = os.path.normpath(os.path.join(HERE, "..", "dll"))
    if os.path.isdir(dlls_dir):
        targets += [os.path.join(dlls_dir, n) for n in ("particle_uncap.dll", "particle_uncap_x64.dll")]
    ok = True
    for dst in targets:
        try:
            with open(dll, "rb") as fsrc, open(dst, "wb") as fdst:
                fdst.write(fsrc.read())
            print("    installed", dst)
        except PermissionError:
            ok = False
            print("    LOCKED:", dst, "- close the game and re-run")
    return ok

# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    force = "--force" in args
    no_install = "--no-install" in args
    exe_arg = args[args.index("--exe") + 1] if "--exe" in args else None
    root_arg = args[args.index("--root") + 1] if "--root" in args else None

    print("=== rederive.py ===")
    root = find_arma_root(exe_arg, root_arg)
    exe = exe_arg or (os.path.join(root, "arma3_x64.exe") if root else None)
    if not exe or not os.path.isfile(exe):
        print("ERROR: cannot locate arma3_x64.exe.")
        print("Searched: --root/--exe args, ARMA3_ROOT env, script location,")
        print("Steam registry + library folders, common default paths.")
        print("Use --root <Arma 3 folder> or --exe <path to arma3_x64.exe>.")
        return 1
    if root is None:
        root = os.path.dirname(os.path.abspath(exe))
    print("Arma 3 root:", root)
    print("exe:", exe)

    data, size_image, secs = load_pe(exe)
    img = build_image(data, size_image, secs)
    print("image: %d bytes, %d sections" % (size_image, len(secs)))

    hdr_path = os.path.join(HERE, "patterns_generated.h")
    exp_path = os.path.join(HERE, "test_expected.h")
    patterns, trio = parse_patterns_header(hdr_path)
    if patterns is None:
        print("no usable patterns_generated.h - using built-in defaults")
        patterns, trio = DEFAULT_PATTERNS, DEFAULT_TRIO

    print("\n[1] current detection")
    res, trio_exact, trio_relaxed = detect(img, size_image, patterns, trio)
    (H, S, A), ok, statuses = resolve(res, trio_exact, trio_relaxed)
    print("    H=%s S=%s A=%s  (%s)" % (hex(H) if H else None, hex(S) if S else None,
                                          hex(A) if A else None, statuses))

    if ok and not force:
        print("    -> current patterns still valid; nothing to rederive.")
        print("    (use --force to run full rediscovery anyway, or build.py to just rebuild)")
        return 0

    print("\n[2] extended discovery%s" % (" (forced)" if force and ok else ""))
    fp = hashlib.sha1(data[:1000000]).hexdigest()[:12] + "_%d_%d" % (len(data), int(os.path.getmtime(exe)))
    cache = os.path.join(HERE, "xrefs_cache_%s.bin" % fp)
    xrefs = build_xref_index(img, size_image, secs, cache)

    from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    md.detail = True
    md.skipdata = True

    wranges = writable_ranges(secs)
    targets = {}
    for site, tgt, ln in xrefs:
        if in_ranges(tgt, wranges):
            targets.setdefault(tgt, []).append((site, tgt, ln))
    print("    xref targets in writable sections: %d" % len(targets))

    # trio clustering: 3 consecutive dwords, all xref targets
    cands = sorted(targets.keys())
    cset = set(cands)
    trios = [c for c in cands if c + 4 in cset and c + 8 in cset]
    # plus value-based trios
    for t in trio_exact + trio_relaxed:
        if t not in trios:
            trios.append(t)
    print("    trio candidates: %d" % len(trios))
    if not trios:
        print("ERROR: no trio candidates - manual RE needed")
        return 1

    # classify + score each trio
    best = None
    for t in trios:
        roles = {}
        votes_all = {}
        ok_roles = True
        for off in (0, 4, 8):
            addr = t + off
            sites = targets.get(addr, [])
            role, votes = classify_role(img, sites, targets, md)
            votes_all[addr] = votes
            if role is None:
                ok_roles = False
                break
            roles[addr] = role
        # role assignment must match adjacency semantics: A=t, H=t+4, S=t+8
        if ok_roles:
            assigned = (roles.get(t), roles.get(t + 4), roles.get(t + 8))
            if assigned == ("A", "H", "S"):
                score = 0
                # value plausibility from disk where raw
                for off in (0, 4, 8):
                    v = struct.unpack_from("<I", img, t + off)[0]
                    if 5000 <= v <= 500000 and v % 1000 == 0:
                        score += 1
                print("    trio %s: roles OK (A/H/S), value score %d/3" % (hex(t), score))
                if best is None or score > best[0]:
                    best = (score, t)
        # failed/mismatched candidates are skipped silently (dozens of decoys are normal)

    if best is None:
        print("ERROR: no unambiguous trio - manual RE needed")
        return 1
    score, t = best
    A, H, S = t, t + 4, t + 8
    print("\n[3] derived globals: A=0x%X H=0x%X S=0x%X (score %d/3)" % (A, H, S, score))

    # pattern generation from classified sites
    print("\n[4] generating patterns")
    new_patterns = {}
    for role, addr in (("H", H), ("S", S), ("A", A)):
        sites = targets.get(addr, [])
        scored = []
        for site, tgt, ln in sites:
            role2, votes = classify_role(img, [(site, tgt, ln)], targets, md)
            if role2 != role:
                continue
            # prefer clamp-shaped windows (cmp/cmovl present)
            lo = max(0, site - 16); hi = min(len(img), site + ln + 24)
            window_txt = " ".join(i.mnemonic for i in md.disasm(bytes(img[lo:hi]), lo) if i.id != 0)
            shape = 1 if ("cmp" in window_txt or "cmov" in window_txt) else 0
            scored.append((shape, site, ln))
        scored.sort(key=lambda x: -x[0])
        pats = []
        for shape, site, ln in scored[:2]:
            pats.append(generate_pattern(img, site, ln))
            print("    %s: pattern from site 0x%X (insn len %d, shape %d)" % (role, site, ln, shape))
        if not pats:
            print("ERROR: no usable sites for role %s - manual RE needed" % role)
            return 1
        new_patterns[role] = pats

    # trio bytes from discovered values
    new_trio = b"".join(struct.pack("<I", struct.unpack_from("<I", img, t + off)[0]) for off in (0, 4, 8))

    print("\n[5] writing headers")
    write_patterns_header(hdr_path, new_patterns, new_trio)
    write_expected_header(exp_path, H, S, A)
    print("    wrote", os.path.basename(hdr_path), "and", os.path.basename(exp_path))

    print("\n[6] rebuild + harness test")
    dll = os.path.join(HERE, "particle_uncap.dll")
    harness_src = os.path.join(HERE, "test_cap_v2.cpp")
    harness = os.path.join(HERE, "test_cap_v2.exe")
    zig = [sys.executable, "-m", "ziglang", "c++", "-target", "x86_64-windows-gnu", "-O2"]
    r = subprocess.run(zig + ["-shared", "-o", dll, os.path.join(HERE, "particle_uncap.cpp")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("ERROR: DLL build failed (is ziglang installed? pip install ziglang):\n" + r.stderr[-2000:])
        return 1
    r = subprocess.run(zig + ["-o", harness, harness_src], capture_output=True, text=True)
    if r.returncode != 0:
        print("ERROR: harness build failed:\n" + r.stderr[-2000:]); return 1
    r = subprocess.run([harness, exe], capture_output=True, text=True)
    print(r.stdout)
    if r.returncode != 0:
        print("ERROR: harness FAILED - generated patterns rejected; installed DLL untouched")
        return 1
    print("    harness PASS")

    if no_install:
        print("\n[7] install skipped (--no-install). DLL at", dll)
        return 0

    print("\n[7] install")
    if not install_dll(dll, root):
        return 1
    print("\nDONE. Relaunch the game and run:  \"particle_uncap\" callExtension \"report\"")
    return 0

if __name__ == "__main__":
    sys.exit(main())
