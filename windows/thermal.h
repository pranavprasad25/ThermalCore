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
#define HOT_C 75.0f
#define GAP_C 6.0f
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
    DWORD thread;
    int source, destination;
    ULONGLONG duration;
} Candidate;
BOOL read_sample(Sample *s, wchar_t *status, size_t capacity);
int cooler_allowed(const Sample *s, int from, DWORD_PTR mask);
int cooler_lane(const Sample *s, int from);
DWORD sample_switches(const Sample *s, HANDLE quit, Candidate *winner, DWORD watch, int destination, BOOL *observed);
void schedule_hotspot(const Sample *s, HANDLE quit, wchar_t *message, size_t capacity, int *source, int *destination);
