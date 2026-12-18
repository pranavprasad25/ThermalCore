/* Disposable Windows CI runner only. Thermal input is an in-process fixture; the worker,
   kernel context switches, installed service and scheduler are real. */
#include "broker.h"
#undef NDEBUG
#include <assert.h>
/* This substitution is linked only into check.exe. The production monitor
   always uses its installed service and Windows performance counters. */
BOOL read_windows_sample(Sample *s,wchar_t *status,size_t capacity);
static Sample fixture;
static HANDLE fixture_worker;
static DWORD_PTR fixture_source,fixture_allowed;
DWORD sample_windows_switches(uint64_t hot,HANDLE quit,Candidate *winner,DWORD watch,int destination,BOOL *observed);

DWORD sample_switches(uint64_t hot,HANDLE quit,Candidate *winner,DWORD watch,int destination,BOOL *observed) {
    /* Reproduce a worker running on the fixture's hot core. Windows is free
       to ignore an initial ideal-CPU hint on a busy runner. Widen the worker's
       mask before production reads its allowed CPUs and requests placement. */
    if (hot && !SetThreadAffinityMask(fixture_worker,fixture_source)) return GetLastError();
    DWORD error=sample_windows_switches(hot,quit,winner,watch,destination,observed);
    if (hot && !SetThreadAffinityMask(fixture_worker,fixture_allowed)) return GetLastError();
    if (hot && !error && winner->thread!=GetThreadId(fixture_worker)) {
        wprintf(L"Capture selected TID %lu; fixture TID %lu\n",winner->thread,GetThreadId(fixture_worker));
        winner->thread=0;
    }
    return error;
}
BOOL read_sample(Sample *s,wchar_t *status,size_t capacity) {
    if (fixture.cores) { *s=fixture; return TRUE; }
    return read_windows_sample(s,status,capacity);
}

/* Vary physical layout and SMT independently of the reported Windows tier.
   Some firmware exposes only a single efficiency class. */
static void intel_layout(int performance,int efficient,int threads_per_p) {
    Sample s={0};
    s.cores=performance+efficient;
    int cpu=0;
    for (int core=0;core<s.cores;core++) {
        BOOL p=core<performance;
        for (int thread=0;thread<(p ? threads_per_p : 1);thread++) {
            s.lane[cpu]=(Lane){100+cpu,core,0,TRUE,TRUE,0,p ? INTEL_P_CORE : INTEL_E_CORE};
            cpu++;
        }
        s.temp[core]=p ? 70 : 55;
        s.load[core]=15;
    }
    s.temp[0]=91; s.load[0]=75;
    int receiver=threads_per_p;
    assert(cooler_lane(&s,0)==receiver);
    if (threads_per_p==2) {
        s.lane_load[receiver]=50;
        assert(cooler_lane(&s,0)==receiver+1);
        s.peak_load[1]=61;
        assert(cooler_lane(&s,0)==receiver*2);
        assert(cooler_allowed(&s,0,(DWORD_PTR)1<<receiver)<0);
    }
    if (efficient>=2) {
        int e=performance*threads_per_p;
        s.temp[performance]=92; s.load[performance]=80;
        assert(cooler_lane(&s,e)==e+1);
        assert(cooler_allowed(&s,e,1)<0);
        assert(cooler_allowed(&s,0,(DWORD_PTR)1<<(e+1))<0);
        s.lane[e+1].kind=CORE_UNKNOWN;
        assert(cooler_allowed(&s,e,(DWORD_PTR)1<<(e+1))<0);
    }
}

