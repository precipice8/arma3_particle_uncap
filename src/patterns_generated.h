#ifndef PATTERNS_GENERATED_H
#define PATTERNS_GENERATED_H

// GENERATED FILE — regenerate with rederive.py after game updates.
// Do not edit by hand; rederive.py overwrites this file.
// Requires windows.h (BYTE) to be included first.

struct Pattern {
    BYTE bytes[16];
    bool wild[16];
    int len;
    int dispOff;  // offset of rip-relative disp32 within pattern (-1 = none)
    int endOff;   // offset of end of the rip-relative instruction within pattern
};

// Hard-ceiling global: clamp sites reading settings->hard ([rax+0x14]).
static const Pattern PATS_H[] = {
    { {0x8B,0x50,0x14,0x8B,0x05,0,0,0,0,0x3B,0xD0,0x0F,0x4C,0xC2},
      {0,0,0,0,0,1,1,1,1,0,0,0,0,0}, 14, 5, 9 },
    { {0x8B,0x48,0x14,0x8B,0x05,0,0,0,0,0x3B,0xC8,0x0F,0x4C,0xC1},
      {0,0,0,0,0,1,1,1,1,0,0,0,0,0}, 14, 5, 9 },
};
static const int PATS_H_N = 2;

// Soft-ceiling global: clamp sites reading settings->soft ([rax+0x10]).
static const Pattern PATS_S[] = {
    { {0x8B,0x48,0x10,0x8B,0x05,0,0,0,0,0x3B,0xC8,0x0F,0x4C,0xC1},
      {0,0,0,0,0,1,1,1,1,0,0,0,0,0}, 14, 5, 9 },
};
static const int PATS_S_N = 1;

// Spawn-budget global: leaf returning global - [rcx+0x1c10].
static const Pattern PATS_A[] = {
    { {0x8B,0x05,0,0,0,0,0x2B,0x81,0x10,0x1C,0x00,0x00,0xC3},
      {0,0,1,1,1,1,0,0,0,0,0,0,0}, 13, 2, 6 },
};
static const int PATS_A_N = 1;

// Exact data trio (budget, hard, soft) in .data — regenerated from discovered values.
static const BYTE TRIO[12] = {0x38,0x4A,0x00,0x00,0x50,0x46,0x00,0x00,0x80,0x3E,0x00,0x00};

#endif
