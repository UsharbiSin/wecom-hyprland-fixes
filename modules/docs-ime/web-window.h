/* SPDX-License-Identifier: LGPL-2.1-or-later */
#ifndef WECOM_DOCS_IME_WEB_WINDOW_H
#define WECOM_DOCS_IME_WEB_WINDOW_H

static inline DWORD ime_window_pid(HWND window)
{
    DWORD pid = 0;
    GetWindowThreadProcessId(window, &pid);
    return pid;
}

/* The workbench embeds its CEF browser directly in the WXWork process.
 * Match the immediate parents and their owners; other embedded pages can
 * also have a WXWorkWebViewHostWindow. The panel's class is localized.
 */
static inline BOOL ime_workbench_widget(HWND widget, HWND root, DWORD web_pid)
{
    HWND cef = GetParent(widget);
    HWND host = GetParent(cef);
    HWND panel = GetParent(host);
    DWORD app_pid = ime_window_pid(root);
    return web_pid != app_pid && app_pid && GetParent(panel) == root &&
        ime_window_pid(cef) == web_pid &&
        ime_is_class(cef, L"CefBrowserWindow") &&
        ime_window_pid(host) == app_pid &&
        ime_is_class(host, L"WXWorkWebViewHostWindow") &&
        ime_window_pid(panel) == app_pid &&
        ime_is_class(panel, L"WXworkWindow - 企业微信-工作台");
}

static inline BOOL ime_document_window(const struct bridge_config *cfg,
                                       HWND focus, HWND root)
{
    DWORD pid = ime_window_pid(focus);
    if (!ime_is_class(focus, L"Chrome_WidgetWin_0") ||
        !ime_expected_path(cfg, pid, L"compatible_web\\WXWorkWeb.exe", TRUE) ||
        GetAncestor(focus, GA_ROOT) != root || !ime_source_window(cfg, root))
        return FALSE;
    if (ime_workbench_widget(focus, root, pid)) return TRUE;

    /* Keep the established shared-document focus and WeMail ancestry. */
    BOOL cef = FALSE, mail = FALSE;
    HWND parent = GetParent(focus);
    for (unsigned depth = 0; parent && parent != root && depth < 64; ++depth) {
        DWORD owner = 0;
        GetWindowThreadProcessId(parent, &owner);
        if (owner == pid && ime_is_class(parent, L"CefBrowserWindow"))
            cef = TRUE;
        WCHAR name[128] = L"";
        GetClassNameW(parent, name, 128);
        if (cef && name[0] == L'Q' && name[1] == L't' &&
            ime_expected_path(cfg, owner, L"wemail\\WeMail.exe", TRUE))
            mail = TRUE;
        parent = GetParent(parent);
    }
    return parent == root && cef && mail;
}
#endif
