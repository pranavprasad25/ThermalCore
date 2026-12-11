#include "thermal.h"
#include <math.h>
#include <stddef.h>

#pragma pack(push,4)
typedef struct {
    DWORD load[256], tj_max[128], cores, sockets;
    float temp[256], vid, speed, fsb, multiplier;
    char name[100];
    BYTE fahrenheit, delta, tdp, power;
    DWORD version;
} CoreTemp;
typedef struct { CoreTemp base; DWORD tdp[128]; float watts[128], ratio[256]; } Extended;
#pragma pack(pop)

static BOOL topology(Sample *s) {
    if (GetActiveProcessorGroupCount() != 1) return FALSE;
    DWORD bytes = 0;
    GetSystemCpuSetInformation(NULL, 0, &bytes, GetCurrentProcess(), 0);
    if (!bytes || bytes > 1024 * 1024) return FALSE;
    BYTE *data = calloc(1, bytes);
    if (!data) return FALSE;
    DWORD used = 0;
    BOOL valid = GetSystemCpuSetInformation((void *)data, bytes, &used, GetCurrentProcess(), 0) && used <= bytes;
    BOOL seen[LANES] = {0};
    for (DWORD i = 0; valid && i < used;) {
        SYSTEM_CPU_SET_INFORMATION *r = (void *)(data + i);
        if (used-i < 8 || r->Size < 8 || r->Size > used-i) { valid = FALSE; break; }
        if (r->Type == CpuSetInformation) {
            if (r->Size < sizeof(*r) || r->CpuSet.Group || r->CpuSet.LogicalProcessorIndex >= LANES ||
                r->CpuSet.CoreIndex >= LANES) { valid = FALSE; break; }
            int cpu = r->CpuSet.LogicalProcessorIndex, core = r->CpuSet.CoreIndex;
            if (s->lane[cpu].present) { valid = FALSE; break; }
            s->lane[cpu] = (Lane){r->CpuSet.Id, (BYTE)core, r->CpuSet.EfficiencyClass, TRUE,
                                  !r->CpuSet.Parked && !r->CpuSet.Allocated};
            if (!seen[core]) { seen[core] = TRUE; s->cores++; }
        }
        i += r->Size;
    }
    free(data);
    for (int i=0; i<s->cores; ++i) if (!seen[i]) valid=FALSE;
    return valid && s->cores >= 2;
}

BOOL read_sample(Sample *s, wchar_t *status, size_t capacity) {
    ZeroMemory(s, sizeof(*s));
    if (!topology(s)) {
        swprintf(status, capacity, L"Monitoring requires one processor group and at least two physical cores.");
        return FALSE;
    }
    HANDLE mapping = OpenFileMappingW(FILE_MAP_READ, FALSE, L"CoreTempMappingObjectEx");
    CoreTemp data;
    BOOL copied = FALSE;
    if (mapping) {
        const Extended *extended=MapViewOfFile(mapping,FILE_MAP_READ,0,0,sizeof(Extended));
        if (extended) {
            data=extended->base;
            if (data.power && isfinite(extended->watts[0]) && extended->watts[0]>=0)
                s->watts=extended->watts[0];
            for (int i=0;i<s->cores;i++) {
                float mhz=data.fsb*extended->ratio[i];
                if (isfinite(mhz) && mhz>0 && mhz<10000) s->mhz[i]=mhz;
            }
            UnmapViewOfFile(extended); copied=TRUE;
        } else {
            void *view=MapViewOfFile(mapping,FILE_MAP_READ,0,0,sizeof(data));
            if (view) { memcpy(&data,view,sizeof(data)); UnmapViewOfFile(view); copied=TRUE; }
        }
        CloseHandle(mapping);
    }
    if (!copied || data.version < 2 || data.delta || data.sockets != 1 || data.cores != (DWORD)s->cores) {
        swprintf(status, capacity, L"Waiting for Core Temp with absolute readings on one socket.");
        return FALSE;
    }
    for (int i=0; i<s->cores; ++i) {
        float t=data.fahrenheit ? (data.temp[i]-32.0f)/1.8f : data.temp[i];
        if (!isfinite(t) || t<=0 || t>125 || data.load[i]>100) {
            swprintf(status, capacity, L"Waiting for valid temperature and load readings.");
            return FALSE;
        }
        s->temp[i]=t; s->load[i]=data.load[i];
    }
    return TRUE;
}

int cooler_lane(const Sample *s, int from) {
    const Lane src = s->lane[from];
    if (!src.present || !src.available || s->temp[src.core]<HOT_C) return -1;
    BOOL classes[256]={0};
    int count=0, highest=0, best=-1;
    for (int i=0;i<LANES;i++) if (s->lane[i].present) {
        int c=s->lane[i].tier;
        if (!classes[c]) { classes[c]=TRUE; count++; }
        if (c>highest) highest=c;
    }
    if (count>=3 && src.tier==highest) return -1;
    for (int i=0;i<LANES;i++) {
        Lane d=s->lane[i];
        if (!d.present || !d.available || d.core==src.core || d.tier!=src.tier) continue;
        if (s->temp[d.core]>s->temp[src.core]-GAP_C || s->temp[d.core]>=HOT_C || s->load[d.core]>45) continue;
        if (best<0 || s->temp[d.core]<s->temp[s->lane[best].core] ||
            (s->temp[d.core]==s->temp[s->lane[best].core] && s->load[d.core]<s->load[s->lane[best].core])) best=i;
    }
    return best;
}