static void policy_test(void) {
    assert(valid_request(&(Request){.sensors=TRUE}));
    assert(valid_request(&(Request){.hot=1,.destination=-1}));
    assert(valid_request(&(Request){.watch=1,.destination=0}));
    assert(!valid_request(&(Request){0}));
    assert(!valid_request(&(Request){.sensors=TRUE,.hot=1}));
    assert(!valid_request(&(Request){.watch=1,.destination=LANES}));
    assert(!valid_request(&(Request){.hot=1,.watch=2,.destination=-1}));
    assert(raptor_lake(0xb06a2) && raptor_lake(0xb0671) && raptor_lake(0xb06f5));
    assert(!raptor_lake(0x906ea) && !raptor_lake(0xb0f71));
    intel_layout(4,0,2);
    intel_layout(6,4,2);
    intel_layout(6,8,2);
    intel_layout(8,12,2);
    intel_layout(8,16,2);
    intel_layout(8,16,1);
    assert(ryzen_control_temperature(600u<<21)==75.0f);
    assert(ryzen_control_temperature((992u<<21)|(1u<<19))==75.0f);
    assert(ryzen_control_temperature((992u<<21)|0x30000)==75.0f);
    assert(!ryzen_control_temperature(0) && !ryzen_control_temperature(UINT32_MAX));
    Sample s={0}; s.cores=4;
    s.lane[0]=(Lane){1,0,0,TRUE,TRUE,0,CORE_UNKNOWN}; s.lane[1]=(Lane){2,0,0,TRUE,TRUE,0,CORE_UNKNOWN};
    s.lane[2]=(Lane){3,1,0,TRUE,TRUE,0,CORE_UNKNOWN}; s.lane[3]=(Lane){4,2,1,TRUE,TRUE,0,CORE_UNKNOWN};
    s.lane[4]=(Lane){5,3,2,TRUE,TRUE,0,CORE_UNKNOWN};
    s.temp[0]=92; s.temp[1]=68; s.temp[2]=50; s.temp[3]=99;
    s.load[0]=65; s.load[3]=90;
    assert(cooler_lane(&s,0)==2 && cooler_lane(&s,4)<0);
    s.temp[1]=0; assert(cooler_lane(&s,0)<0);
    s.package_c=85; s.load[0]=70; assert(cooler_lane(&s,0)<0);
    s.package_c=86; assert(cooler_lane(&s,0)==2);
    s.lane[2].cache=1; assert(cooler_lane(&s,0)<0);
    s.lane[2].cache=0; s.load[0]=69; assert(cooler_lane(&s,0)<0);
    s.package_c=0; s.load[0]=65; s.temp[1]=68;
    s.load[1]=41; assert(cooler_lane(&s,0)<0);
    s.load[1]=0; s.temp[1]=84.5f; assert(cooler_lane(&s,0)<0);
    s.temp[0]=70; s.temp[1]=60; assert(cooler_lane(&s,0)<0);
    s.temp[0]=82; s.temp[1]=75; s.load[0]=75; s.mhz[0]=3000; s.mhz[1]=2400;
    assert(cooler_lane(&s,0)==2);
    s.load[0]=45; assert(cooler_lane(&s,0)==2);
    s.lane[1].present=FALSE; assert(cooler_lane(&s,0)<0);
    s.lane[1].present=TRUE; s.load[0]=75;
    s.mhz[1]=2600; assert(cooler_lane(&s,0)<0);
    s.mhz[1]=0; assert(cooler_lane(&s,0)<0);
    s.temp[1]=72; assert(cooler_lane(&s,0)==2); /* 10 C margin even at shared clocks */
    s.temp[1]=72.5f; assert(cooler_lane(&s,0)<0);
    s.temp[0]=90; s.load[0]=20; assert(cooler_lane(&s,0)<0);
    s.load[0]=60; s.load[1]=39; assert(cooler_lane(&s,0)<0);
    s.load[1]=0;
    HeatHistory h={0};
    s.temp[0]=85.5f;
    assert(!sustained_heat(&h,&s,0));
    assert(!sustained_heat(&h,&s,1999));
    s.temp[1]=93; s.load[1]=75; /* A new hotspot cannot borrow the first core's dwell. */
    assert(sustained_heat(&h,&s,2000)==3);
    s.temp[0]=80;
    assert(!sustained_heat(&h,&s,3000));
    s.temp[0]=84; s.temp[1]=70; s.load[1]=0;
    for (DWORD t=4000;t<7000;t+=HOT_SAMPLE_MS) assert(!sustained_heat(&h,&s,t));
    assert(sustained_heat(&h,&s,7000)==3);
    assert(!sustained_heat(&h,NULL,8000));
    s.temp[0]=95;
    assert(!sustained_heat(&h,&s,9000));
    assert(!sustained_heat(&h,&s,11000)); /* two readings cannot trigger */
    s.lane[0].set_id++;
    assert(sustained_heat(&h,&s,12000)==2);
    assert(!sustained_heat(&h,&s,18000)); /* sleep / missing samples */
    s.package_c=90; s.load[0]=75;
    for (DWORD t=19000;t<26000;t+=HOT_SAMPLE_MS) assert(!sustained_heat(&h,&s,t));
    assert(sustained_heat(&h,&s,26000)==3);
    s.package_c=0;
    s.temp[1]=79; s.load[1]=0;
    assert(cooler_allowed(&s,0,1)<0);
    s.lane[2].available=FALSE;
    assert(cooler_lane(&s,0)<0);
    /* Two reported tiers: performance cores may move within tier. */
    s.lane[4].tier=1; s.temp[2]=94; s.temp[3]=74; s.load[2]=80; s.load[3]=0;
    assert(cooler_lane(&s,3)==4);
    s.temp[3]=85; assert(cooler_lane(&s,3)<0);
    s.temp[3]=70; s.lane[2].available=TRUE;
    assert(hotspot_lanes(&s,15)==11); /* Both eligible sources, including both SMT lanes. */
    assert(hotspot_lanes(&s,3)==3);
    Placement p={.active=TRUE,.from=0,.to=2,.source=s.lane[0],.target=s.lane[2]};
    s.temp[0]=78; s.temp[1]=82;
    update_placement(&p,&s,1000); assert(p.active && !p.recovering);
    s.temp[1]=75;
    update_placement(&p,&s,2000); update_placement(&p,NULL,3000);
    for (DWORD t=4000;t<11000;t+=1000) { update_placement(&p,&s,t); assert(p.active); }
    update_placement(&p,&s,11000); assert(!p.active);
    p.active=TRUE; s.temp[0]=94;
    update_placement(&p,&s,RETRY_MS-1); assert(p.active);
    update_placement(&p,&s,RETRY_MS); assert(!p.active);
}

