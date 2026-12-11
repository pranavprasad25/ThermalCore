/* ThermalCore's resident Windows launcher. Only the visible monitor polls sensors. */
#define UNICODE
#define _UNICODE
#define _WIN32_IE 0x0600
#define _WIN32_WINNT 0x0601
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

/* Older MinGW SDK headers omit these Shell constants. */
#ifndef NIN_SELECT
#define NIN_SELECT WM_USER
#define NIN_KEYSELECT (WM_USER + 1)
#endif
#ifndef NIF_SHOWTIP
#define NIF_SHOWTIP 0x80
#endif
#ifndef LOAD_LIBRARY_SEARCH_SYSTEM32
#define LOAD_LIBRARY_SEARCH_SYSTEM32 0x00000800
#endif
#ifndef ARRAYSIZE
#define ARRAYSIZE(array) (sizeof(array) / sizeof((array)[0]))
#endif

#define TRAY_EVENT (WM_APP + 1)
#define SHOW_PANEL (WM_APP + 2)
static const wchar_t class_name[] = L"ThermalCore.Tray.1";
static NOTIFYICONDATAW icon;
static UINT taskbar_created;
static HANDLE panel_process;
static DWORD panel_pid;
static HWND panel_window;

/* The tray may now sleep for hours. Let Windows reclaim cold setup pages
   once on the transition to idle. Clicks can bring those pages back. */
static void release_idle_pages(void) {
    SetProcessWorkingSetSize(GetCurrentProcess(), (SIZE_T)-1, (SIZE_T)-1);
}

static BOOL CALLBACK find_panel(HWND window, LPARAM unused) {
    DWORD pid;
    (void)unused;
    GetWindowThreadProcessId(window, &pid);
    if (pid == panel_pid && IsWindowVisible(window)) {
        panel_window = window;
        return FALSE;
    }
    return TRUE;
}

static void open_panel(HWND owner) {
    wchar_t path[32768], *name;
    STARTUPINFOW start = {0};
    PROCESS_INFORMATION proc;
    DWORD length;
    if (panel_process && WaitForSingleObject(panel_process, 0) == WAIT_TIMEOUT) {
        panel_window = NULL;
        EnumWindows(find_panel, 0);
        if (panel_window) {
            if (IsIconic(panel_window)) ShowWindow(panel_window, SW_RESTORE);
            SetForegroundWindow(panel_window);
        }
        return;
    }
    if (panel_process) {
        CloseHandle(panel_process);
        panel_process = NULL;
    }
    length = GetModuleFileNameW(NULL, path, ARRAYSIZE(path));
    if (!length || length >= ARRAYSIZE(path)) return;
    name = wcsrchr(path, L'\\');
    if (!name || (size_t)(name - path) + 32 >= ARRAYSIZE(path)) return;
    wcscpy(name + 1, L"monitor\\ThermalCorePanel.exe");
    start.cb = sizeof(start);
    if (!CreateProcessW(path, NULL, NULL, NULL, FALSE, 0, NULL, NULL, &start, &proc)) {
        MessageBoxW(owner, L"Extract the whole ThermalCore folder and keep the monitor subfolder beside ThermalCore.exe.",
                    L"ThermalCore monitor", MB_ICONERROR);
        return;
    }
    CloseHandle(proc.hThread);
    panel_process = proc.hProcess;
    panel_pid = proc.dwProcessId;
}

/* Explorer owns the displayed icon. Release our shell library reference once
   registration finishes, even when Explorer is temporarily unavailable. */
