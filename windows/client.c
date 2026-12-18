#include "broker.h"

BOOL trace_installed(void) {
    SC_HANDLE scm=OpenSCManagerW(NULL,NULL,SC_MANAGER_CONNECT);
    if (!scm) return FALSE;
    SC_HANDLE svc=OpenServiceW(scm,BROKER_NAME,SERVICE_QUERY_STATUS|SERVICE_START);
    if (svc) CloseServiceHandle(svc);
    CloseServiceHandle(scm);
    return svc!=NULL;
}

static DWORD query(Request *req,Reply *reply,HANDLE quit) {
    SC_HANDLE scm=OpenSCManagerW(NULL,NULL,SC_MANAGER_CONNECT);
    SC_HANDLE svc=scm ? OpenServiceW(scm,BROKER_NAME,SERVICE_START|SERVICE_QUERY_STATUS) : NULL;
    DWORD error=svc ? 0 : GetLastError();
    if (scm) CloseServiceHandle(scm);
    if (!svc) return error;
    SERVICE_STATUS_PROCESS state;
    DWORD bytes,server;
    if (!QueryServiceStatusEx(svc,SC_STATUS_PROCESS_INFO,(BYTE *)&state,sizeof(state),&bytes))
        error=GetLastError();
    else if (state.dwCurrentState==SERVICE_STOPPED && !StartServiceW(svc,0,NULL)) {
        error=GetLastError();
        if (error==ERROR_SERVICE_ALREADY_RUNNING) error=0;
    }
    if (error) { CloseServiceHandle(svc); return error; }
    /* The service publishes its pipe before reporting RUNNING. */
    ULONGLONG deadline=GetTickCount64()+3000;
    while (state.dwCurrentState!=SERVICE_RUNNING && GetTickCount64()<deadline &&
           WaitForSingleObject(quit,50)==WAIT_TIMEOUT &&
           QueryServiceStatusEx(svc,SC_STATUS_PROCESS_INFO,(BYTE *)&state,sizeof(state),&bytes)) {}
    /* A 900 ms scheduler capture occupies the service's single connection.
       Sensor reads can wait for it, but never resubmit a trace request. */
    deadline=GetTickCount64()+(req->sensors ? 1500 : 500);
    HANDLE pipe;
    for (;;) {
        if (WaitForSingleObject(quit,0)!=WAIT_TIMEOUT) {
            CloseServiceHandle(svc); return ERROR_CANCELLED;
        }
        pipe=CreateFileW(PIPE_NAME,GENERIC_READ|FILE_WRITE_DATA,0,NULL,OPEN_EXISTING,
                         FILE_FLAG_OVERLAPPED|SECURITY_SQOS_PRESENT|SECURITY_IDENTIFICATION,NULL);
        if (pipe!=INVALID_HANDLE_VALUE) break;
        error=GetLastError();
        if (error!=ERROR_PIPE_BUSY || GetTickCount64()>=deadline) {
            CloseServiceHandle(svc); return error;
        }
        WaitNamedPipeW(PIPE_NAME,100);
    }
    /* Only trust a verified service instance for CPU attribution. */
    BOOL ok=QueryServiceStatusEx(svc,SC_STATUS_PROCESS_INFO,(BYTE *)&state,sizeof(state),&bytes) &&
            GetNamedPipeServerProcessId(pipe,&server) && state.dwProcessId==server;
    CloseServiceHandle(svc);
    if (ok) ok=exchange(pipe,req,sizeof(*req),TRUE,quit) && exchange(pipe,reply,sizeof(*reply),FALSE,quit);
    if (ok) { BYTE ack=1; exchange(pipe,&ack,sizeof(ack),TRUE,quit); }
    CloseHandle(pipe);
    if (!ok) return ERROR_SERVICE_NOT_ACTIVE;
    return reply->error;
}

DWORD request_temperatures(Temperatures *t,HANDLE quit) {
    Request req={.sensors=TRUE}; Reply reply={0};
    DWORD error=query(&req,&reply,quit);
    *t=reply.temperatures;
    return error;
}

#ifdef THERMALCORE_TEST
#define sample_switches sample_windows_switches
#endif
DWORD sample_switches(uint64_t hot,HANDLE quit,Candidate *winner,DWORD watch,int destination,BOOL *observed) {
    Request req={.hot=hot,.watch=watch,.destination=destination}; Reply reply={0};
    DWORD error=query(&req,&reply,quit);
    if (!error) {
        if (winner) *winner=reply.best;
        *observed=reply.observed;
    }
    return error;
}
