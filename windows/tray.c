/* One native process owns both the scheduler and its optional floating window. */
#include "thermal.h"
#include <shellapi.h>
#include <windowsx.h>

#define TRAY_EVENT (WM_APP+1)
#define REFRESH (WM_APP+2)
#define SHOW_PANEL (WM_APP+3)
#define HEAT_ALERT (WM_APP+4)
static const wchar_t class_name[]=L"ThermalCore.Resident.2";
static CRITICAL_SECTION lock;
static HANDLE quit, worker, update_thread;
static HWND toggle_button, update_button;
static BOOL stopping, prompting;
DWORD WINAPI check_update(void *unused);
#define MONITOR_STOPPED (WM_APP+5)
#define TOGGLE 101
#define CHECK_UPDATE 102
static NOTIFYICONDATAW icon;
static UINT taskbar_created;
static HFONT font, heading;
static HBRUSH paper;
typedef struct {
    Sample sample;
    BOOL valid, broker;
    int source,destination;
    wchar_t status[180],last[180];
} View;
static View live;

/* Optional diagnostics can read this session's most recent complete frame.
   The scheduler never consumes data from this mapping. */
typedef struct {
    volatile LONG sequence;
    DWORD cores;
    ULONGLONG time_ms;
    float temp[LANES];
    DWORD load[LANES];
    float mhz[LANES], watts;
} SensorFrame;

static void publish_frame(HWND window,SensorFrame *frame,const View *next,ULONGLONG now) {
    if (frame) {
        InterlockedIncrement(&frame->sequence);
        frame->cores=next->valid ? (DWORD)next->sample.cores : 0;
        frame->time_ms=now;
        memcpy(frame->temp,next->sample.temp,sizeof(frame->temp));
        memcpy(frame->load,next->sample.load,sizeof(frame->load));
        memcpy(frame->mhz,next->sample.mhz,sizeof(frame->mhz));
        frame->watts=next->sample.watts;
        InterlockedIncrement(&frame->sequence);
    }
    EnterCriticalSection(&lock); live=*next; LeaveCriticalSection(&lock);
    if (IsWindowVisible(window)) PostMessageW(window,REFRESH,0,0);
}

static DWORD WINAPI monitor(void *arg) {
    HWND window=arg;
    HANDLE map=CreateFileMappingW(INVALID_HANDLE_VALUE,NULL,PAGE_READWRITE,0,sizeof(SensorFrame),L"Local\\\\ThermalCore.Telemetry.1");
    SensorFrame *frame=NULL;
    if (map && GetLastError()!=ERROR_ALREADY_EXISTS) frame=MapViewOfFile(map,FILE_MAP_WRITE,0,0,sizeof(*frame));
    View next={0};
    next.source=next.destination=-1;
    HeatHistory history={0};
    Placement placement={0};
    ULONGLONG retry=0, next_alert=0, check_service=0;
    BOOL alerted=FALSE, first=TRUE;
    while (WaitForSingleObject(quit,0)==WAIT_TIMEOUT) {
        ULONGLONG started=GetTickCount64();
        next.valid=read_sample(&next.sample,next.status,180);
        ULONGLONG now=GetTickCount64();
        if (now>=check_service) {
            next.broker=trace_installed();
            check_service=now+60000;
        }
        uint64_t ready=sustained_heat(&history,next.valid ? &next.sample : NULL,now);
        update_placement(&placement,next.valid ? &next.sample : NULL,now);
        if (!history.tracking) alerted=FALSE;
        if (next.valid) {
            uint64_t eligible=hotspot_lanes(&next.sample,ready);
            /* A faster placement check need not generate extra desktop alerts. */
            if (ready && !alerted && now>=next_alert) {
                for (int i=0;i<LANES;i++) {
                    if (!(ready & (UINT64_C(1)<<i)) || now-history.since[i]<ALERT_MS) continue;
                    PostMessageW(window,HEAT_ALERT,0,0);
                    alerted=TRUE; next_alert=now+60000;
                    break;
                }
            }
            if (placement.active) {
                int a=placement.source.core,b=placement.target.core;
                if (placement.package_mode)
                    swprintf(next.status,180,L"Observed handoff. Core %d load %lu%%. Core %d load %lu%%.",
                             a,next.sample.load[a],b,next.sample.load[b]);
                else swprintf(next.status,180,L"%ls. Core %d %.1f → %.1f °C. Core %d %.1f → %.1f °C.",
                         placement.confirmed ? L"Observed handoff" : L"Placement unconfirmed",
                         a,placement.source_c,next.sample.temp[a],b,placement.target_c,next.sample.temp[b]);
            } else if (eligible && now>=retry) {
                int from=-1,to=-1;
                wcscpy(next.status,L"Checking which application thread is active on the hot core.");
                publish_frame(window,frame,&next,now);
                next.valid=schedule_hotspot(&next.sample,&history,&placement,eligible,quit,next.status,180,&from,&to);
                now=history.last;
                retry=GetTickCount64()+(placement.active ? RETRY_MS : RECHECK_MS);
                if (from>=0) {
                    SYSTEMTIME t; GetLocalTime(&t);
                    next.source=from; next.destination=to;
                    swprintf(next.last,180,L"%02d:%02d:%02d  %ls",t.wHour,t.wMinute,t.wSecond,next.status);
                }
            } else if (ready && !eligible) wcscpy(next.status,L"Sustained heat. No eligible same-class destination available.");
            else if (eligible) wcscpy(next.status,L"Hotspot detected. Waiting for the placement cooldown.");
            else if (!ready && history.tracking) wcscpy(next.status,L"Checking whether heat and CPU load persist.");
            else if (!ready && next.sample.package_c>0) wcscpy(next.status,L"Monitoring CPU temperature and per-core load and clock.");
            else if (!ready) wcscpy(next.status,L"Monitoring core temperatures, load and clock speeds.");
        }
        publish_frame(window,frame,&next,now);
        DWORD interval=history.tracking || placement.thread ? HOT_SAMPLE_MS : SAMPLE_MS;
        ULONGLONG elapsed=GetTickCount64()-started;
        DWORD remaining=elapsed<interval ? interval-(DWORD)elapsed : 0;
        if (first && next.sample.cores) remaining=550;
        first=FALSE;
        if (WaitForSingleObject(quit,remaining)!=WAIT_TIMEOUT) break;
    }
    update_placement(&placement,NULL,GetTickCount64());
    if (frame) {
        InterlockedIncrement(&frame->sequence); frame->cores=0; InterlockedIncrement(&frame->sequence);
        UnmapViewOfFile(frame);
    }
    if (map) CloseHandle(map);
    close_counters();
    PostMessageW(window,MONITOR_STOPPED,0,0);
    return 0;
}

