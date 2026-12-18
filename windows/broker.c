#include "thermal.h"
#include <evntrace.h>
#include <evntcons.h>
#include <objbase.h>
#include "broker.h"

/* A short, in-memory capture measures running time on each hot execution lane.
   Ignore the first switch, which has no known start time in this capture. */
typedef struct { DWORD tid; ULONGLONG ticks; } Usage;
typedef struct { DWORD tid; unsigned cpu; LONGLONG time; } LastRun;
typedef struct {
    LastRun recent[2048];
    int target[LANES];
    LONGLONG last[LANES];
    DWORD running[LANES], watch;
    int destination;
    BOOL observed;
    Usage usage[LANES][32];
    TRACEHANDLE reader;
} Capture;
static const GUID thread_events={0x3d6fa8d1,0xfe05,0x11d0,{0x9d,0xda,0x00,0xc0,0x4f,0xd7,0xba,0x7c}};

/* Windows thread IDs often share their low bits. Keep distinct IDs in each
   bucket so unrelated activity cannot overwrite the candidate's last CPU. */
static LastRun *recent_thread(Capture *c,DWORD tid) {
    unsigned start=((tid>>2)%256)*8;
    for (unsigned i=start;i<start+8;i++)
        if (!c->recent[i].tid || c->recent[i].tid==tid) return &c->recent[i];
    return NULL;
}

static void WINAPI switching(EVENT_RECORD *event) {
    Capture *c=event->UserContext;
    unsigned cpu=event->BufferContext.ProcessorIndex;
    if (cpu>=LANES || event->EventHeader.EventDescriptor.Opcode!=36 ||
        !IsEqualGUID(&event->EventHeader.ProviderId,&thread_events) || event->UserDataLength<8) return;
    DWORD ids[2];
    memcpy(ids,event->UserData,sizeof(ids)); /* new and old thread IDs */
    if (c->watch && (ids[0]==c->watch || ids[1]==c->watch) && (int)cpu==c->destination) c->observed=TRUE;
    LONGLONG now=event->EventHeader.TimeStamp.QuadPart;
    if (!c->watch && ids[0]) {
        LastRun *last=recent_thread(c,ids[0]);
        if (last && now>=last->time) *last=(LastRun){ids[0],cpu,now};
    }
    if (c->target[cpu]<0) return;
    if (ids[1] && ids[1]==c->running[cpu] && c->last[cpu] && now>c->last[cpu]) {
        for (size_t i=0;i<32;i++) {
            Usage *u=&c->usage[cpu][i];
            if (!u->tid || u->tid==ids[1]) {
                u->tid=ids[1]; u->ticks+=(ULONGLONG)(now-c->last[cpu]); break;
            }
        }
    }
    c->last[cpu]=now; c->running[cpu]=ids[0];
}

static DWORD WINAPI consume(void *p) {
    Capture *c=p;
    return ProcessTrace(&c->reader,1,NULL,NULL);
}

static BOOL belongs_to_client(DWORD tid,HANDLE client,DWORD session);

