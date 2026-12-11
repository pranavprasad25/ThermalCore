#pragma once
#define UNICODE
#define _UNICODE
#ifdef _WIN32_WINNT
#undef _WIN32_WINNT
#endif
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <wchar.h>
#define LANES 64
#define HOT_C 85
#define DEST_LIMIT_C 85
#define GAP_C 8
#define SAMPLE_MS 2000
#define HOT_SAMPLE_MS 1000
#define DWELL_MS 7000
#define MAX_SAMPLE_GAP_MS 3500
#define RETRY_MS 30000
typedef struct {
    ULONG set_id;
    BYTE core, tier;
    BOOL present, available;
} Lane;
typedef struct {
    Lane lane[LANES];
    float temp[LANES];
    DWORD load[LANES];
    float mhz[LANES], watts;
    int cores;
} Sample;
typedef struct {
    ULONGLONG last, since[LANES];
    uint64_t tracking;
    Lane identity[LANES];
} HeatHistory;
/* Passing NULL breaks continuity for every sensor. Returns eligible source lanes. */
uint64_t sustained_heat(HeatHistory *history, const Sample *s, ULONGLONG now);
BOOL same_lane(Lane a, Lane b);
typedef struct {
    DWORD thread;
    int source, destination;
    ULONGLONG duration;
} Candidate;
BOOL read_sample(Sample *s, wchar_t *status, size_t capacity);
int cooler_allowed(const Sample *s, int from, DWORD_PTR mask);
int cooler_lane(const Sample *s, int from);
BOOL trace_installed(void);
DWORD sample_switches(uint64_t hot, HANDLE quit, Candidate *winner, DWORD watch, int destination, BOOL *observed);
void schedule_hotspot(const Sample *s, HeatHistory *history, uint64_t hot, HANDLE quit,
                      wchar_t *message, size_t capacity, int *source, int *destination);
