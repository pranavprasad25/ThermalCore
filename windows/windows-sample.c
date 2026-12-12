#include "broker.h"
#include <pdh.h>
#include <pdhmsg.h>
#include <math.h>

/* One monitor thread owns this query, including the scheduler's rechecks. */
static PDH_HQUERY query;
static PDH_HCOUNTER loads[LANES],clocks[LANES];
static ULONGLONG collected;
static DWORD collect_counters(const Sample *s) {
    if (!query) {
        if (PdhOpenQueryW(NULL,0,&query)!=ERROR_SUCCESS) return ERROR_NOT_READY;
        for (int i=0;i<LANES;i++) if (s->lane[i].present) {
            wchar_t path[100];
            swprintf(path,100,L"\\Processor Information(0,%d)\\%% Processor Time",i);
            PdhAddEnglishCounterW(query,path,0,&loads[i]);
            swprintf(path,100,L"\\Processor Information(0,%d)\\Processor Frequency",i);
            PdhAddEnglishCounterW(query,path,0,&clocks[i]);
        }
    }
    ULONGLONG now=GetTickCount64();
    if (!collected || now-collected>=500) {
        if (PdhCollectQueryData(query)!=ERROR_SUCCESS) {
            PdhCloseQuery(query); query=NULL; collected=0;
            ZeroMemory(loads,sizeof(loads)); ZeroMemory(clocks,sizeof(clocks));
            return ERROR_NOT_READY;
        }
        collected=now;
    }
    return ERROR_SUCCESS;
}

static double counter_value(PDH_HCOUNTER counter) {
    PDH_FMT_COUNTERVALUE value;
    if (!counter || PdhGetFormattedCounterValue(counter,PDH_FMT_DOUBLE,NULL,&value)!=ERROR_SUCCESS ||
        (value.CStatus!=PDH_CSTATUS_VALID_DATA && value.CStatus!=PDH_CSTATUS_NEW_DATA) ||
        !isfinite(value.doubleValue)) return -1;
    return value.doubleValue;
}

void close_counters(void) {
    if (query) PdhCloseQuery(query);
    query=NULL; collected=0;
    ZeroMemory(loads,sizeof(loads)); ZeroMemory(clocks,sizeof(clocks));
}

#ifdef THERMALCORE_TEST
#define read_sample read_windows_sample
#endif
BOOL read_sample(Sample *s,wchar_t *status,size_t capacity) {
    ZeroMemory(s,sizeof(*s));
    if (!read_topology(s)) {
        swprintf(status,capacity,L"Monitoring requires one processor group and at least two physical cores.");
        return FALSE;
    }
    Temperatures temperatures={0};
    HANDLE cancel=CreateEventW(NULL,TRUE,FALSE,NULL);
    DWORD error=cancel ? request_temperatures(&temperatures,cancel) : GetLastError();
    if (cancel) CloseHandle(cancel);
    s->watts=temperatures.watts;
    BOOL counters=collect_counters(s)==ERROR_SUCCESS,valid=!error && counters;
    double sum[LANES]={0}; int seen[LANES]={0},expected[LANES]={0};
    for (int i=0;i<LANES;i++) if (s->lane[i].present) {
        int c=s->lane[i].core; expected[c]++;
        double load=counters ? counter_value(loads[i]) : -1;
        if (load>=0 && load<=100) { sum[c]+=load; seen[c]++; }
        if (temperatures.celsius[i]>0) s->temp[c]=temperatures.celsius[i];
        double clock=temperatures.mhz[i];
        if (clock<=0 && counters) clock=counter_value(clocks[i]);
        if (clock>0 && clock<10000 && clock>s->mhz[c]) s->mhz[c]=(float)clock;
    }
    for (int c=0;c<s->cores;c++) {
        s->load[c]=seen[c]==expected[c] ? (DWORD)(sum[c]/seen[c]+0.5) : 101;
        if (s->load[c]>100 || s->temp[c]<=0) valid=FALSE;
    }
    if (!valid) {
        if (error==ERROR_NOT_SUPPORTED) swprintf(status,capacity,L"Per-core temperature unavailable on this CPU. Windows counters are shown below.");
        else if (error) swprintf(status,capacity,L"Temperature service unavailable (Windows %lu). Run pack setup to enable sensors.",error);
        else swprintf(status,capacity,L"Collecting the first valid load and temperature samples…");
    }
    return valid;
}
