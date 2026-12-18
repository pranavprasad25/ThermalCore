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
static BOOL amd, ratio_clock, package_dts, core_types;
static struct {
    Lane lane;
    int tj;
    BYTE kind;
} intel_core[LANES];
static DWORD energy_scale;
static ULONGLONG calibration_time;

static DWORD open_sensor(void) {
    int info[4];
    __cpuid(info,0);
    amd=info[1]==0x68747541 && info[3]==0x69746e65 && info[2]==0x444d4163;
    BOOL intel=info[1]==0x756e6547 && info[3]==0x49656e69 && info[2]==0x6c65746e;
    if (!amd && !intel) return ERROR_NOT_SUPPORTED;
    if (intel) {
        int max_leaf=info[0];
        __cpuid(info,1);
        ratio_clock=raptor_lake((unsigned)info[0]);
        core_types=ratio_clock && max_leaf>=0x1a;
        if (max_leaf>=6) {
            __cpuid(info,6);
            package_dts=(info[0] & (1<<6))!=0;
        }
        calibration_time=0;
    }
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
    if (!name || wcscpy_s(name+1,MAX_PATH-(name+1-path),amd ? L"AMDFamily17.bin" : L"IntelMSR.bin")) return ERROR_BAD_PATHNAME;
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

static float read_ryzen(void) {
    HANDLE mutex=CreateMutexExW(NULL,L"Global\\Access_PCI",0,SYNCHRONIZE|MUTEX_MODIFY_STATE);
    if (!mutex) return 0;
    DWORD wait=WaitForSingleObject(mutex,30);
    float result=0;
    if (wait==WAIT_OBJECT_0 || wait==WAIT_ABANDONED) {
        ULONG64 address=0x59800,value=0;
        SIZE_T count=0;
        if (SUCCEEDED(execute(sensor,"ioctl_read_smn",&address,1,&value,1,&count)) && count==1)
            result=ryzen_control_temperature((uint32_t)value);
        ReleaseMutex(mutex);
    }
    CloseHandle(mutex);
    return result;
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
    if (amd) {
        cached.amd_package=TRUE;
        cached.package_c=read_ryzen();
        *t=cached;
        last_error=cached.package_c>0 ? ERROR_SUCCESS : ERROR_NOT_SUPPORTED;
        return last_error;
    }
    /* Recheck calibration on resume, after a long pause and once a minute.
       Core temperatures, frequency and energy counters are always live. */
    if (!calibration_time || now-calibration_time>=60000 || (energy_time && now-energy_time>=10000)) {
        ZeroMemory(intel_core,sizeof(intel_core));
        energy_scale=0;
        calibration_time=now;
    }
    float degrees[LANES]={0}, clocks[LANES]={0};
    int count=0;
    DWORD_PTR original=0;
    for (int cpu=0;cpu<LANES;cpu++) {
        Lane lane=topology.lane[cpu];
        int core=lane.core;
        if (!lane.present || degrees[core]>0) continue;
        DWORD_PTR previous=SetThreadAffinityMask(GetCurrentThread(),(DWORD_PTR)1<<cpu);
        if (!previous) continue;
        if (!original) original=previous;
        if (GetCurrentProcessorNumber()!=(DWORD)cpu) continue;
        if (!same_lane(intel_core[core].lane,lane)) {
            ULONG64 target=0;
            if (!read_register(0x1a2,&target)) continue;
            int tj=(int)((target>>16)&255);
            if (tj<60 || tj>125) continue;
            if (core_types) {
                int native[4];
                __cpuidex(native,0x1a,0);
                BYTE kind=(unsigned)native[0]>>24;
                intel_core[core].kind=kind==INTEL_P_CORE || kind==INTEL_E_CORE ? kind : CORE_UNKNOWN;
            }
            intel_core[core].tj=tj;
            intel_core[core].lane=lane;
        }
        ULONG64 thermal=0,perf=0;
        if (!read_register(0x19c,&thermal) || !(thermal & (1ULL<<31))) continue;
        int c=intel_core[core].tj-(int)((thermal>>16)&255);
        if (c<=0 || c>125) continue;
        degrees[core]=(float)c;
        count++;
        if (ratio_clock && read_register(0x198,&perf))
            clocks[core]=(float)((perf>>8)&255)*100.0f;
    }
    if (original && !SetThreadAffinityMask(GetCurrentThread(),original)) {
        last_error=ERROR_INVALID_STATE;
        return last_error;
    }
    for (int i=0;i<LANES;i++) if (topology.lane[i].present) {
        int core=topology.lane[i].core;
        if (degrees[core]>0) cached.kind[i]=intel_core[core].kind;
        cached.celsius[i]=degrees[core];
        cached.mhz[i]=clocks[core];
    }
    ULONG64 units=0,counter=0;
    if (count && !energy_scale && read_register(0x606,&units))
        energy_scale=1u<<((units>>8)&31);
    if (count && energy_scale && read_register(0x611,&counter)) {
        if (energy_time && now>energy_time && now-energy_time<10000) {
            double joules=(DWORD)((DWORD)counter-energy)/(double)energy_scale;
            cached.watts=(float)(joules*1000/(now-energy_time));
        }
        energy=(DWORD)counter; energy_time=now;
    }
    /* Some Intel CPUs expose a package DTS even when a core DTS is unavailable. */
    if (count<topology.cores && package_dts) {
        ULONG64 target=0,status=0;
        if (read_register(0x1a2,&target) && read_register(0x1b1,&status) && (status & (1ULL<<31))) {
            int tj=(target>>16)&255, c=tj-(int)((status>>16)&255);
            if (tj>=60 && tj<=125 && c>0 && c<=125) cached.package_c=(float)c;
        }
    }
    if (!count && !cached.package_c) { CloseHandle(sensor); sensor=NULL; energy_time=0; }
    *t=cached;
    last_error=count==topology.cores || cached.package_c>0 ? ERROR_SUCCESS : ERROR_NOT_SUPPORTED;
    return last_error;
}