static void tray(HWND window, DWORD op) {
    if (Shell_NotifyIconW(op,&icon) && op==NIM_ADD) {
        icon.uVersion=NOTIFYICON_VERSION_4;
        Shell_NotifyIconW(NIM_SETVERSION,&icon);
        KillTimer(window,1);
    } else if (op==NIM_ADD) SetTimer(window,1,3000,NULL);
}

static void layout(HWND w,BOOL show) {
    if (show && !font) {
        font=CreateFontW(-15,0,0,0,FW_NORMAL,0,0,0,DEFAULT_CHARSET,0,0,CLEARTYPE_QUALITY,0,L"Segoe UI");
        heading=CreateFontW(-17,0,0,0,FW_SEMIBOLD,0,0,0,DEFAULT_CHARSET,0,0,CLEARTYPE_QUALITY,0,L"Segoe UI");
    }
    RECT area;
    SystemParametersInfoW(SPI_GETWORKAREA,0,&area,0);
    EnterCriticalSection(&lock); int cores=live.sample.cores;
    int package_height=live.sample.package_c>0 ? 22 : 0;
    LeaveCriticalSection(&lock);
    int cols=cores>16 ? 3 : cores>10 ? 2 : 1;
    int rows=(cores+cols-1)/cols;
    int width=min(area.right-area.left-16,max(390,cols*285));
    int height=min(area.bottom-area.top-16,241+rows*23+package_height);
    RECT current;
    if (!show && GetWindowRect(w,&current) && current.right-current.left==width &&
        current.bottom-current.top==height) return;
    SetWindowPos(w,HWND_TOPMOST,area.right-width-8,area.top+8,width,height,SWP_NOACTIVATE|(show?SWP_SHOWWINDOW:0));
    if (show) SetForegroundWindow(w);
}

static void line(HDC dc,int x,int y,int right,int height,const wchar_t *text,COLORREF color,UINT format) {
    RECT r={x,y,right,y+height};
    SetTextColor(dc,color); DrawTextW(dc,text,-1,&r,format|DT_NOPREFIX);
}

