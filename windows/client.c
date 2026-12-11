#include "broker.h"

DWORD sample_switches(const Sample *s,HANDLE quit,Candidate *winner,DWORD watch,int destination,BOOL *observed) {
    Request req={0}; Reply reply={0};
    req.watch=watch; req.destination=destination;
    if (!watch) for (int i=0;i<LANES;i++)
        if (cooler_lane(s,i)>=0) req.hot |= UINT64_C(1)<<i;
    WaitNamedPipeW(PIPE_NAME,500);
    HANDLE pipe=CreateFileW(PIPE_NAME,GENERIC_READ|FILE_WRITE_DATA,0,NULL,OPEN_EXISTING,
                            FILE_FLAG_OVERLAPPED|SECURITY_SQOS_PRESENT|SECURITY_IDENTIFICATION,NULL);
    if (pipe==INVALID_HANDLE_VALUE) return GetLastError();
    /* Only trust a verified service instance for CPU attribution. */
    SC_HANDLE scm=OpenSCManagerW(NULL,NULL,SC_MANAGER_CONNECT);
    SC_HANDLE svc=scm ? OpenServiceW(scm,BROKER_NAME,SERVICE_QUERY_STATUS) : NULL;
    SERVICE_STATUS_PROCESS state; DWORD bytes,server;
    BOOL ok=svc && QueryServiceStatusEx(svc,SC_STATUS_PROCESS_INFO,(BYTE *)&state,sizeof(state),&bytes) &&
            GetNamedPipeServerProcessId(pipe,&server) && state.dwProcessId==server;
    if (svc) CloseServiceHandle(svc);
    if (scm) CloseServiceHandle(scm);
    if (ok) ok=exchange(pipe,&req,sizeof(req),TRUE,quit) && exchange(pipe,&reply,sizeof(reply),FALSE,quit);
    if (ok) { BYTE ack=1; exchange(pipe,&ack,sizeof(ack),TRUE,quit); }
    CloseHandle(pipe);
    if (!ok) return ERROR_SERVICE_NOT_ACTIVE;
    if (reply.error) return reply.error;
    if (winner) *winner=reply.best;
    *observed=reply.observed;
    return 0;
}
