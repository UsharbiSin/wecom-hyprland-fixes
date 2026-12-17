/* SPDX-License-Identifier: LGPL-2.1-or-later */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <wchar.h>

typedef unsigned DWORD;
typedef bool BOOL;
typedef wchar_t WCHAR;
#define TRUE true
#define FALSE false
#define GA_ROOT 2

typedef struct window {
    const WCHAR *name;
    DWORD pid;
    struct window *parent;
} *HWND;

struct bridge_config { DWORD source_pid; };

static DWORD GetWindowThreadProcessId(HWND w, DWORD *pid)
{
    *pid = w ? w->pid : 0;
    return *pid;
}

static HWND GetParent(HWND w) { return w ? w->parent : NULL; }

static HWND GetAncestor(HWND w, int kind)
{
    assert(kind == GA_ROOT);
    while (w && w->parent) w = w->parent;
    return w;
}

static int GetClassNameW(HWND w, WCHAR *out, int size)
{
    if (!w || (size_t)size <= wcslen(w->name)) return 0;
    wcscpy(out, w->name);
    return (int)wcslen(out);
}

static BOOL ime_is_class(HWND w, const WCHAR *name)
{
    return w && !wcscmp(w->name, name);
}

static BOOL ime_source_window(const struct bridge_config *cfg, HWND root)
{
    return ime_is_class(root, L"WeWorkWindow") && root->pid == cfg->source_pid;
}

static BOOL ime_expected_path(const struct bridge_config *cfg, DWORD pid,
                              const WCHAR *suffix, BOOL versioned)
{
    (void)cfg;
    return versioned &&
        ((pid == 2 && !wcscmp(suffix, L"compatible_web\\WXWorkWeb.exe")) ||
         (pid == 3 && !wcscmp(suffix, L"wemail\\WeMail.exe")));
}

#include "../modules/docs-ime/web-window.h"

int main(void)
{
    struct bridge_config cfg = {1};
    struct window root = {L"WeWorkWindow", 1, NULL};
    struct window panel = {L"WXworkWindow - 企业微信-工作台", 1, &root};
    struct window host = {L"WXWorkWebViewHostWindow", 1, &panel};
    struct window cef = {L"CefBrowserWindow", 2, &host};
    struct window widget = {L"Chrome_WidgetWin_0", 2, &cef};
    struct window render = {L"Chrome_RenderWidgetHostHWND", 2, &widget};

    assert(ime_document_window(&cfg, &widget, &root));
    assert(!ime_document_window(&cfg, &render, &root));
    struct window *chain[] = {&root, &panel, &host, &cef, &widget};
    for (size_t i = 0; i < sizeof(chain) / sizeof(chain[0]); ++i) {
        struct window *w = chain[i];
        const WCHAR *name = w->name;
        w->name = L"OtherWindow";
        assert(!ime_document_window(&cfg, &widget, &root));
        w->name = name;
        DWORD pid = w->pid;
        w->pid = 99;
        assert(!ime_document_window(&cfg, &widget, &root));
        w->pid = pid;
    }
    struct window other_root = root;
    assert(!ime_document_window(&cfg, &widget, &other_root));
    host.parent = &root;
    assert(!ime_document_window(&cfg, &widget, &root));
    host.parent = &panel;
    struct window extra = {L"UnrelatedWindow", 1, &panel};
    host.parent = &extra;
    assert(!ime_document_window(&cfg, &widget, &root));

    struct window mail = {L"QtDocWindow", 3, &root};
    cef.parent = &mail;
    assert(ime_document_window(&cfg, &widget, &root));
    assert(!ime_document_window(&cfg, &render, &root));
    mail.pid = 99;
    assert(!ime_document_window(&cfg, &widget, &root));
    return 0;
}
