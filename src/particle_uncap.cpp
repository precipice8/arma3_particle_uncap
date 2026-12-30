#include <windows.h>
#include <stdio.h>
#include <string.h>

// particle_uncap - runtime pattern-scanning particle cap control for Arma 3 x64.
// Survives exe updates that shift code/data: locates the cap globals by scanning
// the loaded image for (a) the min()-clamp code that references them, and
// (b) the cap value trio in .data. Fails safe (writes nothing) when ambiguous.
//
// Detection patterns live in patterns_generated.h (GENERATED — regenerate with
// rederive.py after game updates; do not edit patterns by hand).
//
// Reference build 2.22.0.154258: globals at RVA 0x244e580=19000 (spawn budget),
// 0x244e584=18000 (hard cap), 0x244e588=16000 (soft cap). Enforcement func
// 0x13f3580 computes effective = min(settings->hard/soft, global).
//
// Usage:
//   "particle_uncap" callExtension ""             -> remove ceilings (all globals -> 1e9)
//   "particle_uncap" callExtension "cap 100000"   -> set hard/soft globals to 100000,
//                                                     budget global to 1e9 (cap = min(config, 100000))
//   "particle_uncap" callExtension "report"       -> dry run: show findings, write nothing

#include "patterns_generated.h"

static const int UNCAP = 1000000000;
static const int CAP_MIN = 1000;
static const int CAP_MAX = 100000000;
typedef struct { LPVOID lpBaseOfDll; DWORD SizeOfImage; LPVOID EntryPoint; } MODULEINFO_L;

static unsigned rd32(const BYTE* p) { unsigned v; memcpy(&v, p, 4); return v; }

static void addCand(size_t* arr, int* n, size_t v) {
    for (int i = 0; i < *n; i++) if (arr[i] == v) return;
    if (*n < 8) arr[(*n)++] = v;
    else *n = 9; // overflow signals conflict
}

static void scanPat(const BYTE* img, size_t size, const Pattern& P, size_t* arr, int* n) {
    for (size_t i = 0; i + P.len <= size; i++) {
        bool ok = true;
        for (int j = 0; j < P.len; j++) {
            if (!P.wild[j] && img[i + j] != P.bytes[j]) { ok = false; break; }
        }
        if (!ok) continue;
        int disp = *(const int*)(img + i + P.dispOff);
        long long tgt = (long long)i + P.endOff + disp;
        if (tgt >= 0 && (unsigned long long)tgt + 4 <= size) addCand(arr, n, (size_t)tgt);
    }
}

struct Scan {
    size_t h[8]; int hn;
    size_t s[8]; int sn;
    size_t a[8]; int an;
    size_t trioExact; bool hasTrioExact; bool trioExactConflict;
    size_t trioR[8]; int trn;
    Scan() : hn(0), sn(0), an(0), trioExact(0), hasTrioExact(false), trioExactConflict(false), trn(0) {}
};

static void scanImage(const BYTE* img, size_t size, Scan& R) {
    for (int i = 0; i < PATS_H_N; i++) scanPat(img, size, PATS_H[i], R.h, &R.hn);
    for (int i = 0; i < PATS_S_N; i++) scanPat(img, size, PATS_S[i], R.s, &R.sn);
    for (int i = 0; i < PATS_A_N; i++) scanPat(img, size, PATS_A[i], R.a, &R.an);
    for (size_t i = 0; i + 12 <= size; i++) {
        if (memcmp(img + i, TRIO, 12) == 0) {
            if (R.hasTrioExact && R.trioExact != i) R.trioExactConflict = true;
            else { R.trioExact = i; R.hasTrioExact = true; }
        }
    }
    for (size_t i = 4; i + 16 <= size; i += 4) {
        unsigned d0 = rd32(img + i), d1 = rd32(img + i + 4), d2 = rd32(img + i + 8);
        if (d0 >= 5000 && d0 <= 500000 && d0 % 1000 == 0 &&
            d1 >= 5000 && d1 <= 500000 && d1 % 1000 == 0 &&
            d2 >= 5000 && d2 <= 500000 && d2 % 1000 == 0 &&
            rd32(img + i - 4) == 1 && rd32(img + i + 12) == 0) {
            addCand(R.trioR, &R.trn, i);
        }
    }
}

// Resolve one global. codeArr/codeN: candidates from clamp-code patterns.
// trioBase: address of trio start (A=trioBase, H=+4, S=+8) or 0.
// off: 0 for A, 4 for H, 8 for S. Returns 0 if unresolved/ambiguous.
static size_t resolveGlobal(const size_t* codeArr, int codeN, size_t trioBase, int off, bool trioConflict, const char** src, bool* bad) {
    *bad = false; *src = "";
    if (codeN > 1) { *bad = true; *src = "conflict-code"; return 0; }
    size_t code = codeN == 1 ? codeArr[0] : 0;
    size_t trio = trioBase ? trioBase + off : 0;
    if (code && trio && code != trio) { *bad = true; *src = "mismatch"; return 0; }
    if (code) { *src = "code"; return code; }
    if (trio) { *src = trioConflict ? "trio?" : "trio"; if (trioConflict) *bad = true; return trioConflict ? 0 : trio; }
    *src = "notfound";
    return 0;
}