static void paint(HWND w) {
    PAINTSTRUCT ps;
    HDC screen=BeginPaint(w,&ps);
    RECT r; GetClientRect(w,&r);
    HDC buffer=CreateCompatibleDC(screen);
    HBITMAP bitmap=buffer ? CreateCompatibleBitmap(screen,r.right,r.bottom) : NULL;
    HGDIOBJ old_bitmap=bitmap ? SelectObject(buffer,bitmap) : NULL;
    HDC dc=old_bitmap ? buffer : screen;
    FillRect(dc,&r,paper);
    EnterCriticalSection(&lock); View v=live; LeaveCriticalSection(&lock);
    SetBkMode(dc,TRANSPARENT);
    HGDIOBJ old=SelectObject(dc,heading);
    line(dc,12,7,r.right-10,22,L"ThermalCore  |  Background monitor",RGB(29,57,45),DT_SINGLELINE);
    SelectObject(dc,font);
    line(dc,12,34,r.right-10,40,v.status,RGB(50,65,58),DT_WORDBREAK);
    int cols=v.sample.cores>16 ? 3 : v.sample.cores>10 ? 2 : 1, rows=(v.sample.cores+cols-1)/cols;
    int package_height=v.sample.package_c>0 ? 22 : 0;
    if (package_height) {
        wchar_t reading[64];
        swprintf(reading,64,L"%ls %.1f °C",v.sample.amd_package ? L"CPU Tctl" : L"CPU package",v.sample.package_c);
        line(dc,12,76,r.right-12,18,reading,RGB(29,57,45),DT_SINGLELINE);
    }
    if (v.valid && v.sample.watts>0) {
        wchar_t power[40]; swprintf(power,40,L"%.1f W",v.sample.watts);
        line(dc,12,10,r.right-12,19,power,RGB(65,85,69),DT_RIGHT|DT_SINGLELINE);
    }
    int lowest=256, highest=-1;
    BOOL intermediate=FALSE;
    BYTE tier[LANES]={0},kind[LANES]={0};
    for (int i=0;i<LANES;i++) if (v.sample.lane[i].present) {
        Lane lane=v.sample.lane[i];
        lowest=min(lowest,lane.tier); highest=max(highest,lane.tier);
        tier[lane.core]=lane.tier;
        kind[lane.core]=lane.kind;
    }
    for (int i=0;i<v.sample.cores;i++) if (tier[i]>lowest && tier[i]<highest) intermediate=TRUE;
    for (int i=0;i<v.sample.cores;i++) {
        wchar_t value[64];
        const wchar_t *label=kind[i]==INTEL_P_CORE ? L"P-core" : kind[i]==INTEL_E_CORE ? L"E-core" :
            highest==lowest ? L"Uniform" : tier[i]==lowest ? L"Normal" :
            intermediate && tier[i]==highest ? L"Ultra" : L"Performance";
        wchar_t temp[16]=L"— °C", load[16]=L"— %", clock[20]=L"— GHz";
        if (v.sample.temp[i]>0) swprintf(temp,16,L"%.1f °C",v.sample.temp[i]);
        if (v.sample.load[i]<=100) swprintf(load,16,L"%lu%%",v.sample.load[i]);
        if (v.sample.mhz[i]>0) swprintf(clock,20,L"%.2f GHz",v.sample.mhz[i]/1000);
        if (v.sample.package_c>0 && v.sample.temp[i]<=0)
            swprintf(value,64,L"#%d  %ls  %ls  %ls",i,label,load,clock);
        else swprintf(value,64,L"#%d  %ls  %ls  %ls  %ls",i,label,temp,load,clock);
        COLORREF color=v.valid && i==v.destination ? RGB(0,108,91) :
            v.valid && (i==v.source || v.sample.temp[i]>HOT_C) ? RGB(165,65,13) : RGB(45,58,52);
        int x=12+(i%cols)*(r.right-20)/cols;
        line(dc,x,76+package_height+(i/cols)*23,r.right,23,value,color,DT_SINGLELINE);
    }
    line(dc,12,81+package_height+rows*23,r.right-10,42,v.last[0]?v.last:(worker ? L"Waiting for the first confirmed handoff." : L""),RGB(35,75,59),DT_WORDBREAK);
    const wchar_t *placement_status=L"Monitor only. Run Setup.cmd to enable automatic placement.";
    if (v.broker && v.valid && v.sample.package_c>0)
        placement_status=L"Package heat and same-cache load balancing enabled";
    else if (v.broker) placement_status=v.valid ? L"Automatic placement enabled" : L"Automatic placement paused while readings are unavailable.";
    line(dc,12,125+package_height+rows*23,r.right-10,34,worker ? placement_status : L"Monitoring is off.",RGB(65,85,69),DT_WORDBREAK);
    SelectObject(dc,old);
    if (old_bitmap) {
        BitBlt(screen,0,0,r.right,r.bottom,buffer,0,0,SRCCOPY);
        SelectObject(buffer,old_bitmap);
    }
    if (bitmap) DeleteObject(bitmap);
    if (buffer) DeleteDC(buffer);
    EndPaint(w,&ps);
}