static BOOL notify_shell(DWORD action) {
    HMODULE shell = LoadLibraryExW(L"shell32.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!shell) return FALSE;
    typedef BOOL (WINAPI *NotifyIcon)(DWORD, PNOTIFYICONDATAW);
    NotifyIcon notify = (NotifyIcon)(void *)GetProcAddress(shell, "Shell_NotifyIconW");
    BOOL success = notify && notify(action, &icon);
    if (success && action == NIM_ADD) {
        icon.uVersion = NOTIFYICON_VERSION_4;
        notify(NIM_SETVERSION, &icon);
    }
    FreeLibrary(shell);
    return success;
}

static void add_icon(HWND window) {
    if (notify_shell(NIM_ADD)) {
        KillTimer(window, 1);
        if (!panel_process) release_idle_pages();
    } else {
        SetTimer(window, 1, 2000, NULL);
    }
}

static LRESULT CALLBACK dispatch(HWND window, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == taskbar_created || msg == WM_TIMER) {
        add_icon(window);
        return 0;
    }
    if (msg == SHOW_PANEL) {
        open_panel(window);
        return 0;
    }
    if (msg == TRAY_EVENT) {
        UINT event = LOWORD(lp);
        if (event == NIN_SELECT || event == NIN_KEYSELECT) open_panel(window);
        if (event == WM_CONTEXTMENU) {
            POINT point;
            HMENU menu = CreatePopupMenu();
            AppendMenuW(menu, MF_STRING, 1, L"Open monitor");
            AppendMenuW(menu, MF_STRING, 2, L"Quit ThermalCore");
            GetCursorPos(&point);
            SetForegroundWindow(window);
            UINT selection = TrackPopupMenu(menu, TPM_RETURNCMD | TPM_RIGHTBUTTON,
                                             point.x, point.y, 0, window, NULL);
            DestroyMenu(menu);
            PostMessageW(window, WM_NULL, 0, 0);
            if (selection == 1) open_panel(window);
            if (selection == 2) DestroyWindow(window);
        }
        return 0;
    }
    if (msg == WM_DESTROY) {
        notify_shell(NIM_DELETE);
        if (panel_process && WaitForSingleObject(panel_process, 0) == WAIT_TIMEOUT) {
            /* The owned panel has no unsaved state, including during startup. */
            TerminateProcess(panel_process, 0);
        }
        if (panel_process) CloseHandle(panel_process);
        panel_process = NULL;
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(window, msg, wp, lp);
}

int WINAPI WinMain(HINSTANCE instance, HINSTANCE previous, LPSTR command, int display) {
    (void)previous; (void)command; (void)display;
    HANDLE mutex = CreateMutexW(NULL, TRUE, L"Local\\ThermalCore.Tray.1");
    if (!mutex) return 1;
    if (GetLastError() == ERROR_ALREADY_EXISTS) {
        HWND existing = NULL;
        for (int attempt = 0; !existing && attempt < 50; ++attempt) {
            existing = FindWindowW(class_name, NULL);
            if (!existing) Sleep(20);
        }
        if (existing) PostMessageW(existing, SHOW_PANEL, 0, 0);
        CloseHandle(mutex);
        return existing ? 0 : 1;
    }
    WNDCLASSW wc = {0};
    wc.hInstance = instance;
    wc.lpszClassName = class_name;
    wc.lpfnWndProc = dispatch;
    taskbar_created = RegisterWindowMessageW(L"TaskbarCreated");
    if (!RegisterClassW(&wc)) return 1;
    HWND window = CreateWindowExW(WS_EX_TOOLWINDOW, class_name, L"ThermalCore", WS_POPUP,
                                  0, 0, 0, 0, NULL, NULL, instance, NULL);
    if (!window) return 1;
    icon.cbSize = sizeof(icon);
    icon.hWnd = window;
    icon.uID = 1;
    icon.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP | NIF_SHOWTIP;
    icon.hIcon = (HICON)LoadImageW(instance, MAKEINTRESOURCEW(1), IMAGE_ICON,
                                  GetSystemMetrics(SM_CXSMICON), GetSystemMetrics(SM_CYSMICON), LR_SHARED);
    icon.uCallbackMessage = TRAY_EVENT;
    wcscpy(icon.szTip, L"ThermalCore | Open CPU monitor");
    add_icon(window);
    for (;;) {
        DWORD count = panel_process ? 1 : 0;
        DWORD result = MsgWaitForMultipleObjectsEx(count, count ? &panel_process : NULL,
                                                    INFINITE, QS_ALLINPUT, MWMO_INPUTAVAILABLE);
        if (result == WAIT_FAILED) return 1;
        if (count && result == WAIT_OBJECT_0) {
            CloseHandle(panel_process);
            panel_process = NULL;
            release_idle_pages();
        } else {
            MSG message;
            while (PeekMessageW(&message, NULL, 0, 0, PM_REMOVE)) {
                if (message.message == WM_QUIT) {
                    CloseHandle(mutex);
                    return 0;
                }
                TranslateMessage(&message);
                DispatchMessageW(&message);
            }
        }
    }
}
