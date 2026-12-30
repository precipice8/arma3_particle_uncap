# arma3_particle_uncap (b0s particle uncap)

Raises Arma 3's hardcoded concurrent-particle ceiling (~18,000) and lets you set the
cap live from a CBA slider in-game.

Tested on **2.22.0.154258** (profiling branch) and **2.22.0.154089** (main branch) —
the DLL locates the cap globals by pattern scan, so it ports across builds and branches.

## Disclaimer

This tool patches the game process **in memory** (it never modifies any files on disk;
the patch resets on every game restart). It is intended for **single-player and private
servers without anti-cheat** (e.g. no BattlEye). Do not use it on anti-cheat-protected
servers — memory modifications may be detected and can get you banned. Use at your own
risk. Not affiliated with or endorsed by Bohemia Interactive.

## What it does

The ~18k particle cap is enforced by the engine in code, not just config: the particle
manager clamps the configured limit against three hardcoded globals (18000 hard ceiling,
16000 soft ceiling, 19000 spawn budget). This project removes those ceilings with three
cooperating parts:

1. **Config override** (`addons/b0s_particle_uncap/config.cpp`) — overrides
   `CfgVideoOptions >> Particles >> VeryHigh` with soft/hard = 1,000,000.
   `requiredAddons` includes `A3_Ui_F` so this addon loads *after* vanilla `ui_f`
   (the sole vanilla definer of that class) and the override wins the config merge.
2. **particle_uncap.dll** (Arma 3 root) — on mission start, pattern-scans the game
   image, locates the three cap globals, and raises them. Fails safe: writes nothing
   when detection is ambiguous, never crashes the game.
3. **CBA slider** (optional) — "Particle cap" in Addon Options calls the DLL's
   `cap <value>` command, setting the hard/soft globals live. Without CBA the mod
   still works: it applies a fixed 64000 cap at mission start.

**Effective cap = min(config value, slider value).** The config side is set to
1,000,000, so the slider is the effective limit across its whole range.

## Requirements

- Arma 3 x64
- `particle_uncap.dll` **and** `particle_uncap_x64.dll` in the Arma 3 root folder
  (next to `arma3_x64.exe`) — the x64 game loads the `_x64` variant
- **CBA_A3** only for the in-game slider (optional). Default limit is 64k

## Installation (prebuilt binaries included)

1. Copy this folder to `Arma 3\mods\particle_uncap`
2. Copy `dll\particle_uncap.dll` and `dll\particle_uncap_x64.dll` to the Arma 3 root
3. Enable **b0s particle uncap** in the launcher and launch

No special load order is needed against vanilla (the `A3_Ui_F` requirement handles it).

## Usage

- **ESC → Addon Options → category "b0s particle uncap" → "Particle cap" slider**
  (5000–200000, default 64000). Changes apply immediately — no restart needed.
- Debug console equivalents:

  ```sqf
  "particle_uncap" callExtension "report"      // dry-run scan, writes nothing
  "particle_uncap" callExtension "cap 100000"  // set cap to 100000
  "particle_uncap" callExtension ""            // remove ceilings entirely (1e9)
  ```

## Building from source

Requirements: Python 3 + `pip install ziglang`. zig c++ cross-compiles the Windows
x64 target, so this also works on Linux/macOS.

    python src/build.py              # compile + install (auto-detects the Arma 3 folder)
    python src/build.py --no-install # compile only
    python src/build.py --root PATH  # explicit Arma 3 root folder

`build.py` compiles `src/particle_uncap.cpp` with the detection patterns from
`src/patterns_generated.h` and installs the result to the Arma 3 root under both
names (close the game first — loaded DLLs are locked), refreshing the `dll/`
copies. The Arma 3 folder is auto-detected via the script location, Steam registry
and library folders — no hardcoded paths.

## After an Arma update

The DLL re-locates the cap globals by pattern scan instead of fixed addresses, so most
updates just work. If an update changed the code enough that `report` shows
`notfound`/`conflict`, the DLL safely writes nothing (cap returns to vanilla 18000).
The fix is one command (needs `pip install capstone ziglang`, game closed):

    python src/rederive.py

It rediscovers the globals from the new exe (full `.text` decode, rip-relative xref
index, trio clustering in writable sections, code-context classification), regenerates
`src/patterns_generated.h` + `src/test_expected.h`, rebuilds the DLL and the test
harness, runs the harness against the new exe, and installs only if the harness passes.
If discovery is ambiguous it aborts without touching the installed DLL.
See `docs/DEBUGGING.md` section 4 for details and options (`--force`, `--no-install`,
`--root`, `--exe`).

## Repository layout

    mod.cpp                 mod metadata ("b0s particle uncap")
    addons/                 the Arma addon (loose folder + packed PBO, identical content)
    dll/                    prebuilt extension binaries (both names) + README
    docs/                   DLL reference + debugging guide
    src/                    build kit: DLL source, patterns, harness, build.py, rederive.py

With `-filePatching` the loose addon folder wins over the PBO, so config edits take
effect without repacking.

## Docs

- `docs/particle_uncap.dll.md` — extension command reference, output format, fail-safe statuses
- `docs/DEBUGGING.md` — startup log lines, console checks, failure modes, update procedure

## License

See `LICENSE`.
