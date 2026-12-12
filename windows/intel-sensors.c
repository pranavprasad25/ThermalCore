/* Sensor access belongs to the installed Windows service. The pipe returns
   measurements only. Clients cannot select registers or driver operations. */
#include "broker.h"
#include <shlobj.h>
#include <intrin.h>

typedef HRESULT (WINAPI *OpenSensor)(HANDLE *);
typedef HRESULT (WINAPI *LoadSensorModule)(HANDLE,const BYTE *,SIZE_T);
typedef HRESULT (WINAPI *Execute)(HANDLE,const char *,const ULONG64 *,SIZE_T,ULONG64 *,SIZE_T,SIZE_T *);
static HMODULE library;
static HANDLE sensor;
static Execute execute;
static DWORD open_sensor(void) {
    wchar_t path[MAX_PATH];
    if (!library) {
        if (FAILED(SHGetFolderPathW(NULL,CSIDL_PROGRAM_FILES,NULL,SHGFP_TYPE_CURRENT,path)) ||
            wcscat_s(path,MAX_PATH,L"\\PawnIO\\PawnIOLib.dll")) return ERROR_PATH_NOT_FOUND;
        library=LoadLibraryExW(path,NULL,LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!library) return GetLastError();
    }
    OpenSensor open; LoadSensorModule load;
    FARPROC proc=GetProcAddress(library,"pawnio_open"); memcpy(&open,&proc,sizeof(open));
    proc=GetProcAddress(library,"pawnio_load"); memcpy(&load,&proc,sizeof(load));
    proc=GetProcAddress(library,"pawnio_execute"); memcpy(&execute,&proc,sizeof(execute));
    if (!open || !load || !execute) return ERROR_PROC_NOT_FOUND;
    DWORD len=GetModuleFileNameW(NULL,path,MAX_PATH);
    if (!len || len>=MAX_PATH) return ERROR_BAD_PATHNAME;
    wchar_t *name=wcsrchr(path,L'\\');
    if (!name || wcscpy_s(name+1,MAX_PATH-(name+1-path),L"IntelMSR.bin")) return ERROR_BAD_PATHNAME;
    HANDLE file=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);
    if (file==INVALID_HANDLE_VALUE) return GetLastError();
    BYTE blob[16384]; DWORD bytes=0, size=GetFileSize(file,NULL);
    BOOL ok=size>0 && size<=sizeof(blob) && ReadFile(file,blob,size,&bytes,NULL) && bytes==size;
    CloseHandle(file);
    if (!ok) return ERROR_INVALID_DATA;
    HANDLE h=NULL;
    HRESULT hr=open(&h);
    if (FAILED(hr)) return HRESULT_CODE(hr);
    hr=load(h,blob,bytes);
    if (FAILED(hr)) { CloseHandle(h); return HRESULT_CODE(hr); }
    sensor=h;
    return ERROR_SUCCESS;
}

static BOOL read_register(ULONG64 index,ULONG64 *value) {
    SIZE_T count=0;
    return SUCCEEDED(execute(sensor,"ioctl_read_msr",&index,1,value,1,&count)) && count==1;
}

DWORD read_temperatures(Temperatures *t) {
    /* Cache the last poll briefly when several clients or a placement recheck
       request the same hardware counters. */
    static ULONGLONG last, energy_time;
    static DWORD energy, last_error;
    static Temperatures cached;
    ULONGLONG now=GetTickCount64();
    if (last && now-last<250) { *t=cached; return last_error; }
    last=now;
    ZeroMemory(&cached,sizeof(cached));
    Sample topology={0};
    last_error=ERROR_NOT_SUPPORTED;
    if (!read_topology(&topology)) return last_error;
    if (!sensor && (last_error=open_sensor())!=0) return last_error;
    BOOL sampled[LANES]={0};
    int count=0;
    for (int cpu=0;cpu<LANES;cpu++) {
        Lane lane=topology.lane[cpu];
        if (!lane.present || sampled[lane.core]) continue;
        DWORD_PTR previous=SetThreadAffinityMask(GetCurrentThread(),(DWORD_PTR)1<<cpu);
        if (!previous) continue;
        ULONG64 target=0,thermal=0,perf=0;
        if (GetCurrentProcessorNumber()==(DWORD)cpu &&
            read_register(0x1a2,&target) && read_register(0x19c,&thermal) && (thermal & (1ULL<<31))) {
            int tj=(int)((target>>16)&255);
            int c=tj-(int)((thermal>>16)&127);
            if (tj>=60 && tj<=125 && c>0 && c<=125) {
                sampled[lane.core]=TRUE; count++;
                float mhz=0;
                /* Raptor Lake uses a 100 MHz reference clock. Other models
                   use the clock reported by Windows in the client. */
                int info[4]; __cpuid(info,1);
                unsigned model=((info[0]>>12)&0xf0)|((info[0]>>4)&15);
                if ((model==0xba || model==0xb7 || model==0xbf) && read_register(0x198,&perf))
                    mhz=(float)((perf>>8)&255)*100.0f;
                for (int i=0;i<LANES;i++) if (topology.lane[i].present && topology.lane[i].core==lane.core) {
                    cached.celsius[i]=(float)c; cached.mhz[i]=mhz;
                }
            }
        }
        if (!SetThreadAffinityMask(GetCurrentThread(),previous)) return ERROR_INVALID_STATE;
    }
    ULONG64 units=0,counter=0;
    if (count && read_register(0x606,&units) && read_register(0x611,&counter)) {
        if (energy_time && now>energy_time && now-energy_time<10000) {
            double joules=(DWORD)((DWORD)counter-energy)/(double)(1u<<((units>>8)&31));
            cached.watts=(float)(joules*1000/(now-energy_time));
        }
        energy=(DWORD)counter; energy_time=now;
    }
    if (!count) { CloseHandle(sensor); sensor=NULL; energy_time=0; }
    *t=cached;
    last_error=count==topology.cores ? ERROR_SUCCESS : ERROR_NOT_SUPPORTED;
    return last_error;
}
