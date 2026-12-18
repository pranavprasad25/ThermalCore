#include "thermal.h"
#include <winhttp.h>
#include "pack.h"

enum { CHECK_FAILED, UP_TO_DATE, UPDATE_AVAILABLE };
DWORD WINAPI check_update(void *unused) {
    (void)unused;
    DWORD result=CHECK_FAILED;
    HINTERNET session=WinHttpOpen(L"ThermalCore",WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY,NULL,NULL,0);
    if (!session) return result;
    WinHttpSetTimeouts(session,3000,3000,3000,3000);
    HINTERNET host=WinHttpConnect(session,L"pranavprasad25.github.io",INTERNET_DEFAULT_HTTPS_PORT,0);
    HINTERNET request=host ? WinHttpOpenRequest(host,L"GET",L"/ThermalCore/packs/latest.txt",NULL,NULL,NULL,
                                                WINHTTP_FLAG_SECURE|WINHTTP_FLAG_REFRESH) : NULL;
    DWORD code=0, size=sizeof(code),used=0;
    char body[32]={0};
    DWORD redirects=WINHTTP_OPTION_REDIRECT_POLICY_NEVER;
    DWORD disabled=WINHTTP_DISABLE_COOKIES|WINHTTP_DISABLE_AUTHENTICATION;
    if (request && WinHttpSetOption(request,WINHTTP_OPTION_REDIRECT_POLICY,&redirects,sizeof(redirects)) &&
        WinHttpSetOption(request,WINHTTP_OPTION_DISABLE_FEATURE,&disabled,sizeof(disabled)) &&
        WinHttpSendRequest(request,NULL,0,NULL,0,0,0) && WinHttpReceiveResponse(request,NULL) &&
        WinHttpQueryHeaders(request,WINHTTP_QUERY_STATUS_CODE|WINHTTP_QUERY_FLAG_NUMBER,NULL,&code,&size,NULL) && code==200) {
        while (used<sizeof(body)-1) {
            DWORD bytes=0;
            if (!WinHttpReadData(request,body+used,sizeof(body)-1-used,&bytes)) break;
            if (!bytes) {
                char *end=NULL;
                unsigned long pack=strtoul(body,&end,10);
                if (body[0]>='1' && body[0]<='9' && pack<=65535 && pack>0) {
                    if (*end=='\r' && end[1]=='\n') end++;
                    if (*end=='\n') end++;
                    if (end==body+used) result=pack>THERMALCORE_PACK ? UPDATE_AVAILABLE : UP_TO_DATE;
                }
                break;
            }
            used+=bytes;
        }
    }
    if (request) WinHttpCloseHandle(request);
    if (host) WinHttpCloseHandle(host);
    WinHttpCloseHandle(session);
    return result;
}
