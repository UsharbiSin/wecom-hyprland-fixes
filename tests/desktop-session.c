#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

int main(void)
{
    DWORD pid = 0;
    DWORD len = 32768;
    WCHAR image[32768];
    HWND hwnd = CreateWindowW(L"STATIC", L"WeCom desktop test",
                              WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                              0, 0, 280, 120, NULL, NULL, NULL, NULL);
    if (!hwnd || !GetWindowThreadProcessId(GetDesktopWindow(), &pid))
        return 1;
    HANDLE shell = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (!shell || !QueryFullProcessImageNameW(shell, 0, image, &len))
        return 2;
    CloseHandle(shell);
    if (!wcsstr(image, L"\\wine-shell-"))
        return 3;
    if (!DestroyWindow(hwnd))
        return 4;
    puts("private desktop ready");
    return 0;
}
