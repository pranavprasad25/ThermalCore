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
/* Zen CurTmp register, in eighths of a degree, with a selectable range. */
static inline float ryzen_control_temperature(uint32_t raw) {
    if (!raw || raw==UINT32_MAX) return 0;
    float c=(raw>>21)*0.125f;
    if ((raw & (1u<<19)) || (raw & 0x30000)==0x30000) c-=49;
    return c>0 && c<=125 ? c : 0;
}
#define HOT_C 85
#define WARM_C 80
#define DEST_LIMIT_C 80
#define GAP_C 6
#define EARLY_GAP_C 10
#define SOURCE_LOAD 45
#define EARLY_LOAD 70
#define SMT_EARLY_LOAD 45
#define DEST_LOAD 40
#define SMT_BUSY_LOAD 60
#define LOAD_GAP 25
#define SAMPLE_MS 2000
#define HOT_SAMPLE_MS 1000
#define HOT_DWELL_MS 2000
#define WARM_DWELL_MS 3000
#define PACKAGE_DWELL_MS 7000
#define ALERT_MS 7000
#define RECOVERY_MS 7000
#define MAX_SAMPLE_GAP_MS 3500
#define RETRY_MS 30000
#define RECHECK_MS 15000
enum { CORE_UNKNOWN=0, INTEL_E_CORE=0x20, INTEL_P_CORE=0x40 };

static inline BOOL raptor_lake(unsigned signature) {
    unsigned model=((signature>>12)&0xf0)|((signature>>4)&15);
    return ((signature>>8)&15)==6 && (model==0xba || model==0xb7 || model==0xbf);
}

typedef struct {
    ULONG set_id;
    BYTE core, tier;
    BOOL present, available;
    BYTE cache, kind;
} Lane;
typedef struct {
    Lane lane[LANES];
    float temp[LANES];
    DWORD load[LANES];
    BYTE lane_load[LANES], peak_load[LANES];
    float mhz[LANES], watts, package_c;
    BOOL amd_package;
    int cores;
} Sample;
typedef struct {
    BOOL package_mode;
    ULONGLONG last, since[LANES];
    uint64_t tracking;
    uint64_t repeated;
    Lane identity[LANES];
} HeatHistory;
/* Passing NULL breaks continuity for every sensor. Returns eligible source lanes. */
uint64_t sustained_heat(HeatHistory *history, const Sample *s, ULONGLONG now);
BOOL same_lane(Lane a, Lane b);
uint64_t hotspot_lanes(const Sample *s,uint64_t ready);
typedef struct {
    HANDLE thread;
    PROCESSOR_NUMBER previous;
    int from,to;
    Lane source,target;
    BOOL active,recovering,confirmed,package_mode;
    ULONGLONG requested,recovery_start,last_sample;
    float source_c,target_c;
} Placement;
void update_placement(Placement *p,const Sample *s,ULONGLONG now);
typedef struct {
    DWORD thread;
    int source, destination;
    ULONGLONG duration;
} Candidate;
void close_counters(void);
BOOL read_topology(Sample *s);
BOOL read_sample(Sample *s, wchar_t *status, size_t capacity);
int cooler_allowed(const Sample *s, int from, DWORD_PTR mask);
int cooler_lane(const Sample *s, int from);
BOOL trace_installed(void);
DWORD sample_switches(uint64_t hot, HANDLE quit, Candidate *winner, DWORD watch, int destination, BOOL *observed);
/* Updates the caller’s sample on recheck. FALSE means sensor validity was lost. */
BOOL schedule_hotspot(Sample *s, HeatHistory *history, Placement *placement, uint64_t hot, HANDLE quit,
                      wchar_t *message, size_t capacity, int *source, int *destination);
