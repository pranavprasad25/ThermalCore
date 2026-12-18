#include "thermal.h"
#include <math.h>
#include <stddef.h>

BOOL read_topology(Sample *s) {
    if (GetActiveProcessorGroupCount() != 1) return FALSE;
    SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX package;
    DWORD package_bytes=sizeof(package);
    if (!GetLogicalProcessorInformationEx(RelationProcessorPackage,&package,&package_bytes) ||
        package.Size!=package_bytes) return FALSE;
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
                                  !r->CpuSet.Parked && !r->CpuSet.Allocated, r->CpuSet.LastLevelCacheIndex,CORE_UNKNOWN};
        }
        i += r->Size;
    }
    if (data!=(BYTE *)local) free(data);
    /* Windows core indices can be sparse. Number physical cores in lane order. */
    int channel[256];
    for (size_t i=0;i<256;i++) channel[i]=-1;
    for (int i=0;i<LANES;i++) if (s->lane[i].present) {
        int core=s->lane[i].core;
        if (channel[core]<0) channel[core]=s->cores++;
        s->lane[i].core=(BYTE)channel[core];
    }
    return valid && s->cores >= 1;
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
    return a.present && b.present && a.set_id==b.set_id && a.core==b.core && a.tier==b.tier && a.cache==b.cache && a.kind==b.kind;
}

static BOOL has_headroom(const Sample *s,int src,int dst) {
    /* A quiet SMT sibling can conceal a busy logical processor in the mean. */
    if (s->peak_load[dst]>SMT_BUSY_LOAD) return FALSE;
    if (s->package_c>0)
        return s->load[dst]<=DEST_LOAD && s->load[src]>=s->load[dst]+LOAD_GAP;
    return s->temp[dst]>0 && s->temp[dst]<DEST_LIMIT_C && s->temp[src]-s->temp[dst]>=GAP_C &&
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
    if (s->load[c]>100) return FALSE;
    if (s->package_c>0) return s->package_c>HOT_C && s->load[c]>=EARLY_LOAD;
    if (s->temp[c]>HOT_C && s->load[c]>=SOURCE_LOAD) return TRUE;
    /* A clock change or a parked peer should not erase the busy core's
       history. Evaluate the actual receiver separately, also after tracing. */
    return s->temp[c]>WARM_C && s->load[c]>=early_load(s,c);
}

uint64_t sustained_heat(HeatHistory *h,const Sample *s,ULONGLONG now) {
    if (!s || now<h->last || now-h->last>MAX_SAMPLE_GAP_MS) h->tracking=0;
    if (s) {
        BOOL package=s->package_c>0;
        if (h->package_mode!=package) h->tracking=0;
        h->package_mode=package;
    }
    h->last=now;
    if (!s) return 0;
    int excluded=excluded_tier(s);
    uint64_t tracking=0, repeated=0, ready=0;
    for (int i=0;i<LANES;i++) {
        Lane lane=s->lane[i];
        if (!lane.present || !lane.available || lane.tier==excluded || !source_under_pressure(s,lane)) continue;
        uint64_t bit=UINT64_C(1)<<i;
        tracking|=bit;
        if (!(h->tracking & bit) || !same_lane(h->identity[i],lane)) {
            h->since[i]=now;
        } else {
            repeated|=bit;
            DWORD dwell=h->package_mode ? PACKAGE_DWELL_MS :
                (s->temp[lane.core]>HOT_C ? HOT_DWELL_MS : WARM_DWELL_MS);
            /* Require at least three readings even if a poll was delayed. */
            if ((h->repeated & bit) && now-h->since[i]>=dwell) ready|=bit;
        }
        h->identity[i]=lane;
    }
    h->tracking=tracking;
    h->repeated=repeated;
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
        if (src.kind!=d.kind || (s->package_c>0 && src.cache!=d.cache)) continue;
        if (!has_headroom(s,src.core,d.core)) continue;
        if (s->package_c<=0 && s->temp[src.core]<=HOT_C &&
            s->temp[src.core]-s->temp[d.core]<EARLY_GAP_C &&
            (s->mhz[d.core]<=0 || s->mhz[src.core]<1.2f*s->mhz[d.core])) continue;
        /* Ten extra load points cost one degree of margin among eligible receivers. */
        int prev=best<0 ? d.core : s->lane[best].core;
        if (best>=0 && d.core==prev) {
            if (s->lane_load[i]<s->lane_load[best]) best=i;
            continue;
        }
        if (best<0 || (s->package_c>0 ? s->load[d.core]<s->load[prev] :
            s->temp[d.core]+0.1f*s->load[d.core]<s->temp[prev]+0.1f*s->load[prev])) best=i;
    }
    return best;
}

int cooler_lane(const Sample *s, int from) {
    return cooler_allowed(s,from,~(DWORD_PTR)0);
}

uint64_t hotspot_lanes(const Sample *s,uint64_t ready) {
    uint64_t lanes=0;
    /* Let the single trace find the busiest eligible thread, even if
       Windows moves work between hot cores during the capture. */
    for (int i=0;i<LANES;i++) {
        uint64_t bit=UINT64_C(1)<<i;
        if ((ready & bit) && cooler_lane(s,i)>=0) lanes|=bit;
    }
    return lanes;
}