static void toggle_monitor(HWND w) {
    if (prompting || stopping) return;
    if (worker) {
        stopping=TRUE;
        SetEvent(quit);
        SetWindowTextW(toggle_button,L"Stopping…");
        EnableWindow(toggle_button,FALSE);
        return;
    }
    prompting=TRUE;
    int answer=MessageBoxW(w,L"Allow ThermalCore to read CPU sensors and request temporary thread placement on eligible cores until you stop monitoring?",
                           L"Start ThermalCore monitoring?",MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2);
    prompting=FALSE;
    if (answer!=IDYES) return;
    ResetEvent(quit);
    EnterCriticalSection(&lock);
    wcscpy(live.status,L"Reading CPU sensors…");
    LeaveCriticalSection(&lock);
    worker=CreateThread(NULL,0,monitor,w,0,NULL);
    if (!worker) wcscpy(live.status,L"Could not start monitoring. Select Start monitoring to retry.");
    SetWindowTextW(toggle_button,worker ? L"Stop monitoring" : L"Start monitoring");
    InvalidateRect(w,NULL,TRUE);
}

static void open_panel(HWND w) {
    layout(w,TRUE);
    if (!worker) toggle_monitor(w);
}

static LRESULT CALLBACK dispatch(HWND w,UINT msg,WPARAM wp,LPARAM lp) {
    if (taskbar_created && msg==taskbar_created) { tray(w,NIM_ADD); return 0; }
    switch(msg) {
    case WM_SIZE: {
        int width=LOWORD(lp),height=HIWORD(lp);
        MoveWindow(toggle_button,12,height-34,138,26,TRUE);
        MoveWindow(update_button,width-174,height-34,162,26,TRUE);
        return 0;
    }
    case WM_COMMAND:
        if (LOWORD(wp)==TOGGLE) toggle_monitor(w);
        if (LOWORD(wp)==CHECK_UPDATE && !update_thread) {
            update_thread=CreateThread(NULL,0,check_update,NULL,0,NULL);
            SetWindowTextW(update_button,update_thread ? L"Checking…" : L"Check failed. Retry");
            if (update_thread) { EnableWindow(update_button,FALSE); SetTimer(w,3,150,NULL); }
        }
        return 0;
    case MONITOR_STOPPED:
        if (worker) { WaitForSingleObject(worker,INFINITE); CloseHandle(worker); worker=NULL; }
        stopping=FALSE;
        ZeroMemory(&live,sizeof(live));
        wcscpy(live.status,L"Select Start monitoring to read temperature, load and frequency.");
        SetWindowTextW(toggle_button,L"Start monitoring"); EnableWindow(toggle_button,TRUE);
        layout(w,FALSE); InvalidateRect(w,NULL,TRUE);
        return 0;
    case WM_TIMER:
        if (wp==3 && update_thread && WaitForSingleObject(update_thread,0)==WAIT_OBJECT_0) {
            DWORD result=0; GetExitCodeThread(update_thread,&result);
            CloseHandle(update_thread); update_thread=NULL; KillTimer(w,3);
            SetWindowTextW(update_button,result==2 ? L"New update available" : result==1 ? L"Up to date" : L"Check failed. Retry");
            EnableWindow(update_button,TRUE);
        }
        if (wp==1) tray(w,NIM_ADD);
        return 0;
    case SHOW_PANEL: open_panel(w); return 0;
    case REFRESH:
        if (IsWindowVisible(w)) { layout(w,FALSE); InvalidateRect(w,NULL,TRUE); }
        return 0;
    case WM_ERASEBKGND: return 1;
    case WM_PAINT: paint(w); return 0;
    case HEAT_ALERT: {
        NOTIFYICONDATAW alert=icon;
        alert.uFlags=NIF_INFO; alert.dwInfoFlags=NIIF_WARNING;
        wcscpy(alert.szInfoTitle,L"ThermalCore: sustained CPU heat");
        wcscpy(alert.szInfo,L"A busy core is staying hot. Open the monitor for placement status.");
        Shell_NotifyIconW(NIM_MODIFY,&alert);
        return 0;
    }
    case WM_CLOSE:
        ShowWindow(w,SW_HIDE);
        DeleteObject(font); DeleteObject(heading); font=heading=NULL;
        return 0;
    case TRAY_EVENT:
        if (LOWORD(lp)==NIN_SELECT || LOWORD(lp)==NIN_KEYSELECT) open_panel(w);
        if (LOWORD(lp)==WM_CONTEXTMENU) {
            POINT point; GetCursorPos(&point); SetForegroundWindow(w);
            HMENU menu=CreatePopupMenu();
            AppendMenuW(menu,MF_STRING,1,L"Open monitor"); AppendMenuW(menu,MF_STRING,2,L"Quit ThermalCore");
            UINT choice=TrackPopupMenu(menu,TPM_RETURNCMD|TPM_RIGHTBUTTON,point.x,point.y,0,w,NULL);
            DestroyMenu(menu); PostMessageW(w,WM_NULL,0,0);
            if (choice==1) open_panel(w);
            if (choice==2) DestroyWindow(w);
        }
        return 0;
    case WM_DESTROY: SetEvent(quit); tray(w,NIM_DELETE); PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(w,msg,wp,lp);
}

int WINAPI WinMain(HINSTANCE instance,HINSTANCE prev,LPSTR cmd,int display) {
    (void)prev; (void)cmd; (void)display;
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32);
    HANDLE mutex=CreateMutexW(NULL,FALSE,L"Local\\ThermalCore.Resident.2");
    if (!mutex) return 1;
    if (GetLastError()==ERROR_ALREADY_EXISTS) {
        HWND existing=FindWindowW(class_name,NULL);
        if (existing) PostMessageW(existing,SHOW_PANEL,0,0);
        CloseHandle(mutex); return 0;
    }
    InitializeCriticalSection(&lock);
    quit=CreateEventW(NULL,TRUE,FALSE,NULL);
    if (!quit) return 1;
    wcscpy(live.status,L"Starting background monitoring…");
    paper=CreateSolidBrush(RGB(246,248,243));
    WNDCLASSW wc={0}; wc.hInstance=instance; wc.lpszClassName=class_name; wc.lpfnWndProc=dispatch;
    wc.hbrBackground=paper; wc.hCursor=LoadCursor(NULL,IDC_ARROW); wc.hIcon=LoadIconW(instance,MAKEINTRESOURCEW(1));
    if (!RegisterClassW(&wc)) return 1;
    HWND w=CreateWindowExW(WS_EX_TOOLWINDOW,class_name,L"ThermalCore",WS_CAPTION|WS_SYSMENU|WS_POPUP|WS_CLIPCHILDREN,
                            0,0,390,250,NULL,NULL,instance,NULL);
    if (!w) return 1;
    taskbar_created=RegisterWindowMessageW(L"TaskbarCreated");
    icon.cbSize=sizeof(icon); icon.hWnd=w; icon.uID=1; icon.hIcon=wc.hIcon;
    icon.uFlags=NIF_ICON|NIF_MESSAGE|NIF_TIP|NIF_SHOWTIP; icon.uCallbackMessage=TRAY_EVENT;
    wcscpy(icon.szTip,L"ThermalCore | Background CPU monitor"); tray(w,NIM_ADD);
    KillTimer(w,2);
    toggle_button=CreateWindowW(L"BUTTON",L"Start monitoring",WS_CHILD|WS_VISIBLE|WS_TABSTOP,
        0,0,0,0,w,(HMENU)TOGGLE,instance,NULL);
    update_button=CreateWindowW(L"BUTTON",L"Check for updates",WS_CHILD|WS_VISIBLE|WS_TABSTOP,
        0,0,0,0,w,(HMENU)CHECK_UPDATE,instance,NULL);
    if (!toggle_button || !update_button) { DestroyWindow(w); return 1; }
    MSG msg;
    while (GetMessageW(&msg,NULL,0,0)>0) { TranslateMessage(&msg); DispatchMessageW(&msg); }
    SetEvent(quit);
    if (worker) { WaitForSingleObject(worker,INFINITE); CloseHandle(worker); }
    if (update_thread) CloseHandle(update_thread);
    CloseHandle(quit); CloseHandle(mutex); DeleteCriticalSection(&lock);
    DeleteObject(font); DeleteObject(heading); DeleteObject(paper);
    return 0;
}
