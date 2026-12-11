/* Disposable Windows CI runner only. Core Temp input is a fixture; the worker,
   kernel context switches, installed service and scheduler are real. */
#include "thermal.h"
#undef NDEBUG
#include <assert.h>
static void policy_test(void) {
    Sample s={0}; s.cores=4;
    s.lane[0]=(Lane){1,0,0,TRUE,TRUE}; s.lane[1]=(Lane){2,0,0,TRUE,TRUE};
    s.lane[2]=(Lane){3,1,0,TRUE,TRUE}; s.lane[3]=(Lane){4,2,1,TRUE,TRUE};
    s.lane[4]=(Lane){5,3,2,TRUE,TRUE};
    s.temp[0]=92; s.temp[1]=68; s.temp[2]=50; s.temp[3]=99;
    s.load[0]=65; s.load[3]=90;
    assert(cooler_lane(&s,0)==2 && cooler_lane(&s,4)<0);
    s.load[1]=41; assert(cooler_lane(&s,0)<0);
    s.load[1]=0; s.temp[1]=84.5f; assert(cooler_lane(&s,0)<0);
    s.temp[0]=70; s.temp[1]=60; assert(cooler_lane(&s,0)<0);
    s.temp[0]=82; s.load[0]=75; s.mhz[0]=3000; s.mhz[1]=2400;
    assert(cooler_lane(&s,0)==2);
    s.load[0]=45; assert(cooler_lane(&s,0)==2);
    s.lane[1].present=FALSE; assert(cooler_lane(&s,0)<0);
    s.lane[1].present=TRUE; s.load[0]=75;
    s.mhz[1]=2600; assert(cooler_lane(&s,0)<0);
    s.mhz[1]=0; assert(cooler_lane(&s,0)<0);
    s.temp[0]=90; s.load[0]=20; assert(cooler_lane(&s,0)<0);
    s.load[0]=60; s.load[1]=39; assert(cooler_lane(&s,0)<0);
    s.load[1]=0;
    HeatHistory h={0};
    s.temp[0]=85.5f;
    for (DWORD t=0;t<7000;t+=HOT_SAMPLE_MS) assert(!sustained_heat(&h,&s,t));
    assert(!sustained_heat(&h,&s,6999));
    s.temp[1]=93; s.load[1]=75; /* A new hotspot cannot borrow the first core's dwell. */
    assert(sustained_heat(&h,&s,7000)==3);
    s.temp[0]=85;
    assert(!sustained_heat(&h,&s,8000));
    s.temp[0]=95;
    assert(!sustained_heat(&h,&s,9000));
    assert(!sustained_heat(&h,NULL,10000));
    for (DWORD t=11000;t<18000;t+=HOT_SAMPLE_MS) assert(!sustained_heat(&h,&s,t));
    s.lane[2].set_id++;
    assert(sustained_heat(&h,&s,18000)==3);
    assert(!sustained_heat(&h,&s,24000)); /* sleep / missing samples */
    s.temp[1]=79; s.load[1]=0;
    assert(cooler_allowed(&s,0,1)<0);
    s.lane[2].available=FALSE;
    assert(cooler_lane(&s,0)<0);
    /* Two reported tiers: performance cores may move within tier. */
    s.lane[4].tier=1; s.temp[2]=94; s.temp[3]=74; s.load[2]=80; s.load[3]=0;
    assert(cooler_lane(&s,3)==4);
    s.temp[3]=85; assert(cooler_lane(&s,3)<0);
    s.temp[3]=70; s.lane[2].available=TRUE;
    assert(hotspot_lanes(&s,15)==3); /* Both SMT lanes of the single hottest source. */
    Placement p={.active=TRUE,.from=0,.to=2,.source=s.lane[0],.target=s.lane[2]};
    s.temp[0]=78; s.temp[1]=82;
    update_placement(&p,&s,1000); assert(p.active && !p.recovering);
    s.temp[1]=75;
    update_placement(&p,&s,2000); update_placement(&p,NULL,3000);
    for (DWORD t=4000;t<11000;t+=1000) { update_placement(&p,&s,t); assert(p.active); }
    update_placement(&p,&s,11000); assert(!p.active);
}