static int load(int from,int to) {
    DWORD_PTR mask=((DWORD_PTR)1<<from)|((DWORD_PTR)1<<to);
    if (!SetThreadAffinityMask(GetCurrentThread(),mask)) return 2;
    PROCESSOR_NUMBER preferred={0,(BYTE)from,0};
    if (!SetThreadIdealProcessorEx(GetCurrentThread(),&preferred,NULL)) return 3;
    ULONGLONG end=GetTickCount64()+75000;
    LARGE_INTEGER freq,t,until;
    QueryPerformanceFrequency(&freq);
    while (GetTickCount64()<end) {
        QueryPerformanceCounter(&until); until.QuadPart+=freq.QuadPart/100;
        do { QueryPerformanceCounter(&t); } while (t.QuadPart<until.QuadPart);
        Sleep(1);
    }
    return 0;
}

int main(int argc,char **argv) {
    if (argc==2 && strcmp(argv[1],"--policy")==0) { policy_test(); return 0; }
    BOOL package_test=argc==2 && strcmp(argv[1],"--package-handoff")==0;
    if (argc==3) return load(atoi(argv[1]),atoi(argv[2]));
    policy_test();
    Sample s; wchar_t msg[180]={0};
    ZeroMemory(&s,sizeof(s)); read_topology(&s);
    wprintf(L"Topology reports %d physical cores. Initial status: %ls\n",s.cores,msg);
    if (argc==2 && strcmp(argv[1],"--sample")==0) {
        read_sample(&s,msg,180); Sleep(1100);
        if (!read_sample(&s,msg,180)) { wprintf(L"%ls\n",msg); return 1; }
        for (int i=0;i<LANES;i++) if (s.lane[i].present)
            wprintf(L"CPU %d core %u class %u: %.1f C, load %lu%% %.0f MHz\n",
                    i,s.lane[i].core,s.lane[i].tier,s.temp[s.lane[i].core],s.load[s.lane[i].core],s.mhz[s.lane[i].core]);
        return 0;
    }
    if (package_test) s.package_c=90;
    for (int i=0;i<s.cores;i++) s.temp[i]=package_test ? 0 : 55;
    int from=-1,to=-1;
    for (int i=0;i<LANES && from<0;i++) {
        if (!s.lane[i].available) continue;
        s.temp[s.lane[i].core]=package_test ? 0 : 95;
        s.load[s.lane[i].core]=80;
        to=cooler_lane(&s,i);
        if (to>=0) from=i; else { s.temp[s.lane[i].core]=55; s.load[s.lane[i].core]=0; }
    }
    if (from<0) { puts("No same-class test pair."); return 4; }
    fixture=s;
    for (int i=0;i<s.cores;i++) {
        fixture.temp[i]=package_test ? 0 : (i==s.lane[from].core ? 86 : 55);
        fixture.load[i]=i==s.lane[from].core ? 80 : 0;
    }
    wchar_t path[MAX_PATH],command[2*MAX_PATH];
    GetModuleFileNameW(NULL,path,MAX_PATH);
    swprintf(command,2*MAX_PATH,L"\"%ls\" %d %d",path,from,to);
    STARTUPINFOW si={0}; si.cb=sizeof(si); PROCESS_INFORMATION child;
    if (!CreateProcessW(path,command,NULL,NULL,FALSE,0,NULL,NULL,&si,&child)) return 8;
    fixture_worker=child.hThread;
    fixture_source=(DWORD_PTR)1<<from;
    fixture_allowed=fixture_source|((DWORD_PTR)1<<to);
    HANDLE quit=CreateEventW(NULL,TRUE,FALSE,NULL);
    HeatHistory history={0}; uint64_t hot=0;
    ULONGLONG start=GetTickCount64();
    do {
        if (!read_sample(&s,msg,180)) break;
        ULONGLONG now=GetTickCount64();
        hot=sustained_heat(&history,&s,now);
        if (now-start<(package_test ? PACKAGE_DWELL_MS : HOT_DWELL_MS)) assert(!hot);
        if (!hot) Sleep(history.tracking ? HOT_SAMPLE_MS : SAMPLE_MS);
    } while (!hot && GetTickCount64()-start<20000);
    int source=-1,destination=-1;
    Placement placement={0};
    for (int attempt=0;hot && attempt<3;attempt++) {
        schedule_hotspot(&s,&history,&placement,hot,quit,msg,180,&source,&destination);
        wprintf(L"Capture %d: %ls\n",attempt+1,msg);
        if (placement.confirmed || attempt==2) break;
        /* Keep collecting samples during the normal retry interval. The OS
           can run the worker elsewhere during any single trace window. */
        ULONGLONG retry=GetTickCount64()+RECHECK_MS;
        while (GetTickCount64()<retry) {
            Sleep(HOT_SAMPLE_MS);
            if (!read_sample(&s,msg,180)) break;
            hot=sustained_heat(&history,&s,GetTickCount64());
        }
    }
    if (placement.confirmed) {
        PROCESSOR_NUMBER original=placement.previous,restored;
        update_placement(&placement,NULL,GetTickCount64());
        assert(!placement.thread);
        assert(GetThreadIdealProcessorEx(child.hThread,&restored));
        assert(restored.Group==original.Group && restored.Number==original.Number);
    }
    wprintf(L"%ls (expected CPU %d -> %d; worker TID %lu)\n",msg,from,to,child.dwThreadId);
    wchar_t id[50]; swprintf(id,50,L"thread %lu (",child.dwThreadId);
    BOOL ok=source==s.lane[from].core && destination==s.lane[to].core && wcsstr(msg,id);
    TerminateProcess(child.hProcess,0); WaitForSingleObject(child.hProcess,5000);
    CloseHandle(child.hThread); CloseHandle(child.hProcess); CloseHandle(quit);
    return ok ? 0 : 9;
}