static DWORD capture(const Request *request, HANDLE quit, Reply *reply,HANDLE client,DWORD client_session) {
    struct { EVENT_TRACE_PROPERTIES prop; wchar_t name[100]; } config={0};
    EVENT_TRACE_PROPERTIES *p=&config.prop;
    Capture c={0};
    wchar_t name[96];
    swprintf(name,96,L"ThermalCore-CPU-%lu",GetCurrentProcessId());
    c.watch=request->watch; c.destination=request->destination;
    for (int i=0;i<LANES;i++) c.target[i]=(request->hot & (UINT64_C(1)<<i)) ? 0 : -1;
    p->Wnode.BufferSize=sizeof(config);
    p->Wnode.Flags=WNODE_FLAG_TRACED_GUID;
    p->Wnode.ClientContext=1;
    if (FAILED(CoCreateGuid(&p->Wnode.Guid))) return ERROR_GEN_FAILURE;
    p->LogFileMode=EVENT_TRACE_REAL_TIME_MODE | EVENT_TRACE_SYSTEM_LOGGER_MODE;
    p->EnableFlags=EVENT_TRACE_FLAG_CSWITCH;
    p->BufferSize=16; p->FlushTimer=1;
    p->LoggerNameOffset=sizeof(EVENT_TRACE_PROPERTIES);
    TRACEHANDLE session=0;
    DWORD error=StartTraceW(&session,name,p);
    if (error!=ERROR_SUCCESS) return error;

    EVENT_TRACE_LOGFILEW log={0};
    log.LoggerName=name;
    log.ProcessTraceMode=PROCESS_TRACE_MODE_REAL_TIME | PROCESS_TRACE_MODE_EVENT_RECORD | PROCESS_TRACE_MODE_RAW_TIMESTAMP;
    log.Context=&c; log.EventRecordCallback=switching;
    c.reader=OpenTraceW(&log);
    HANDLE reader=NULL;
    if (c.reader==INVALID_PROCESSTRACE_HANDLE) error=GetLastError();
    else if (!(reader=CreateThread(NULL,0,consume,&c,0,NULL))) error=GetLastError();
    else if (WaitForSingleObject(quit,900)==WAIT_OBJECT_0) error=ERROR_CANCELLED;
    DWORD stopped=ControlTraceW(session,NULL,p,EVENT_TRACE_CONTROL_STOP);
    if (stopped!=ERROR_SUCCESS && c.reader!=INVALID_PROCESSTRACE_HANDLE) CloseTrace(c.reader);
    if (reader) {
        WaitForSingleObject(reader,INFINITE);
        DWORD consumed;
        if (!error && GetExitCodeThread(reader,&consumed) && consumed) error=consumed;
        CloseHandle(reader);
    }
    if (stopped==ERROR_SUCCESS && c.reader!=INVALID_PROCESSTRACE_HANDLE) CloseTrace(c.reader);
    if (!error && (stopped || p->EventsLost || p->RealTimeBuffersLost)) error=ERROR_INVALID_DATA;
    if (error) return error;
    reply->observed=c.observed;
    Candidate *winner=&reply->best;
    if (!request->watch) {
        LARGE_INTEGER freq;
        QueryPerformanceFrequency(&freq);
        for (int i=0;i<LANES;i++) for (int j=0;j<32;j++) {
            Usage u=c.usage[i][j];
            if (u.ticks<=(ULONGLONG)freq.QuadPart/8 || u.ticks<=winner->duration) continue;
            LastRun *last=recent_thread(&c,u.tid);
            if (!u.tid || !last || last->tid!=u.tid || last->cpu!=(unsigned)i) continue;
            if (belongs_to_client(u.tid,client,client_session))
                *winner=(Candidate){u.tid,i,c.target[i],u.ticks};
        }
    }
    return ERROR_SUCCESS;
}


/* The service can read kernel switches. All placement decisions and thread
   preference changes run in the signed-in user's ordinary tray process. */
#include <sddl.h>
static SERVICE_STATUS_HANDLE registration;
static HANDLE shutdown_event;
static SERVICE_STATUS state={.dwServiceType=SERVICE_WIN32_OWN_PROCESS};

static void report(DWORD status,DWORD error) {
    state.dwCurrentState=status; state.dwWin32ExitCode=error;
    state.dwControlsAccepted=status==SERVICE_RUNNING ? SERVICE_ACCEPT_STOP|SERVICE_ACCEPT_SHUTDOWN : 0;
    state.dwWaitHint=status==SERVICE_STOP_PENDING ? 6000 : 0;
    SetServiceStatus(registration,&state);
}

static DWORD WINAPI control(DWORD code,DWORD type,void *data,void *context) {
    (void)type;(void)data;(void)context;
    if (code==SERVICE_CONTROL_STOP || code==SERVICE_CONTROL_SHUTDOWN) {
        report(SERVICE_STOP_PENDING,0); SetEvent(shutdown_event);
    }
    return NO_ERROR;
}

static BOOL accept_client(HANDLE pipe) {
    OVERLAPPED ov={0}; ov.hEvent=CreateEventW(NULL,TRUE,FALSE,NULL);
    if (!ov.hEvent) return FALSE;
    BOOL ok=ConnectNamedPipe(pipe,&ov);
    if (!ok) {
        DWORD error=GetLastError();
        if (error==ERROR_PIPE_CONNECTED) ok=TRUE;
        else if (error==ERROR_IO_PENDING) {
            HANDLE handles[]={shutdown_event,ov.hEvent};
            /* Release the entire broker working set after a minute without clients. */
            if (WaitForMultipleObjects(2,handles,FALSE,60000)!=WAIT_OBJECT_0+1) CancelIoEx(pipe,&ov);
            DWORD bytes; ok=GetOverlappedResult(pipe,&ov,&bytes,TRUE);
        }
    }
    CloseHandle(ov.hEvent); return ok;
}

