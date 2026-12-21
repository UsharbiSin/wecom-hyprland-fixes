/* Synthetic Xvfb regression for #50. A hidden parent keeps its visible-style
 * descendants alive. A second process tries to paint over the exposed chat.
 * Use only the disposable display created by tools/wine_smoke.py.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

#define CHILD (WS_CHILD | WS_VISIBLE | WS_CLIPCHILDREN | WS_CLIPSIBLINGS)
#define DRAW (WM_APP + 1)
#define PAGE RGB(42, 125, 173)
#define CHAT RGB(218, 227, 196)
#define CYCLES 10

static const WCHAR name[] = L"WeComVisibilityProbe";
static const RECT area = {0, 0, 80, 80};

static void check(int ok, int line)
{
    if (!ok) {
        fprintf(stderr, "visibility probe line %d, error %lu\n",
                line, GetLastError());
        ExitProcess(2);
    }
}
#define REQUIRE(ok) check(!!(ok), __LINE__)

static void pump(DWORD ms)
{
    ULONGLONG end = GetTickCount64() + ms;
    do {
        MSG msg;
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        Sleep(1);
    } while (GetTickCount64() < end);
}

/* Check ordinary GetDC reuse and force a fresh region via DCX_INTERSECTRGN.
 * Still issue the draw for an empty clip: that's the behavior under test.
 */
static int inspect(HWND window, BOOL paint, BOOL fresh)
{
    RECT rect;
    HDC dc;
    if (fresh) {
        REQUIRE(GetWindowRect(window, &rect));
        HRGN rgn = CreateRectRgnIndirect(&rect);
        REQUIRE(rgn);
        dc = GetDCEx(window, rgn, DCX_CACHE | DCX_INTERSECTRGN |
                      DCX_CLIPSIBLINGS | DCX_CLIPCHILDREN);
    } else {
        dc = GetDC(window);
    }
    REQUIRE(dc);
    int clip = GetClipBox(dc, &rect);
    REQUIRE(clip != ERROR);
    if (paint) {
        BITMAPINFO info = {0};
        info.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        info.bmiHeader.biWidth = area.right;
        info.bmiHeader.biHeight = -area.bottom;
        info.bmiHeader.biPlanes = 1;
        info.bmiHeader.biBitCount = 32;
        DWORD bits[80 * 80];
        for (unsigned i = 0; i < ARRAYSIZE(bits); i++)
            bits[i] = 0xff2a7dad; /* PAGE in a 32-bit DIB */
        StretchDIBits(dc, 0, 0, 80, 80, 0, 0, 80, 80,
                      bits, &info, DIB_RGB_COLORS, SRCCOPY);
        GdiFlush();
        COLORREF pixel = GetPixel(dc, 20, 20);
        REQUIRE(clip == NULLREGION || pixel == PAGE);
    }
    REQUIRE(ReleaseDC(window, dc));
    return clip != NULLREGION;
}

static LRESULT CALLBACK proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    if (msg == DRAW)
        return 1 + inspect(hwnd, TRUE, wp != 0);
    if (msg == WM_DESTROY)
        PostQuitMessage(0);
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static int child(HWND host)
{
    WCHAR cls[64];
    REQUIRE(GetClassNameW(host, cls, ARRAYSIZE(cls)) && !wcscmp(name, cls));
    HWND panel = CreateWindowW(name, L"", CHILD, 0, 0, 220, 190,
                               host, NULL, NULL, NULL);
    REQUIRE(panel);
    HWND page = CreateWindowW(name, L"", CHILD, 10, 10, 180, 150,
                              panel, NULL, NULL, NULL);
    REQUIRE(page);
    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    return 0;
}

static HWND launch(HWND host, PROCESS_INFORMATION *pi)
{
    WCHAR exe[MAX_PATH], args[MAX_PATH + 80];
    DWORD len = GetModuleFileNameW(NULL, exe, ARRAYSIZE(exe));
    REQUIRE(len && len < ARRAYSIZE(exe));
    REQUIRE(swprintf(args, ARRAYSIZE(args), L"\"%ls\" --child %Ix",
                     exe, (UINT_PTR)host) > 0);
    STARTUPINFOW si = {.cb = sizeof(si)};
    REQUIRE(CreateProcessW(exe, args, NULL, NULL, FALSE, 0,
                           NULL, NULL, &si, pi));
    for (int i = 0; i < 500; ++i) {
        pump(10);
        HWND panel = FindWindowExW(host, NULL, name, NULL);
        if (!panel)
            continue;
        HWND page = GetWindow(panel, GW_CHILD);
        DWORD pid = 0;
        if (page && GetWindowThreadProcessId(page, &pid) &&
            pid == pi->dwProcessId)
            return page;
    }
    return NULL;
}

