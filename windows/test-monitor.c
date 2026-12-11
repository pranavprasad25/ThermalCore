/* Disposable Windows CI runner only. Core Temp input is a fixture; the worker,
   kernel context switches, installed service and scheduler are real. */
#include "thermal.h"
#include <assert.h>
static void policy_test(void) {
    Sample s={0}; s.cores=4;
    s.lane[0]=(Lane){1,0,0,TRUE,TRUE}; s.lane[1]=(Lane){2,0,0,TRUE,TRUE};
    s.lane[2]=(Lane){3,1,0,TRUE,TRUE}; s.lane[3]=(Lane){4,2,1,TRUE,TRUE};
    s.lane[4]=(Lane){5,3,2,TRUE,TRUE};
    s.temp[0]=80; s.temp[1]=68; s.temp[2]=50; s.temp[3]=85;
    assert(cooler_lane(&s,0)==2 && cooler_lane(&s,4)<0);
    s.load[1]=46; assert(cooler_lane(&s,0)<0);
    s.load[1]=0; s.temp[1]=74.5f; assert(cooler_lane(&s,0)<0);
    s.temp[0]=70; s.temp[1]=60; assert(cooler_lane(&s,0)<0);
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
    if (argc==3) return load(atoi(argv[1]),atoi(argv[2]));
    policy_test();
    Sample s; wchar_t msg[180]={0};
    read_sample(&s,msg,180);
    wprintf(L"Topology reports %d physical cores. Initial status: %ls\n",s.cores,msg);
    int from=-1,to=-1;
    for (int i=0;i<LANES && from<0;i++) {
        if (!s.lane[i].available) continue;
        s.temp[s.lane[i].core]=82;
        to=cooler_lane(&s,i);
        if (to>=0) from=i; else s.temp[s.lane[i].core]=55;
    }
    if (from<0) { puts("No same-class test pair."); return 4; }
    HANDLE map=CreateFileMappingW(INVALID_HANDLE_VALUE,NULL,PAGE_READWRITE,0,4096,L"CoreTempMappingObjectEx");
    if (!map || GetLastError()==ERROR_ALREADY_EXISTS) return 5;
    BYTE *view=MapViewOfFile(map,FILE_MAP_WRITE,0,0,4096);
    if (!view) return 6;
    DWORD cores=(DWORD)s.cores,one=1,two=2;
    memcpy(view+1536,&cores,4); memcpy(view+1540,&one,4);
    memcpy(view+2688,&two,4);
    for (int i=0;i<s.cores;i++) { float temp=i==s.lane[from].core ? 82 : 55; memcpy(view+1544+4*i,&temp,4); }
    if (!read_sample(&s,msg,180)) { wprintf(L"%ls\n",msg); return 7; }
    wchar_t path[MAX_PATH],command[2*MAX_PATH];
    GetModuleFileNameW(NULL,path,MAX_PATH);
    swprintf(command,2*MAX_PATH,L"\"%ls\" %d %d",path,from,to);
    STARTUPINFOW si={0}; si.cb=sizeof(si); PROCESS_INFORMATION child;
    if (!CreateProcessW(path,command,NULL,NULL,FALSE,0,NULL,NULL,&si,&child)) return 8;
    HANDLE quit=CreateEventW(NULL,TRUE,FALSE,NULL);
    Sleep(500);
    int source=-1,destination=-1;
    schedule_hotspot(&s,quit,msg,180,&source,&destination);
    wprintf(L"%ls (expected CPU %d -> %d; worker TID %lu)\n",msg,from,to,child.dwThreadId);
    wchar_t id[50]; swprintf(id,50,L"thread %lu (",child.dwThreadId);
    BOOL ok=source==s.lane[from].core && destination==s.lane[to].core && wcsstr(msg,id);
    TerminateProcess(child.hProcess,0); WaitForSingleObject(child.hProcess,5000);
    CloseHandle(child.hThread); CloseHandle(child.hProcess); CloseHandle(quit);
    UnmapViewOfFile(view); CloseHandle(map);
    return ok ? 0 : 9;
}
