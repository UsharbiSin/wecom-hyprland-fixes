/* Opt-in local device test. Display camera samples directly on a small
 * window. Do not keep or transmit frames, enumerate audio or start a call. */
#define COBJMACROS
#define UNICODE
#include <windows.h>
#include <dshow.h>
#include <initguid.h>
#include <qedit.h>
#include <stdio.h>
#include <stdint.h>

static const GUID null_renderer = {
    0xc1f400a4,
    0x3f08,
    0x11d3,
    {0x9f, 0x0b, 0x00, 0x60, 0x08, 0x03, 0x9e, 0x37}};
static volatile LONG frames;
static HWND view;
static BITMAPINFO bmi;
static HRESULT WINAPI query(ISampleGrabberCB *cb, REFIID id, void **out) {
    if (!out)
        return E_POINTER;
    if (IsEqualIID(id, &IID_IUnknown) ||
        IsEqualIID(id, &IID_ISampleGrabberCB)) {
        *out = cb;
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}
static ULONG WINAPI retain(ISampleGrabberCB *cb) {
    (void)cb;
    return 2;
}
static ULONG WINAPI drop(ISampleGrabberCB *cb) {
    (void)cb;
    return 1;
}
static HRESULT WINAPI sample(ISampleGrabberCB *cb, double when,
                             IMediaSample *s) {
    (void)cb;
    (void)when;
    (void)s;
    return E_NOTIMPL;
}
static HRESULT WINAPI show(ISampleGrabberCB *cb, double when, BYTE *data,
                           LONG size) {
    (void)cb;
    (void)when;
    LONG w = bmi.bmiHeader.biWidth, h = abs(bmi.bmiHeader.biHeight);
    if (!data || w <= 0 || h <= 0 || size < 0 ||
        (((uint64_t)w * 3 + 3) & ~3ULL) * h > (uint64_t)size)
        return E_FAIL;
    HDC dc = GetDC(view);
    if (!dc)
        return E_FAIL;
    int n = StretchDIBits(dc, 0, 0, 400, 300, 0, 0, w, h, data, &bmi,
                          DIB_RGB_COLORS, SRCCOPY);
    ReleaseDC(view, dc);
    if (n > 0)
        InterlockedIncrement(&frames);
    return S_OK;
}
static ISampleGrabberCBVtbl vt = {query, retain, drop, sample, show};
static ISampleGrabberCB callback = {&vt};
#define OK(call)                                                             \
    do {                                                                     \
        hr = (call);                                                         \
        if (FAILED(hr)) {                                                    \
            fprintf(stderr, "failed line=%d hr=%08lx\n", __LINE__,           \
                    (unsigned long)hr);                                      \
            goto end;                                                        \
        }                                                                    \
    } while (0)
int main(int argc, char **argv) {
    if (argc != 2 || strcmp(argv[1], "--preview-only") ||
        !getenv("WECOM_TEST_CAMERA_PREVIEW") ||
        strcmp(getenv("WECOM_TEST_CAMERA_PREVIEW"), "1"))
        return 2;
    int rc = 1, count = 0, caps_size = 0;
    HWND hwnd = NULL;
    HRESULT hr = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    if (FAILED(hr))
        return 3;
    ICreateDevEnum *dev = NULL;
    IEnumMoniker *en = NULL;
    IMoniker *device = NULL;
    IGraphBuilder *graph = NULL;
    ICaptureGraphBuilder2 *builder = NULL;
    IBaseFilter *source = NULL, *filter = NULL, *sink = NULL;
    ISampleGrabber *grab = NULL;
    IMediaControl *control = NULL;
    IAMStreamConfig *config = NULL;
    AM_MEDIA_TYPE fmt = {0};
    VIDEO_STREAM_CONFIG_CAPS caps = {0};
    OK(CoCreateInstance(&CLSID_SystemDeviceEnum, NULL, CLSCTX_INPROC_SERVER,
                        &IID_ICreateDevEnum, (void **)&dev));
    OK(ICreateDevEnum_CreateClassEnumerator(
        dev, &CLSID_VideoInputDeviceCategory, &en, 0));
    if (!en || IEnumMoniker_Next(en, 1, &device, NULL) != S_OK) {
        fputs("no video source\n", stderr);
        goto end;
    }
    OK(IMoniker_BindToObject(device, NULL, NULL, &IID_IBaseFilter,
                             (void **)&source));
    OK(CoCreateInstance(&CLSID_FilterGraph, NULL, CLSCTX_INPROC_SERVER,
                        &IID_IGraphBuilder, (void **)&graph));
    OK(CoCreateInstance(&CLSID_CaptureGraphBuilder2, NULL,
                        CLSCTX_INPROC_SERVER, &IID_ICaptureGraphBuilder2,
                        (void **)&builder));
    OK(ICaptureGraphBuilder2_SetFiltergraph(builder, graph));
    OK(IGraphBuilder_AddFilter(graph, source, L"Local video"));
    OK(ICaptureGraphBuilder2_FindInterface(
        builder, &PIN_CATEGORY_CAPTURE, &MEDIATYPE_Video, source,
        &IID_IAMStreamConfig, (void **)&config));
    OK(IAMStreamConfig_GetNumberOfCapabilities(config, &count, &caps_size));
    if (count < 1 || count > 512 || caps_size != (int)sizeof(caps))
        goto end;
    for (int i = 0; i < count; i++) {
        AM_MEDIA_TYPE *t = NULL;
        OK(IAMStreamConfig_GetStreamCaps(config, i, &t, (BYTE *)&caps));
        if (!t || t->pUnk || !t->pbFormat ||
            t->cbFormat < sizeof(VIDEOINFOHEADER)) {
            fputs("invalid video media type\n", stderr);
            goto end;
        }
        CoTaskMemFree(t->pbFormat);
        CoTaskMemFree(t);
    }
    printf("enumerated formats=%d valid_null_pUnk=1\n", count);
    fflush(stdout);
    OK(CoCreateInstance(&CLSID_SampleGrabber, NULL, CLSCTX_INPROC_SERVER,
                        &IID_IBaseFilter, (void **)&filter));
    OK(IBaseFilter_QueryInterface(filter, &IID_ISampleGrabber,
                                  (void **)&grab));
    OK(CoCreateInstance(&null_renderer, NULL, CLSCTX_INPROC_SERVER,
                        &IID_IBaseFilter, (void **)&sink));
    OK(IGraphBuilder_AddFilter(graph, filter, L"Local preview"));
    OK(IGraphBuilder_AddFilter(graph, sink, L"End"));
    AM_MEDIA_TYPE want = {0};
    want.majortype = MEDIATYPE_Video;
    want.subtype = MEDIASUBTYPE_RGB24;
    want.formattype = FORMAT_VideoInfo;
    OK(ISampleGrabber_SetMediaType(grab, &want));
    OK(ICaptureGraphBuilder2_RenderStream(builder, &PIN_CATEGORY_CAPTURE,
                                          &MEDIATYPE_Video,
                                          (IUnknown *)source, filter, sink));
    OK(ISampleGrabber_GetConnectedMediaType(grab, &fmt));
    if (!fmt.pbFormat || fmt.cbFormat < sizeof(VIDEOINFOHEADER) ||
        !IsEqualGUID(&fmt.formattype, &FORMAT_VideoInfo) ||
        !IsEqualGUID(&fmt.subtype, &MEDIASUBTYPE_RGB24))
        goto end;
    bmi.bmiHeader = ((VIDEOINFOHEADER *)fmt.pbFormat)->bmiHeader;
    hwnd = CreateWindowW(L"STATIC", L"Local camera preview",
                         WS_OVERLAPPEDWINDOW | WS_VISIBLE, 80, 80, 420, 350,
                         NULL, NULL, GetModuleHandleW(NULL), NULL);
    if (!hwnd)
        goto end;
    view = hwnd;
    OK(ISampleGrabber_SetBufferSamples(grab, FALSE));
    OK(ISampleGrabber_SetCallback(grab, &callback, 1));
    OK(IGraphBuilder_QueryInterface(graph, &IID_IMediaControl,
                                    (void **)&control));
    OK(IMediaControl_Run(control));
    DWORD start = GetTickCount();
    while (GetTickCount() - start < 6000 && IsWindow(hwnd)) {
        MSG msg;
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        if (GetTickCount() - start > 1800 && frames >= 5)
            break;
        Sleep(10);
    }
    printf("local preview frames=%ld format=%ldx%ld\n", frames,
           bmi.bmiHeader.biWidth, bmi.bmiHeader.biHeight);
    rc = frames >= 5 ? 0 : 1;
end:
    if (control) {
        IMediaControl_Stop(control);
        IMediaControl_Release(control);
    }
    if (grab) {
        ISampleGrabber_SetCallback(grab, NULL, 1);
        ISampleGrabber_Release(grab);
    }
    if (hwnd && IsWindow(hwnd))
        DestroyWindow(hwnd);
    if (fmt.pbFormat)
        CoTaskMemFree(fmt.pbFormat);
    if (fmt.pUnk)
        IUnknown_Release(fmt.pUnk);
    if (config)
        IAMStreamConfig_Release(config);
    if (sink)
        IBaseFilter_Release(sink);
    if (filter)
        IBaseFilter_Release(filter);
    if (source)
        IBaseFilter_Release(source);
    if (builder)
        ICaptureGraphBuilder2_Release(builder);
    if (graph)
        IGraphBuilder_Release(graph);
    if (device)
        IMoniker_Release(device);
    if (en)
        IEnumMoniker_Release(en);
    if (dev)
        ICreateDevEnum_Release(dev);
    CoUninitialize();
    return rc;
}