static int draw(HWND page, BOOL fresh)
{
    DWORD_PTR reply = 0;
    REQUIRE(SendMessageTimeoutW(page, DRAW, fresh, 0, SMTO_ABORTIFHUNG,
                                2500, &reply));
    REQUIRE(reply == 1 || reply == 2);
    return reply - 1;
}

/* Sample one point on the synthetic desktop, not the parent's backing DC. */
static int covered(HWND page)
{
    RECT r;
    REQUIRE(GetWindowRect(page, &r));
    pump(25);
    HDC screen = GetDC(NULL);
    REQUIRE(screen);
    COLORREF color = GetPixel(screen, r.left + 20, r.top + 20);
    REQUIRE(ReleaseDC(NULL, screen));
    REQUIRE(color == PAGE || color == CHAT);
    return color == PAGE;
}

static void background(HWND root, HWND page)
{
    RECT r;
    REQUIRE(GetClientRect(root, &r));
    HDC dc = GetDC(root);
    HBRUSH brush = CreateSolidBrush(CHAT);
    REQUIRE(dc && brush && FillRect(dc, &r, brush));
    DeleteObject(brush);
    GdiFlush();
    REQUIRE(ReleaseDC(root, dc));
    REQUIRE(!covered(page));
}

int wmain(int argc, WCHAR **argv)
{
    WCHAR display[16];
    DWORD n = GetEnvironmentVariableW(L"DISPLAY", display, ARRAYSIZE(display));
    if (!n || n >= ARRAYSIZE(display) || wcscmp(display, L":177"))
        return 2;
    WNDCLASSW wc = {.hInstance = GetModuleHandleW(NULL),
                    .lpszClassName = name, .lpfnWndProc = proc};
    REQUIRE(RegisterClassW(&wc));
    if (argc == 3 && !wcscmp(argv[1], L"--child"))
        return child((HWND)(UINT_PTR)wcstoull(argv[2], NULL, 16));
    if (argc != 2 || wcscmp(argv[1], L"--synthetic-xvfb"))
        return 2;

    HWND root = CreateWindowW(name, L"", WS_POPUP | WS_VISIBLE |
                              WS_CLIPCHILDREN, 50, 60, 420, 310,
                              NULL, NULL, NULL, NULL);
    REQUIRE(root);
    HWND tab = CreateWindowW(name, L"", CHILD, 50, 10, 320, 280,
                             root, NULL, NULL, NULL);
    REQUIRE(tab);
    HWND host = CreateWindowW(name, L"", CHILD, 0, 10, 300, 255,
                              tab, NULL, NULL, NULL);
    REQUIRE(host);
    HWND local = CreateWindowW(L"STATIC", L"", CHILD, 240, 0, 50, 90,
                               host, NULL, NULL, NULL);
    REQUIRE(local);
    PROCESS_INFORMATION pi = {0};
    HWND page = launch(host, &pi);
    REQUIRE(page);
    pump(100);
    REQUIRE(IsWindowVisible(page) && inspect(local, FALSE, FALSE));
    REQUIRE(inspect(page, FALSE, FALSE) && draw(page, FALSE) && covered(page));

    int clips = 0, overwrites = 0;
    for (int i = 0; i < CYCLES; ++i) {
        HWND ancestor = (i % 2) ? host : tab;
        ShowWindow(ancestor, SW_HIDE);
        pump(50);
        REQUIRE(!IsWindowVisible(page) && !IsWindowVisible(local));
        REQUIRE(GetWindowLongW(page, GWL_STYLE) & WS_VISIBLE);
        clips += inspect(local, FALSE, FALSE);
        clips += inspect(page, FALSE, FALSE);
        for (int fresh = 0; fresh <= 1; ++fresh) {
            background(root, page);
            clips += draw(page, fresh);
            overwrites += covered(page);
        }
        ShowWindow(ancestor, SW_SHOWNA);
        pump(50);
        REQUIRE(IsWindowVisible(page) && inspect(local, FALSE, FALSE));
        REQUIRE(inspect(page, FALSE, FALSE) && draw(page, TRUE));
        REQUIRE(covered(page));
    }

    ShowWindow(root, SW_MINIMIZE);
    pump(80);
    REQUIRE(IsIconic(root) && !inspect(page, FALSE, FALSE));
    REQUIRE(!draw(page, TRUE));
    ShowWindow(root, SW_RESTORE);
    pump(100);
    REQUIRE(inspect(page, FALSE, FALSE) && draw(page, TRUE) && covered(page));

    REQUIRE(PostMessageW(page, WM_CLOSE, 0, 0));
    for (int i = 0; i < 500 && WaitForSingleObject(pi.hProcess, 0) ==
         WAIT_TIMEOUT; ++i)
        pump(10);
    DWORD code;
    REQUIRE(GetExitCodeProcess(pi.hProcess, &code) && !code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    REQUIRE(DestroyWindow(root));
    printf("cycles=%d clips=%d overwrites=%d\n", CYCLES, clips, overwrites);
    return (clips || overwrites) ? 1 : 0;
}
