/* Exercise the supported RichEdit clipboard API with a synthetic small DIB.
   Run only in our own Xvfb, never against any user's real clipboard. */
#define COBJMACROS
#define UNICODE
#include <windows.h>
#include <ole2.h>
#include <richedit.h>
#include <richole.h>
#include <initguid.h>
#include <stdio.h>
static int check_calls, paste_calls, dib_calls;
static HRESULT expected;
static ULONG WINAPI retain(IRichEditOleCallback *o) {
    (void)o;
    return 2;
}
static ULONG WINAPI drop(IRichEditOleCallback *o) {
    (void)o;
    return 1;
}
static HRESULT WINAPI query(IRichEditOleCallback *o, REFIID iid, void **r) {
    if (IsEqualIID(iid, &IID_IUnknown) ||
        IsEqualIID(iid, &IID_IRichEditOleCallback)) {
        *r = o;
        return S_OK;
    }
    *r = 0;
    return E_NOINTERFACE;
}
static HRESULT WINAPI accept_paste(IRichEditOleCallback *o, IDataObject *d,
                                   CLIPFORMAT *fmt, DWORD how, BOOL really,
                                   HGLOBAL h) {
    (void)o;
    (void)h;
    FORMATETC format = {CF_DIB, NULL, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
    if (!d || !fmt || how != RECO_PASTE)
        return E_FAIL;
    if (IDataObject_QueryGetData(d, &format) == S_OK)
        dib_calls++;
    if (really)
        paste_calls++;
    else
        check_calls++;
    return expected;
}
static HRESULT WINAPI insert(IRichEditOleCallback *o, CLSID *c, IStorage *s,
                             LONG l) {
    (void)o;
    (void)c;
    (void)s;
    (void)l;
    return E_FAIL;
}
static IRichEditOleCallbackVtbl vtable = {.QueryInterface = query,
                                          .AddRef = retain,
                                          .Release = drop,
                                          .QueryAcceptData = accept_paste,
                                          .QueryInsertObject = insert};
static IRichEditOleCallback cb = {&vtable};
int main(int argc, char **argv) {
    char display[32] = {0};
    if (!GetEnvironmentVariableA("DISPLAY", display, sizeof(display)) ||
        strcmp(display, ":177") || argc != 2 ||
        strcmp(argv[1], "--synthetic-xvfb"))
        return 8;
    if (FAILED(OleInitialize(NULL)))
        return 6;
    if (!LoadLibraryW(L"riched20.dll"))
        return 5;
    HWND w =
        CreateWindowW(L"RichEdit20W", L"", WS_POPUP | ES_MULTILINE, 0, 0, 300,
                      120, NULL, NULL, GetModuleHandleW(NULL), NULL);
    if (!w || !SendMessageW(w, EM_SETOLECALLBACK, 0, (LPARAM)&cb))
        return 2;
    HGLOBAL data = GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT,
                               sizeof(BITMAPINFOHEADER) + 16);
    BITMAPINFOHEADER *b = GlobalLock(data);
    if (!b)
        return 9;
    b->biSize = sizeof(*b);
    b->biWidth = 2;
    b->biHeight = 2;
    b->biPlanes = 1;
    b->biBitCount = 24;
    b->biSizeImage = 16;
    GlobalUnlock(data);
    if (!OpenClipboard(w))
        return 3;
    EmptyClipboard();
    if (!SetClipboardData(CF_DIB, data))
        return 4;
    CloseClipboard();
    expected = S_FALSE;
    int allow = !!SendMessageW(w, EM_CANPASTE, 0, 0);
    SendMessageW(w, WM_PASTE, 0, 0);
    expected = E_FAIL;
    int deny = !!SendMessageW(w, EM_CANPASTE, 0, 0);
    SendMessageW(w, WM_PASTE, 0, 0);
    printf("check=%d paste=%d data_dib=%d allow=%d deny=%d\n", check_calls,
           paste_calls, dib_calls, allow, deny);
    fflush(stdout);
    SendMessageW(w, EM_SETOLECALLBACK, 0, 0);
    DestroyWindow(w);
    OleUninitialize();
    return (allow && !deny && check_calls >= 2 && paste_calls >= 2 &&
            dib_calls >= 4)
               ? 0
               : 1;
}
