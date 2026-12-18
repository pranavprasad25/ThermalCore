#pragma once
#include "thermal.h"
#define BROKER_NAME L"ThermalCoreTrace"
#define PIPE_NAME L"\\\\.\\pipe\\ThermalCore.CpuTrace.5"
typedef struct { float celsius[LANES], mhz[LANES], watts, package_c; BOOL amd_package; BYTE kind[LANES]; } Temperatures;
DWORD read_temperatures(Temperatures *t);
DWORD request_temperatures(Temperatures *t, HANDLE quit);
typedef struct { BOOL sensors; uint64_t hot; DWORD watch; int destination; } Request;
typedef struct { Candidate best; Temperatures temperatures; BOOL observed; DWORD error; } Reply;

/* Message sizes are fixed. Cancel and drain pending I/O before freeing the
   OVERLAPPED storage on timeout, service shutdown or client disconnect. */
static inline BOOL exchange(HANDLE pipe, void *buffer, DWORD size, BOOL write, HANDLE quit) {
    OVERLAPPED ov={0}; DWORD bytes=0;
    ov.hEvent=CreateEventW(NULL,TRUE,FALSE,NULL);
    if (!ov.hEvent) return FALSE;
    BOOL ok=write ? WriteFile(pipe,buffer,size,&bytes,&ov) : ReadFile(pipe,buffer,size,&bytes,&ov);
    if (!ok && GetLastError()==ERROR_IO_PENDING) {
        HANDLE handles[]={quit,ov.hEvent};
        if (WaitForMultipleObjects(2,handles,FALSE,6000)!=WAIT_OBJECT_0+1) CancelIoEx(pipe,&ov);
        ok=GetOverlappedResult(pipe,&ov,&bytes,TRUE);
    }
    CloseHandle(ov.hEvent);
    return ok && bytes==size;
}
