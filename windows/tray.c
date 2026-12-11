/* One native process owns both the scheduler and its optional floating window. */
#include "thermal.h"
#include <shellapi.h>
#include <windowsx.h>

#define TRAY_EVENT (WM_APP+1)
#define REFRESH (WM_APP+2)
#define SHOW_PANEL (WM_APP+3)
static const wchar_t class_name[]=L"ThermalCore.Resident.2";
static CRITICAL_SECTION lock;
static HANDLE quit, worker;
static NOTIFYICONDATAW icon;
static UINT taskbar_created;
static HFONT font, heading;
static HBRUSH paper;
typedef struct {
    Sample sample;
    BOOL valid;
    int source,destination;
    wchar_t status[180],last[180];
} View;
static View live;

static DWORD WINAPI monitor(void *arg) {
    HWND window=arg;
    View next={0};
    next.source=next.destination=-1;
    ULONGLONG retry=0;
    while (WaitForSingleObject(quit,0)==WAIT_TIMEOUT) {
        next.valid=read_sample(&next.sample,next.status,180);
        if (next.valid) {
            BOOL hot=FALSE;
            for (int i=0;i<LANES && !hot;i++) hot=cooler_lane(&next.sample,i)>=0;
            if (hot && GetTickCount64()>=retry) {
                int from=-1,to=-1;
                schedule_hotspot(&next.sample,quit,next.status,180,&from,&to);
                retry=GetTickCount64()+15000;
                if (from>=0) {
                    SYSTEMTIME t; GetLocalTime(&t);
                    next.source=from; next.destination=to;
                    swprintf(next.last,180,L"%02d:%02d:%02d  %ls",t.wHour,t.wMinute,t.wSecond,next.status);
                }
            } else if (!hot) wcscpy(next.status,L"Monitoring temperatures and available capacity.");
        }
        EnterCriticalSection(&lock); live=next; LeaveCriticalSection(&lock);
        PostMessageW(window,REFRESH,0,0);
        if (WaitForSingleObject(quit,2000)!=WAIT_TIMEOUT) break;
    }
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
    RECT area;
    SystemParametersInfoW(SPI_GETWORKAREA,0,&area,0);
    EnterCriticalSection(&lock); int cores=live.sample.cores; LeaveCriticalSection(&lock);
    int cols=cores>16 ? 3 : cores>10 ? 2 : 1;
    int rows=(cores+cols-1)/cols;
    int width=min(area.right-area.left-16,max(390,cols*225));
    int height=min(area.bottom-area.top-16,178+rows*23);
    SetWindowPos(w,HWND_TOPMOST,area.right-width-8,area.top+8,width,height,SWP_NOACTIVATE|(show?SWP_SHOWWINDOW:0));
    if (show) SetForegroundWindow(w);
}

static void line(HDC dc,int x,int y,int right,int height,const wchar_t *text,COLORREF color,UINT format) {
    RECT r={x,y,right,y+height};
    SetTextColor(dc,color); DrawTextW(dc,text,-1,&r,format|DT_NOPREFIX);
}

static void paint(HWND w) {
    PAINTSTRUCT ps;
    HDC dc=BeginPaint(w,&ps);
    RECT r; GetClientRect(w,&r);
    EnterCriticalSection(&lock); View v=live; LeaveCriticalSection(&lock);
    SetBkMode(dc,TRANSPARENT);
    HGDIOBJ old=SelectObject(dc,heading);
    line(dc,12,7,r.right-10,22,L"ThermalCore  |  Background monitor",RGB(29,57,45),DT_SINGLELINE);
    SelectObject(dc,font);
    line(dc,12,34,r.right-10,40,v.status,RGB(50,65,58),DT_WORDBREAK);
    int cols=v.sample.cores>16 ? 3 : v.sample.cores>10 ? 2 : 1, rows=(v.sample.cores+cols-1)/cols;
    if (v.valid && v.sample.watts>0) {
        wchar_t power[40]; swprintf(power,40,L"%.1f W",v.sample.watts);
        line(dc,12,10,r.right-12,19,power,RGB(65,85,69),DT_RIGHT|DT_SINGLELINE);
    }
    for (int i=0;i<v.sample.cores;i++) {
        wchar_t value[64];
        if (v.valid) {
            swprintf(value,64,L"#%d   %.1f °C   %lu%%",i,v.sample.temp[i],v.sample.load[i]);
            if (v.sample.mhz[i]>0) {
                size_t n=wcslen(value);
                swprintf(value+n,64-n,L"   %.2f GHz",v.sample.mhz[i]/1000);
            }
        }
        else swprintf(value,64,L"Core %d    —",i);
        COLORREF color=v.valid && i==v.destination ? RGB(0,108,91) :
            v.valid && (i==v.source || v.sample.temp[i]>=HOT_C) ? RGB(165,65,13) : RGB(45,58,52);
        int x=12+(i%cols)*(r.right-20)/cols;
        line(dc,x,76+(i/cols)*23,r.right,23,value,color,DT_SINGLELINE);
    }
    line(dc,12,81+rows*23,r.right-10,42,v.last[0]?v.last:L"Waiting for the first confirmed handoff.",RGB(35,75,59),DT_WORDBREAK);
    SelectObject(dc,old); EndPaint(w,&ps);
}

