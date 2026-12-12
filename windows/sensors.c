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
    SYSTEM_CPU_SET_INFORMATION local[LANES];
    DWORD bytes=sizeof(local);
    BYTE *data=(BYTE *)local;
    DWORD used = 0;
    BOOL valid=GetSystemCpuSetInformation(local,bytes,&used,GetCurrentProcess(),0);
    if (!valid && GetLastError()==ERROR_INSUFFICIENT_BUFFER && used>bytes && used<=1024*1024) {
        bytes=used;
        data=malloc(bytes);
        if (!data) return FALSE;
        valid=GetSystemCpuSetInformation((void *)data,bytes,&used,GetCurrentProcess(),0);
    }
    valid=valid && used<=bytes;
    for (DWORD i = 0; valid && i < used;) {
        SYSTEM_CPU_SET_INFORMATION *r = (void *)(data + i);
        if (used-i < 8 || r->Size < 8 || r->Size > used-i) { valid = FALSE; break; }
        if (r->Type == CpuSetInformation) {
            if (r->Size < sizeof(*r) || r->CpuSet.Group || r->CpuSet.LogicalProcessorIndex >= LANES) { valid = FALSE; break; }
            int cpu = r->CpuSet.LogicalProcessorIndex, core = r->CpuSet.CoreIndex;
            if (s->lane[cpu].present) { valid = FALSE; break; }
            s->lane[cpu] = (Lane){r->CpuSet.Id, (BYTE)core, r->CpuSet.EfficiencyClass, TRUE,
                                  !r->CpuSet.Parked && !r->CpuSet.Allocated};
        }
        i += r->Size;
    }
    if (data!=(BYTE *)local) free(data);
    /* CoreIndex identifies siblings but may be sparse, especially in VMs.
       Core Temp channels use physical cores in logical-processor order. */
    int channel[256];
    for (size_t i=0;i<256;i++) channel[i]=-1;
    for (int i=0;i<LANES;i++) if (s->lane[i].present) {
        int core=s->lane[i].core;
        if (channel[core]<0) channel[core]=s->cores++;
        s->lane[i].core=(BYTE)channel[core];
    }
    return valid && s->cores >= 2;
}