struct CapTargets { int h, s, a; };

// Scans, resolves, and (unless reportOnly) writes the target values.
// Returns via buf a human-readable status string.
static void applyCap(BYTE* img, size_t size, const CapTargets& T, bool reportOnly, char* buf, size_t bufsz) {
    Scan R;
    scanImage(img, size, R);

    size_t trioRBase = (R.trn == 1) ? R.trioR[0] : 0;
    size_t trioBase = R.hasTrioExact ? R.trioExact : trioRBase;
    bool trioConflict = R.trioExactConflict || R.trn > 1;

    const char *hSrc, *sSrc, *aSrc;
    bool hBad, sBad, aBad;
    size_t H = resolveGlobal(R.h, R.hn, trioBase, 4, trioConflict, &hSrc, &hBad);
    size_t S = resolveGlobal(R.s, R.sn, trioBase, 8, trioConflict, &sSrc, &sBad);
    size_t A = resolveGlobal(R.a, R.an, trioBase, 0, trioConflict, &aSrc, &aBad);

    int pos = 0;
    pos += snprintf(buf + pos, bufsz - pos, "%s", reportOnly ? "report " : "");
    struct { const char* tag; size_t addr; bool bad; const char* src; int target; } G[3] = {
        { "H", H, hBad, hSrc, T.h }, { "S", S, sBad, sSrc, T.s }, { "A", A, aBad, aSrc, T.a }
    };
    int patched = 0, skipped = 0;
    for (int i = 0; i < 3; i++) {
        if (G[i].bad || !G[i].addr) {
            pos += snprintf(buf + pos, bufsz - pos, "%s=%s ", G[i].tag, G[i].bad ? G[i].src : "notfound");
            skipped++;
            continue;
        }
        if (G[i].addr % 4 || IsBadReadPtr((void*)(img + G[i].addr), 4)) {
            pos += snprintf(buf + pos, bufsz - pos, "%s=badaddr ", G[i].tag);
            skipped++;
            continue;
        }
        int* p = (int*)(img + G[i].addr);
        int v = *p;
        bool plausible = (v >= 100 && v <= UNCAP);
        if (!plausible) {
            pos += snprintf(buf + pos, bufsz - pos, "%s=%llx:odd(%d) ", G[i].tag, (unsigned long long)G[i].addr, v);
            skipped++;
            continue;
        }
        if (!reportOnly) {
            if (IsBadWritePtr(p, 4)) {
                pos += snprintf(buf + pos, bufsz - pos, "%s=%llx:nowrite ", G[i].tag, (unsigned long long)G[i].addr);
                skipped++;
                continue;
            }
            *p = G[i].target;
            patched++;
            pos += snprintf(buf + pos, bufsz - pos, "%s=%llx:%d>%d ", G[i].tag, (unsigned long long)G[i].addr, v, *p);
        } else {
            pos += snprintf(buf + pos, bufsz - pos, "%s=%llx:%d(%s) ", G[i].tag, (unsigned long long)G[i].addr, v, G[i].src);
        }
    }
    if (!reportOnly) {
        pos += snprintf(buf + pos, bufsz - pos, "patched=%d skipped=%d", patched, skipped);
    }
}

static void finish(char* output, int outputSize, const char* s) {
    int n = (int)strlen(s);
    if (n >= outputSize) n = outputSize - 1;
    memcpy(output, s, n);
    output[n] = 0;
}

extern "C" __declspec(dllexport) void RVExtension(char* output, int outputSize, const char* function) {
    if (outputSize <= 0) return;
    output[0] = 0;
    char buf[256];
    const char* fn = function ? function : "";

    bool reportOnly = strstr(fn, "report") != NULL;
    CapTargets T = { UNCAP, UNCAP, UNCAP };
    if (strncmp(fn, "cap ", 4) == 0) {
        int v = atoi(fn + 4);
        if (v < CAP_MIN) v = CAP_MIN;
        if (v > CAP_MAX) v = CAP_MAX;
        T.h = v; T.s = v; T.a = UNCAP;
    }

    HMODULE base = GetModuleHandleA(NULL);
    if (!base) { finish(output, outputSize, "err nomodule"); return; }
    typedef BOOL (WINAPI *GMIT)(HANDLE, HMODULE, MODULEINFO_L*, DWORD);
    GMIT gmi = (GMIT)GetProcAddress(GetModuleHandleA("kernel32.dll"), "K32GetModuleInformation");
    MODULEINFO_L mi; memset(&mi, 0, sizeof(mi));
    DWORD size = 0;
    if (gmi) { gmi(GetCurrentProcess(), base, &mi, sizeof(mi)); size = mi.SizeOfImage; }
    if (size < 0x2000000) {
        snprintf(buf, sizeof(buf), "err host size=%lu", (unsigned long)size);
        finish(output, outputSize, buf); return;
    }
    BYTE* img = (BYTE*)base;
    if (img[0] != 'M' || img[1] != 'Z') { finish(output, outputSize, "err mz"); return; }

    applyCap(img, size, T, reportOnly, buf, sizeof(buf));
    finish(output, outputSize, buf);
}