static int load(int from,int to) {
    DWORD_PTR mask=((DWORD_PTR)1<<from)|((DWORD_PTR)1<<to);
    if (!SetThreadAffinityMask(GetCurrentThread(),mask)) return 2;
    PROCESSOR_NUMBER preferred={0,(BYTE)from,0};
    if (!SetThreadIdealProcessorEx(GetCurrentThread(),&preferred,NULL)) return 3;
    ULONGLONG end=GetTickCount64()+45000;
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
    if (argc==3) return load(atoi(argv[1]),atoi(argv[2]));
    policy_test();
    Sample s; wchar_t msg[180]={0};
    read_sample(&s,msg,180);
    wprintf(L"Topology reports %d physical cores. Initial status: %ls\n",s.cores,msg);
    if (argc==2 && strcmp(argv[1],"--sample")==0) {
        if (!read_sample(&s,msg,180)) { wprintf(L"%ls\n",msg); return 1; }
        for (int i=0;i<LANES;i++) if (s.lane[i].present)
            wprintf(L"CPU %d core %u class %u: %.1f C, load %lu%%\n",
                    i,s.lane[i].core,s.lane[i].tier,s.temp[s.lane[i].core],s.load[s.lane[i].core]);
        return 0;
    }
    int from=-1,to=-1;
    for (int i=0;i<LANES && from<0;i++) {
        if (!s.lane[i].available) continue;
        s.temp[s.lane[i].core]=95;
        s.load[s.lane[i].core]=80;
        to=cooler_lane(&s,i);
        if (to>=0) from=i; else { s.temp[s.lane[i].core]=55; s.load[s.lane[i].core]=0; }
    }
    if (from<0) { puts("No same-class test pair."); return 4; }
    HANDLE map=CreateFileMappingW(INVALID_HANDLE_VALUE,NULL,PAGE_READWRITE,0,4096,L"CoreTempMappingObjectEx");
    if (!map || GetLastError()==ERROR_ALREADY_EXISTS) return 5;
    BYTE *view=MapViewOfFile(map,FILE_MAP_WRITE,0,0,4096);
    if (!view) return 6;
    DWORD cores=(DWORD)s.cores,one=1,two=2;
    memcpy(view+1536,&cores,4); memcpy(view+1540,&one,4);
    memcpy(view+2688,&two,4);
    DWORD source_load=80;
    memcpy(view+4*s.lane[from].core,&source_load,4);
    for (int i=0;i<s.cores;i++) { float temp=i==s.lane[from].core ? 86 : 55; memcpy(view+1544+4*i,&temp,4); }
    if (!read_sample(&s,msg,180)) { wprintf(L"%ls\n",msg); return 7; }
    wchar_t path[MAX_PATH],command[2*MAX_PATH];
    GetModuleFileNameW(NULL,path,MAX_PATH);
    swprintf(command,2*MAX_PATH,L"\"%ls\" %d %d",path,from,to);
    STARTUPINFOW si={0}; si.cb=sizeof(si); PROCESS_INFORMATION child;
    if (!CreateProcessW(path,command,NULL,NULL,FALSE,0,NULL,NULL,&si,&child)) return 8;
    HANDLE quit=CreateEventW(NULL,TRUE,FALSE,NULL);
    HeatHistory history={0}; uint64_t hot=0;
    ULONGLONG start=GetTickCount64();
    do {
        if (!read_sample(&s,msg,180)) break;
        ULONGLONG now=GetTickCount64();
        hot=sustained_heat(&history,&s,now);
        if (now-start<DWELL_MS) assert(!hot);
        if (!hot) Sleep(history.tracking ? HOT_SAMPLE_MS : SAMPLE_MS);
    } while (!hot && GetTickCount64()-start<20000);
    int source=-1,destination=-1;
    Placement placement={0};
    if (hot) schedule_hotspot(&s,&history,&placement,hot,quit,msg,180,&source,&destination);
    update_placement(&placement,NULL,GetTickCount64());
    wprintf(L"%ls (expected CPU %d -> %d; worker TID %lu)\n",msg,from,to,child.dwThreadId);
    wchar_t id[50]; swprintf(id,50,L"thread %lu (",child.dwThreadId);
    BOOL ok=source==s.lane[from].core && destination==s.lane[to].core && wcsstr(msg,id);
    TerminateProcess(child.hProcess,0); WaitForSingleObject(child.hProcess,5000);
    CloseHandle(child.hThread); CloseHandle(child.hProcess); CloseHandle(quit);
    UnmapViewOfFile(view); CloseHandle(map);
    return ok ? 0 : 9;
}