BOOL read_sample(Sample *s, wchar_t *status, size_t capacity) {
    ZeroMemory(s, sizeof(*s));
    if (!topology(s)) {
        swprintf(status, capacity, L"Monitoring requires one processor group and at least two physical cores.");
        return FALSE;
    }
    HANDLE mapping = OpenFileMappingW(FILE_MAP_READ, FALSE, L"CoreTempMappingObjectEx");
    if (!mapping) {
        const wchar_t *message = GetLastError()==ERROR_FILE_NOT_FOUND
            ? L"Start 64-bit Core Temp 1.21 or later to enable temperature monitoring."
            : L"Cannot open Core Temp readings. Check that Core Temp is running in this Windows session.";
        swprintf(status, capacity, L"%ls", message);
        return FALSE;
    }
    CoreTemp data;
    const Extended *extended=MapViewOfFile(mapping,FILE_MAP_READ,0,0,sizeof(Extended));
    if (extended) {
        data=extended->base;
        if (data.power && isfinite(extended->watts[0]) && extended->watts[0]>=0)
            s->watts=extended->watts[0];
        for (int i=0;i<s->cores;i++) {
            float mhz=data.fsb*extended->ratio[i];
            if (isfinite(mhz) && mhz>0 && mhz<10000) s->mhz[i]=mhz;
        }
        UnmapViewOfFile(extended);
    } else {
        const CoreTemp *view=MapViewOfFile(mapping,FILE_MAP_READ,0,0,sizeof(data));
        if (!view) {
            CloseHandle(mapping);
            swprintf(status, capacity, L"Cannot read Core Temp data. Restart Core Temp and check its version.");
            return FALSE;
        }
        data=*view;
        UnmapViewOfFile(view);
    }
    CloseHandle(mapping);
    if (data.version < 2) {
        swprintf(status, capacity, L"Update to 64-bit Core Temp 1.21 or later.");
        return FALSE;
    }
    if (data.delta) {
        swprintf(status, capacity, L"In Core Temp settings, turn off 'Show Delta to Tj.Max.' for absolute temperatures.");
        return FALSE;
    }
    if (data.sockets != 1 || data.cores != (DWORD)s->cores) {
        swprintf(status, capacity, L"Core Temp must report one socket and match the Windows physical-core count.");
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

static int excluded_tier(const Sample *s) {
    BOOL classes[256]={0};
    int count=0, highest=-1;
    for (int i=0;i<LANES;i++) if (s->lane[i].present) {
        int c=s->lane[i].tier;
        if (!classes[c]) { classes[c]=TRUE; count++; }
        if (c>highest) highest=c;
    }
    return count>=3 ? highest : -1;
}

BOOL same_lane(Lane a,Lane b) {
    return a.present && b.present && a.set_id==b.set_id && a.core==b.core && a.tier==b.tier;
}

static BOOL has_headroom(const Sample *s,int src,int dst) {
    return s->temp[dst]<DEST_LIMIT_C && s->temp[src]-s->temp[dst]>=GAP_C &&
           s->load[dst]<=DEST_LOAD && s->load[src]>=s->load[dst]+LOAD_GAP;
}

static DWORD early_load(const Sample *s,int core) {
    /* A single saturated thread can account for half of an SMT core's capacity. */
    int lanes=0;
    for (int i=0;i<LANES;i++) if (s->lane[i].present && s->lane[i].core==core && ++lanes==2)
        return SMT_EARLY_LOAD;
    return EARLY_LOAD;
}

static BOOL source_under_pressure(const Sample *s,Lane source) {
    int c=source.core;
    if (s->temp[c]>HOT_C && s->load[c]>=SOURCE_LOAD) return TRUE;
    if (s->temp[c]<=WARM_C || s->mhz[c]<=0 || s->load[c]<early_load(s,c)) return FALSE;
    /* Time the source independently of whether the prospective receiver stays unparked. */
    for (int i=0;i<LANES;i++) {
        Lane peer=s->lane[i];
        if (peer.present && peer.tier==source.tier && peer.core!=c && s->mhz[peer.core]>0 &&
            s->mhz[c]>=1.2f*s->mhz[peer.core]) return TRUE;
    }
    return FALSE;
}

uint64_t sustained_heat(HeatHistory *h,const Sample *s,ULONGLONG now) {
    if (!s || now<h->last || now-h->last>MAX_SAMPLE_GAP_MS) h->tracking=0;
    h->last=now;
    if (!s) return 0;
    int excluded=excluded_tier(s);
    uint64_t tracking=0, ready=0;
    for (int i=0;i<LANES;i++) {
        Lane lane=s->lane[i];
        if (!lane.present || !lane.available || lane.tier==excluded || !source_under_pressure(s,lane)) continue;
        uint64_t bit=UINT64_C(1)<<i;
        tracking|=bit;
        if (!(h->tracking & bit) || !same_lane(h->identity[i],lane)) h->since[i]=now;
        h->identity[i]=lane;
        if (now-h->since[i]>=DWELL_MS) ready|=bit;
    }
    h->tracking=tracking;
    return ready;
}

int cooler_allowed(const Sample *s, int from, DWORD_PTR mask) {
    if (from<0 || from>=LANES) return -1;
    const Lane src = s->lane[from];
    if (!src.present || !src.available || !source_under_pressure(s,src) || src.tier==excluded_tier(s)) return -1;
    int best=-1;
    for (int i=0;i<LANES;i++) {
        Lane d=s->lane[i];
        if (!(mask & ((DWORD_PTR)1<<i)) || !d.present || !d.available || d.core==src.core || d.tier!=src.tier) continue;
        if (!has_headroom(s,src.core,d.core) ||
            (s->temp[src.core]<=HOT_C && (s->mhz[d.core]<=0 || s->mhz[src.core]<1.2f*s->mhz[d.core]))) continue;
        /* Ten extra load points cost one degree of margin among eligible receivers. */
        int prev=best<0 ? d.core : s->lane[best].core;
        if (best<0 || s->temp[d.core]+0.1f*s->load[d.core]<s->temp[prev]+0.1f*s->load[prev]) best=i;
    }
    return best;
}

int cooler_lane(const Sample *s, int from) {
    return cooler_allowed(s,from,~(DWORD_PTR)0);
}

uint64_t hotspot_lanes(const Sample *s,uint64_t ready) {
    uint64_t lanes=0;
    int best=-1;
    for (int i=0;i<LANES;i++) {
        uint64_t bit=UINT64_C(1)<<i;
        if (!(ready & bit) || cooler_lane(s,i)<0) continue;
        int c=s->lane[i].core;
        if (best<0 || s->temp[c]>s->temp[best] ||
            (s->temp[c]==s->temp[best] && s->load[c]>s->load[best])) {
            best=c; lanes=0;
        }
        if (c==best) lanes|=bit;
    }
    return lanes;
}
