#include "thermal.h"

static BOOL same_login(HANDLE process) {
    HANDLE own=NULL, other=NULL;
    DWORD bytes;
    BOOL ok=OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&own) &&
            OpenProcessToken(process,TOKEN_QUERY,&other);
    /* UAC linked tokens can have different logon LUIDs. Compare user SIDs
       plus the interactive session so ordinary desktop apps are eligible. */
    if (ok) {
        union { TOKEN_USER user; BYTE buf[sizeof(TOKEN_USER)+SECURITY_MAX_SID_SIZE]; } x,y;
        ok=GetTokenInformation(own,TokenUser,&x,sizeof(x),&bytes) &&
           GetTokenInformation(other,TokenUser,&y,sizeof(y),&bytes) && EqualSid(x.user.User.Sid,y.user.User.Sid);
    }
    if (own) CloseHandle(own);
    if (other) CloseHandle(other);
    return ok;
}

void update_placement(Placement *p,const Sample *s,ULONGLONG now) {
    if (!p->active) return;
    BOOL same=s && (s->package_c>0)==p->package_mode && same_lane(s->lane[p->from],p->source) && same_lane(s->lane[p->to],p->target);
    BOOL cool=same && (p->package_mode ? s->package_c<=WARM_C :
        s->temp[p->source.core]<=WARM_C && s->temp[p->target.core]<=WARM_C);
    if (p->thread && (!same || !s->lane[p->to].available ||
        (p->package_mode ? cool : (s->temp[p->source.core]<=WARM_C ||
        s->temp[p->target.core]>=DEST_LIMIT_C || s->temp[p->target.core]>=p->target_c+GAP_C)) || now-p->requested>=10000)) {
        PROCESSOR_NUMBER current;
        if (GetThreadIdealProcessorEx(p->thread,&current) && current.Group==0 && current.Number==p->to)
            SetThreadIdealProcessorEx(p->thread,&p->previous,NULL);
        CloseHandle(p->thread); p->thread=NULL;
    }
    if (s && !same) { p->active=FALSE; return; }
    if (!cool) {
        p->recovering=FALSE;
    } else if (!p->recovering || now-p->last_sample>MAX_SAMPLE_GAP_MS) {
        p->recovery_start=now; p->recovering=TRUE;
    } else if (now-p->recovery_start>=DWELL_MS) p->active=FALSE;
    p->last_sample=now;
}

void schedule_hotspot(const Sample *s, HeatHistory *history,Placement *placement,uint64_t hot,HANDLE quit,
                      wchar_t *message,size_t capacity,int *source,int *destination) {
    if (placement->active || !hot) return;
    Candidate best={0};
    BOOL seen=FALSE;
    FILETIME capture_start;
    GetSystemTimeAsFileTime(&capture_start);
    DWORD error=sample_switches(hot,quit,&best,0,-1,&seen);
    if (error) {
        swprintf(message,capacity,L"Scheduler trace unavailable (Windows %lu). Run the ZIP setup.",error);
        return;
    }
    swprintf(message,capacity,L"Hot core detected. Waiting for eligible app activity.");
    if (!best.thread || best.source<0 || best.source>=LANES ||
        !(hot & (UINT64_C(1)<<best.source)) || WaitForSingleObject(quit,0)!=WAIT_TIMEOUT) return;
    HANDLE thread=OpenThread(THREAD_QUERY_INFORMATION|THREAD_SET_INFORMATION,FALSE,best.thread);
    if (!thread) return;
    DWORD pid=GetProcessIdOfThread(thread), session, ours;
    HANDLE process=NULL;
    FILETIME created,exited,kernel,user;
    GROUP_AFFINITY affinity;
    ULONG selected,defaults;
    DWORD_PTR process_mask,system_mask;
    Sample fresh;
    if (pid==GetCurrentProcessId() || !ProcessIdToSessionId(pid,&session) ||
        !ProcessIdToSessionId(GetCurrentProcessId(),&ours) || session!=ours) goto done;
    process=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,pid);
    if (!process || !same_login(process) || !GetThreadTimes(thread,&created,&exited,&kernel,&user) ||
        CompareFileTime(&created,&capture_start)>0 || !GetThreadGroupAffinity(thread,&affinity) || affinity.Group ||
        !GetProcessAffinityMask(process,&process_mask,&system_mask) ||
        !GetThreadSelectedCpuSets(thread,NULL,0,&selected) || selected ||
        !GetProcessDefaultCpuSets(process,NULL,0,&defaults) || defaults) goto done;
    if (!(affinity.Mask & process_mask & ((DWORD_PTR)1<<best.source))) goto done;
    BOOL valid=read_sample(&fresh,message,capacity);
    uint64_t ready=sustained_heat(history,valid ? &fresh : NULL,GetTickCount64());
    if (!valid) goto done;
    if (!(ready & (UINT64_C(1)<<best.source)) || !same_lane(s->lane[best.source],fresh.lane[best.source])) {
        swprintf(message,capacity,L"Source no longer meets the sustained heat rule.");
        goto done;
    }
    int target=cooler_allowed(&fresh,best.source,affinity.Mask & process_mask);
    if ((fresh.package_c>0)!=(s->package_c>0)) goto done;
    if (target<0) {
        swprintf(message,capacity,L"No eligible same-class receiver within this thread's allowed CPUs.");
        goto done;
    }
    /* A preference keeps app affinity intact even if the monitor is interrupted.
       Windows may decline. Report a handoff only after observing the destination. */
    PROCESSOR_NUMBER requested={0,(BYTE)target,0}, previous,current;
    if (!SetThreadIdealProcessorEx(thread,&requested,&previous)) goto done;
    *placement=(Placement){.active=TRUE,.from=best.source,.to=target,.previous=previous,
        .source=fresh.lane[best.source],.target=fresh.lane[target],.requested=GetTickCount64(),
        .package_mode=fresh.package_c>0,.source_c=fresh.temp[fresh.lane[best.source].core],.target_c=fresh.temp[fresh.lane[target].core]};
    error=sample_switches(0,quit,NULL,best.thread,target,&seen);
    if (!error && seen) {
        *source=fresh.lane[best.source].core; *destination=fresh.lane[target].core;
        swprintf(message,capacity,L"Observed thread %lu (PID %lu): CPU %d to CPU %d",best.thread,pid,best.source,target);
        placement->confirmed=TRUE; placement->thread=thread; thread=NULL;
    } else {
        if (GetThreadIdealProcessorEx(thread,&current) && current.Group==0 && current.Number==target)
            SetThreadIdealProcessorEx(thread,&previous,NULL);
        placement->active=FALSE;
        swprintf(message,capacity,L"Requested CPU %d for thread %lu. Placement unconfirmed.",target,best.thread);
    }
done:
    if (process) CloseHandle(process);
    if (thread) CloseHandle(thread);
}