static BOOL belongs_to_client(DWORD tid,HANDLE client,DWORD session) {
    HANDLE thread=OpenThread(THREAD_QUERY_LIMITED_INFORMATION,FALSE,tid);
    if (!thread) return FALSE;
    DWORD pid=GetProcessIdOfThread(thread), other_session;
    HANDLE proc=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,pid), token=NULL;
    union {TOKEN_USER u; BYTE bytes[sizeof(TOKEN_USER)+SECURITY_MAX_SID_SIZE];} a,b;
    DWORD n;
    BOOL ok=proc && ProcessIdToSessionId(pid,&other_session) && session==other_session &&
        OpenProcessToken(proc,TOKEN_QUERY,&token) && GetTokenInformation(token,TokenUser,&a,sizeof(a),&n) &&
        GetTokenInformation(client,TokenUser,&b,sizeof(b),&n) && EqualSid(a.u.User.Sid,b.u.User.Sid);
    if (token) CloseHandle(token);
    if (proc) CloseHandle(proc);
    CloseHandle(thread); return ok;
}

static DWORD serve(void) {
    PSECURITY_DESCRIPTOR sd=NULL;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
        L"D:P(A;;GA;;;SY)(A;;0x12008b;;;IU)(A;;0x12008b;;;BA)",SDDL_REVISION_1,&sd,NULL)) return GetLastError();
    SECURITY_ATTRIBUTES sa={sizeof(sa),sd,FALSE};
    HANDLE pipe=CreateNamedPipeW(PIPE_NAME,PIPE_ACCESS_DUPLEX|FILE_FLAG_OVERLAPPED|FILE_FLAG_FIRST_PIPE_INSTANCE,
                PIPE_TYPE_MESSAGE|PIPE_READMODE_MESSAGE|PIPE_WAIT|PIPE_REJECT_REMOTE_CLIENTS,1,1024,1024,0,&sa);
    DWORD error=pipe==INVALID_HANDLE_VALUE ? GetLastError() : 0;
    LocalFree(sd);
    if (error) return error;
    report(SERVICE_RUNNING,0);
    ULONGLONG next_window=0;
    int captures=0;
    while (WaitForSingleObject(shutdown_event,0)==WAIT_TIMEOUT && accept_client(pipe)) {
        Request request={0}; Reply reply={0};
        ULONG pid,session,process_session;
        if (GetNamedPipeClientProcessId(pipe,&pid) && GetNamedPipeClientSessionId(pipe,&session) &&
            exchange(pipe,&request,sizeof(request),FALSE,shutdown_event)) {
            HANDLE proc=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,pid),token=NULL;
            if (proc && ProcessIdToSessionId(pid,&process_session) && process_session==session &&
                OpenProcessToken(proc,TOKEN_QUERY,&token)) {
                ULONGLONG now=GetTickCount64();
                if (now>=next_window) { captures=0; next_window=now+15000; }
                if (!valid_request(&request)) reply.error=ERROR_INVALID_PARAMETER;
                else if (request.sensors) reply.error=read_temperatures(&reply.temperatures);
                else if (captures>=2) reply.error=ERROR_RETRY;
                else if (request.watch && (request.destination<0 || request.destination>=LANES ||
                          !belongs_to_client(request.watch,token,session))) reply.error=ERROR_ACCESS_DENIED;
                else {
                    captures++;
                    reply.error=capture(&request,shutdown_event,&reply,token,session);
                }
                CloseHandle(token);
            } else reply.error=ERROR_ACCESS_DENIED;
            if (proc) CloseHandle(proc);
            if (exchange(pipe,&reply,sizeof(reply),TRUE,shutdown_event)) {
                /* Wait for the client to consume its reply before disconnecting. */
                BYTE ack; exchange(pipe,&ack,sizeof(ack),FALSE,shutdown_event);
            }
        }
        DisconnectNamedPipe(pipe);
    }
    CloseHandle(pipe);
    return 0;
}

static void WINAPI service_main(DWORD argc,wchar_t **argv) {
    (void)argc;(void)argv;
    registration=RegisterServiceCtrlHandlerExW(BROKER_NAME,control,NULL);
    if (!registration) return;
    shutdown_event=CreateEventW(NULL,TRUE,FALSE,NULL);
    if (!shutdown_event) { report(SERVICE_STOPPED,GetLastError()); return; }
    report(SERVICE_START_PENDING,0);
    DWORD error=serve(); report(SERVICE_STOPPED,error); CloseHandle(shutdown_event);
}

int main(void) {
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32);
    SERVICE_TABLE_ENTRYW entries[]={{BROKER_NAME,service_main},{NULL,NULL}};
    return StartServiceCtrlDispatcherW(entries) ? 0 : 1;
}
