/* Exercise kill-on-close with two children of this test in a fresh prefix.
 * Only the waiter inherits the job. The requester belongs to the job and
 * terminates its sibling. The parent must still have a responsive server.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>
#include <stdint.h>

static WCHAR image[MAX_PATH];

static int launch(PROCESS_INFORMATION *pi, const WCHAR *mode, HANDLE sibling)
{
    STARTUPINFOW si = { .cb = sizeof(si) };
    WCHAR args[2 * MAX_PATH];
    if (swprintf(args, 2 * MAX_PATH, L"\"%ls\" %ls %Iu", image, mode,
                 (UINT_PTR)sibling) < 0)
        return 0;
    return CreateProcessW(image, args, NULL, NULL, TRUE, CREATE_SUSPENDED,
                          NULL, NULL, &si, pi);
}

static int completed(HANDLE process, DWORD expected)
{
    DWORD code;
    return WaitForSingleObject(process, 8000) == WAIT_OBJECT_0 &&
           GetExitCodeProcess(process, &code) && code == expected;
}

static void cleanup(PROCESS_INFORMATION *pi)
{
    if (!pi->hProcess)
        return;
    if (WaitForSingleObject(pi->hProcess, 0) == WAIT_TIMEOUT) {
        TerminateProcess(pi->hProcess, 101);
        WaitForSingleObject(pi->hProcess, 2000);
    }
    CloseHandle(pi->hThread);
    CloseHandle(pi->hProcess);
}

static int check(BOOL on_close)
{
    SECURITY_ATTRIBUTES sa = { sizeof(sa), NULL, TRUE };
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    PROCESS_INFORMATION waiter = {0}, requester = {0};
    HANDLE job = CreateJobObjectW(&sa, NULL);
    HANDLE probe = NULL;
    int ok = 0;
    if (on_close)
        limits.BasicLimitInformation.LimitFlags =
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!job || !SetInformationJobObject(job,
             JobObjectExtendedLimitInformation, &limits, sizeof(limits)) ||
        !launch(&waiter, L"wait", NULL) ||
        !SetHandleInformation(job, HANDLE_FLAG_INHERIT, 0) ||
        !SetHandleInformation(waiter.hProcess, HANDLE_FLAG_INHERIT,
                              HANDLE_FLAG_INHERIT) ||
        !launch(&requester, on_close ? L"close" : L"control", waiter.hProcess)
        || !AssignProcessToJobObject(job, requester.hProcess))
        goto done;
    if (!CloseHandle(job))
        goto done;
    job = NULL;
    if (ResumeThread(waiter.hThread) == (DWORD)-1 ||
        ResumeThread(requester.hThread) == (DWORD)-1 ||
        !completed(waiter.hProcess, 74) ||
        !completed(requester.hProcess, on_close ? 0 : 75))
        goto done;
    probe = CreateEventW(NULL, TRUE, FALSE, NULL);
    ok = probe && SetEvent(probe) &&
         WaitForSingleObject(probe, 0) == WAIT_OBJECT_0;
done:
    if (job)
        CloseHandle(job);
    if (probe)
        CloseHandle(probe);
    cleanup(&requester);
    cleanup(&waiter);
    return ok;
}

int wmain(int argc, WCHAR **argv)
{
    WCHAR flag[8] = {0};
    if (GetEnvironmentVariableW(L"WECOM_LAB_JOB", flag, 8) != 1 ||
        flag[0] != L'1')
        return 2;
    DWORD n = GetModuleFileNameW(NULL, image, MAX_PATH);
    if (!n || n >= MAX_PATH)
        return 3;
    if (argc == 3) {
        if (!wcscmp(argv[1], L"wait")) {
            Sleep(20000);
            return 100;
        }
        HANDLE target = (HANDLE)(uintptr_t)_wcstoui64(argv[2], NULL, 10);
        DWORD length = MAX_PATH;
        WCHAR path[MAX_PATH];
        if (!QueryFullProcessImageNameW(target, 0, path, &length) ||
            wcsicmp(path, image) || !TerminateProcess(target, 74))
            return 4;
        if (!wcscmp(argv[1], L"control"))
            return 75;
        Sleep(20000);
        return 100;
    }
    if (argc != 1 || !check(FALSE) || !check(TRUE))
        return 1;
    puts("server alive after job close");
    return 0;
}
