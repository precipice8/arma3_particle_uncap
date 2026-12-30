# Debugging guide — b0s particle uncap

Everything below assumes the debug console (or a script) and the RPT log at
`%LOCALAPPDATA%\Arma 3\Arma3_x64_<timestamp>.rpt`.

## 1. Normal startup log lines (what "working" looks like)

```sqf
"particle_uncap" callExtension "report"
```

RPT should contain, in order:

```
CallExtension loaded: particle_uncap (...\Arma 3\particle_uncap_x64.dll) [] []
"[b0s_particle_uncap] preInit uncap: H=244e584:18000>1000000000 S=244e588:16000>1000000000 A=244e580:19000>1000000000 patched=3 skipped=0"
"[b0s_particle_uncap] postInit uncap: ... patched=3 skipped=0"
"[b0s_particle_uncap] CBA slider registered"
"[b0s_particle_uncap] applied cap 64000: H=...>64000 S=...>64000 A=... patched=3 skipped=0"
"[b0s_particle_uncap] slider cap 64000 -> ..."        (CBA on-change, once at mission start)
```

- `patched=3 skipped=0` — all three ceilings found and written.
- The RVAs (`244e584` etc.) are build-specific; they change when the game updates.
- Slider drags log `slider cap <value> -> ...` lines.

## 2. Console checks

```sqf
// config side — expect 1e+06 (1000000) and 1000:
getNumber (configFile >> "CfgVideoOptions" >> "Particles" >> "VeryHigh" >> "particlesHardLimit")
getNumber (configFile >> "CfgVideoOptions" >> "Particles" >> "VeryHigh" >> "particlesSoftLimit")
getNumber (configFile >> "CfgVideoOptions" >> "Particles" >> "VeryHigh" >> "numFullSizeParticles")

// is our config in the merged config at all:
isClass (configFile >> "CfgPatches" >> "b0s_particle_uncap")
getText  (configFile >> "CfgPatches" >> "b0s_particle_uncap" >> "name")   // "b0s particle uncap"

// did our CfgFunctions register:
!isNil "b0s_puncap_fnc_preInit"

// engine side — dry-run scan, then apply:
"particle_uncap" callExtension "report"
"particle_uncap" callExtension "cap 100000"
"particle_uncap" callExtension "report"   // verify: H/S should now read 100000
```

`numFullSizeParticles` is the discriminator: vanilla = 120, this mod = 1000.
If it reads 120, our `VeryHigh` class properties are not merged at all.

## 3. Failure modes

| Symptom | Meaning | Fix |
|---|---|---|
| `getNumber ... particlesHardLimit` returns **18000** | Config override not winning the merge | Check the mod is enabled; check `requiredAddons` includes `A3_Ui_F` (without it the addon can load *before* ui_f and vanilla overrides you). See README. |
| `getNumber` returns **1e+06** but cap still ~18000 | DLL not applied | RPT: look for `CallExtension loaded: particle_uncap` and `patched=3`. If missing, the DLLs are not in the Arma root or failed to load. Run `report` manually. |
| `report` shows `notfound` | Patterns didn't match (usually after a game update) | DLL wrote nothing (safe). Patterns need re-deriving — see section 4. |
| `report` shows `conflict-code` / `mismatch` / `trio?` | Detection methods disagree (update changed code layout) | Same as above — safe no-write. |
| `report` shows `odd(<n>)` | Found address holds an implausible value | Update changed data layout; re-derive. |
| Slider moves but `report` unchanged | On-change script not firing or extension not loaded | Check RPT for `slider cap` lines and `CallExtension loaded`. |
| Mod missing from Addon Options | CBA absent, or postInit didn't run | Check RPT for `[b0s_particle_uncap] postInit` / `CBA slider registered`. |
| `CallExtension loaded` line absent | DLL not in Arma root, or wrong name | Need both `particle_uncap.dll` and `particle_uncap_x64.dll` next to `arma3_x64.exe`. |

## 4. After an Arma update (pattern re-derivation)

The DLL finds the cap globals by pattern scan, so most updates "just work" — the same
patterns were verified on two different builds (2.22.0.154258 profiling and
2.22.0.154089 main), resolving the globals at different RVAs each time via code
match + data-trio agreement. When an update changes the enforcement code enough
that `report` shows `notfound`/`conflict`/`mismatch`:

1. Close the game (loaded DLLs are locked).
2. Run the one-command rederivation tool (Python 3 with `capstone` + `ziglang` —
   `pip install capstone ziglang`):

       cd <Arma 3>\mods\particle_uncap\src
       python rederive.py

   The Arma 3 folder is auto-detected (script location, Steam registry, library
   folders); use `--root PATH` or `--exe PATH` to override.
   What it does:
   - validates the current patterns against the exe (exits early if still valid);
   - otherwise (or with `--force`) runs full rediscovery: decodes `.text`, indexes
     rip-relative xrefs (cached next to the script), clusters candidate global trios
     in writable sections, and classifies each candidate by disassembling its xref
     sites (`[rax+0x14]` context = hard ceiling, `[rax+0x10]` = soft ceiling,
     `sub eax,[rcx+0x1c10]; ret` leaf = spawn budget). Ambiguous candidates are
     rejected; if nothing unambiguous remains, the tool aborts without touching the
     installed DLL.
   - regenerates `patterns_generated.h` + `test_expected.h`, rebuilds the DLL and the
     test harness with zig, and runs the harness against the new exe;
   - installs to the Arma root as both `particle_uncap.dll` and
     `particle_uncap_x64.dll` (and refreshes `dll\` copies) only if the harness PASSes.
   Options: `--force` (always rediscover), `--no-install` (derive + test only),
   `--root PATH` / `--exe PATH`. Verified end-to-end on build 2.22.0.154089:
   rediscovered A=0x20C2D80 H=0x20C2D84 S=0x20C2D88 from scratch, harness PASS.
3. Relaunch and check `"particle_uncap" callExtension "report"`.

If rediscovery aborts as ambiguous, manual RE is needed (full `.text` disassembly +
xref analysis with capstone/pefile against the new exe).

Until the patterns are refreshed the DLL writes nothing and the cap stays at the
vanilla 18000 — by design, never a crash. To just rebuild and reinstall the DLL
without re-deriving patterns, use `python build.py` in the same folder.

## 5. Reverting / disabling

- Disable the mod in the launcher → no config override, no extension calls.
- The DLL is inert unless called; the memory patch resets on every game restart.
- Nothing on disk is modified by the patch (exe and PBOs untouched), so a Steam
  verify changes nothing.

## 6. File locations

```
<Arma 3 root>\particle_uncap.dll, particle_uncap_x64.dll   the extension (both names needed)
<Arma 3 root>\particle_uncap.README.txt                   pointer to the docs
<Arma 3 root>\mods\particle_uncap\                        the addon (README.md, dll\, docs\, src\)
%LOCALAPPDATA%\Arma 3\Arma3_x64_*.rpt                     logs ([b0s_particle_uncap] lines)
```

The `src\` kit is self-contained and auto-detects the Arma 3 folder (script location,
Steam registry, library folders) — it works on any PC with Python 3 plus
`pip install capstone ziglang`. `build.py` compiles + installs the DLL;
`rederive.py` additionally re-derives the patterns after a game update.
