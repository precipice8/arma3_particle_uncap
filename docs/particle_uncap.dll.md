# particle_uncap.dll — extension reference

x64 Arma 3 extension (`RVExtension` export) that removes the engine's hardcoded
particle-cap ceilings. Loaded via `callExtension` as `"particle_uncap"` — the x64 game
loads `particle_uncap_x64.dll`, so both file names must exist in the Arma 3 root.

Tested against arma3_x64.exe build **2.22.0.154258**. Source: `src\particle_uncap.cpp`.

## Commands

| Call | Effect |
|---|---|
| `"particle_uncap" callExtension ""` | Sets all three cap globals to 1,000,000,000 (removes every ceiling). Effective cap becomes the config value. |
| `"particle_uncap" callExtension "cap 100000"` | Sets hard + soft globals to 100000 (clamped to 1000..100,000,000) and the budget global to 1e9. Effective cap = min(config, 100000). |
| `"particle_uncap" callExtension "report"` | Dry run: scans and reports what it found, **writes nothing**. |

## Output format

```
H=244e584:18000>100000 S=244e588:16000>100000 A=244e580:19000>1000000000 patched=3 skipped=0
```

- `H` / `S` / `A` = hard ceiling / soft ceiling / spawn-budget global
- `244e584` etc. = **RVA** (offset from the exe base) of the global
- `18000>100000` = old value > new value
- `patched=3 skipped=0` = how many globals were written / skipped
- `report` output shows `H=244e584:18000(code)` — value plus which detection method found it

## How it works

Instead of fixed addresses (which break every game update), the DLL pattern-scans the
loaded exe image at runtime and resolves the globals three independent ways:

1. **Clamp code patterns** — the `min(settings->limit, global)` instruction sequences in
   the enforcement function, resolving each global's address from the instruction's
   rip-relative displacement:
   - `H1`/`H2`: `mov edx/ecx,[rax+0x14]; mov eax,[rip+g]; cmp; cmovl` (hard global)
   - `S1`: same shape with `[rax+0x10]` (soft global)
   - `A1`: `mov eax,[rip+g]; sub eax,[rcx+0x1c10]; ret` (budget leaf)
2. **Exact data trio** — the consecutive dwords `19000, 18000, 16000` in `.data`.
3. **Relaxed trio** — any three consecutive round-thousand dwords in [5000, 500000]
   with the expected fingerprint (dword before == 1, dword after == 0), so it survives
   BI changing the numbers.

The methods are cross-checked: if they disagree (`mismatch`), or a method finds
multiple distinct candidates (`conflict-code`), that global is **not written**.

Reference build layout: globals at RVA `0x244e580` (19000 budget), `0x244e584` (18000
hard), `0x244e588` (16000 soft); enforcement function RVA `0x13f3580`.

## Safety / fail-safes

- Host guard: refuses to run unless the host module is ≥ 32 MB with a valid MZ header
  (protects against being loaded into the wrong process).
- Writes only when all detection methods agree on a single address.
- Value plausibility check (current value must be in [100, 1e9]) before writing.
- `IsBadReadPtr` / `IsBadWritePtr` checks around every access.
- Failure statuses (written into the output string, nothing written for that global):
  `notfound`, `conflict-code`, `mismatch`, `trio?`, `badaddr`, `odd(<value>)`, `nowrite`.

## After a game update

1. Run `"particle_uncap" callExtension "report"`.
2. If it reports `patched`-style output with sensible RVAs, apply with `""` or `cap N`.
3. If it shows `notfound` / `conflict` / `mismatch`, the update moved the code enough
   that the patterns need refreshing — the DLL has written nothing (cap stays vanilla
   18000, no crash risk). See `DEBUGGING.md` for the re-derivation tooling.

## Build

```
python -m ziglang c++ -target x86_64-windows-gnu -shared -O2 -o particle_uncap.dll particle_uncap.cpp
```

(Test harness: `test_cap.cpp` builds the exe image layout in memory and runs the same
scan/resolve/apply logic against it — all checks must PASS before installing.)