static LRESULT CALLBACK dispatch(HWND w,UINT msg,WPARAM wp,LPARAM lp) {
    if (taskbar_created && msg==taskbar_created) { tray(w,NIM_ADD); return 0; }
    switch(msg) {
    case WM_TIMER: tray(w,NIM_ADD); return 0;
    case SHOW_PANEL: layout(w,TRUE); return 0;
    case REFRESH:
        if (IsWindowVisible(w)) { layout(w,FALSE); InvalidateRect(w,NULL,TRUE); }
        return 0;
    case WM_PAINT: paint(w); return 0;
    case WM_CLOSE: ShowWindow(w,SW_HIDE); return 0;
    case TRAY_EVENT:
        if (LOWORD(lp)==NIN_SELECT || LOWORD(lp)==NIN_KEYSELECT) layout(w,TRUE);
        if (LOWORD(lp)==WM_CONTEXTMENU) {
            POINT point; GetCursorPos(&point); SetForegroundWindow(w);
            HMENU menu=CreatePopupMenu();
            AppendMenuW(menu,MF_STRING,1,L"Open monitor"); AppendMenuW(menu,MF_STRING,2,L"Quit ThermalCore");
            UINT choice=TrackPopupMenu(menu,TPM_RETURNCMD|TPM_RIGHTBUTTON,point.x,point.y,0,w,NULL);
            DestroyMenu(menu); PostMessageW(w,WM_NULL,0,0);
            if (choice==1) layout(w,TRUE);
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
    font=CreateFontW(-15,0,0,0,FW_NORMAL,0,0,0,DEFAULT_CHARSET,0,0,CLEARTYPE_QUALITY,0,L"Segoe UI");
    heading=CreateFontW(-17,0,0,0,FW_SEMIBOLD,0,0,0,DEFAULT_CHARSET,0,0,CLEARTYPE_QUALITY,0,L"Segoe UI");
    WNDCLASSW wc={0}; wc.hInstance=instance; wc.lpszClassName=class_name; wc.lpfnWndProc=dispatch;
    wc.hbrBackground=paper; wc.hCursor=LoadCursor(NULL,IDC_ARROW); wc.hIcon=LoadIconW(instance,MAKEINTRESOURCEW(1));
    if (!RegisterClassW(&wc)) return 1;
    HWND w=CreateWindowExW(WS_EX_TOOLWINDOW,class_name,L"ThermalCore",WS_CAPTION|WS_SYSMENU|WS_POPUP,
                            0,0,390,250,NULL,NULL,instance,NULL);
    if (!w) return 1;
    taskbar_created=RegisterWindowMessageW(L"TaskbarCreated");
    icon.cbSize=sizeof(icon); icon.hWnd=w; icon.uID=1; icon.hIcon=wc.hIcon;
    icon.uFlags=NIF_ICON|NIF_MESSAGE|NIF_TIP|NIF_SHOWTIP; icon.uCallbackMessage=TRAY_EVENT;
    wcscpy(icon.szTip,L"ThermalCore | Background CPU monitor"); tray(w,NIM_ADD);
    worker=CreateThread(NULL,0,monitor,w,0,NULL);
    if (!worker) { DestroyWindow(w); return 1; }
    MSG msg;
    while (GetMessageW(&msg,NULL,0,0)>0) { TranslateMessage(&msg); DispatchMessageW(&msg); }
    SetEvent(quit); WaitForSingleObject(worker,INFINITE);
    CloseHandle(worker); CloseHandle(quit); CloseHandle(mutex); DeleteCriticalSection(&lock);
    DeleteObject(font); DeleteObject(heading); DeleteObject(paper);
    return 0;
}
