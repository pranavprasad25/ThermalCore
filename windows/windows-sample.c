#include "broker.h"
#include <winternl.h>
#include <powrprof.h>

/* Kernel time includes idle time. All logical processors are sampled in one
   call so a quiet SMT sibling can reliably report zero busy time. */
typedef struct { ULONG number,max_mhz,current_mhz,limit,max_idle,current_idle; } ProcessorPower;
static SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION previous[LANES];
static double utilization[LANES];
static ULONG frequency[LANES],previous_count;
static ULONGLONG collected;

static BOOL collect_counters(void) {
    ULONGLONG now=GetTickCount64();
    if (collected && now-collected<500) return TRUE;
    SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION current[LANES];
    ULONG bytes=0;
    if (NtQuerySystemInformation(SystemProcessorPerformanceInformation,current,sizeof(current),&bytes)<0 ||
        !bytes || bytes>sizeof(current) || bytes%sizeof(*current)) {
        previous_count=0; collected=0;
        return FALSE;
    }
    ULONG count=bytes/sizeof(*current);
    ProcessorPower power[LANES];
    ZeroMemory(frequency,sizeof(frequency));
    if (CallNtPowerInformation(ProcessorInformation,NULL,0,power,count*sizeof(*power))==0) {
        for (ULONG i=0;i<count;i++) if (power[i].number<LANES) frequency[power[i].number]=power[i].current_mhz;
    }
    for (ULONG i=0;i<LANES;i++) {
        utilization[i]=-1;
        if (i>=count || count!=previous_count || now-collected>10000) continue;
        LONGLONG kernel=current[i].KernelTime.QuadPart-previous[i].KernelTime.QuadPart;
        LONGLONG user=current[i].UserTime.QuadPart-previous[i].UserTime.QuadPart;
        LONGLONG idle=current[i].IdleTime.QuadPart-previous[i].IdleTime.QuadPart;
        LONGLONG total=kernel+user;
        if (kernel>=0 && user>=0 && idle>=0 && total>0 && idle<=total)
            utilization[i]=100.0*(total-idle)/total;
    }
    memcpy(previous,current,bytes);
    previous_count=count;
    collected=now;
    return TRUE;
}

void close_counters(void) {
    previous_count=0;
    collected=0;
}

#ifdef THERMALCORE_TEST
#define read_sample read_windows_sample
#endif
BOOL read_sample(Sample *s,wchar_t *status,size_t capacity) {
    ZeroMemory(s,sizeof(*s));
    if (!read_topology(s)) {
        swprintf(status,capacity,L"Monitoring requires one x64 processor group and one CPU socket.");
        return FALSE;
    }
    Temperatures temperatures={0};
    HANDLE cancel=CreateEventW(NULL,TRUE,FALSE,NULL);
    DWORD error=cancel ? request_temperatures(&temperatures,cancel) : GetLastError();
    if (cancel) CloseHandle(cancel);
    s->package_c=temperatures.package_c;
    s->amd_package=temperatures.amd_package;
    s->watts=temperatures.watts;
    BOOL counters=collect_counters(),valid=!error && counters;
    double sum[LANES]={0}; int seen[LANES]={0},expected[LANES]={0};
    for (int i=0;i<LANES;i++) if (s->lane[i].present) {
        int c=s->lane[i].core; expected[c]++;
        double load=counters ? utilization[i] : -1;
        s->lane[i].kind=temperatures.kind[i];
        if (load>=0 && load<=100) {
            sum[c]+=load;
            seen[c]++;
            s->lane_load[i]=(BYTE)(load+0.5);
            if (s->lane_load[i]>s->peak_load[c]) s->peak_load[c]=s->lane_load[i];
        }
        if (temperatures.celsius[i]>0) s->temp[c]=temperatures.celsius[i];
        double clock=temperatures.mhz[i];
        if (clock<=0 && counters) clock=frequency[i];
        if (clock>0 && clock<10000 && clock>s->mhz[c]) s->mhz[c]=(float)clock;
    }
    for (int c=0;c<s->cores;c++) {
        s->load[c]=seen[c]==expected[c] ? (DWORD)(sum[c]/seen[c]+0.5) : 101;
        if (s->load[c]>100 || (s->temp[c]<=0 && s->package_c<=0)) valid=FALSE;
    }
    if (!valid) {
        if (error==ERROR_NOT_SUPPORTED) swprintf(status,capacity,L"Per-core temperature unavailable on this CPU. Windows counters are shown below.");
        else if (error) swprintf(status,capacity,L"Temperature service unavailable (Windows %lu). Run pack setup to enable sensors.",error);
        else swprintf(status,capacity,L"Collecting the first valid load and temperature samples…");
    }
    return valid;
}
