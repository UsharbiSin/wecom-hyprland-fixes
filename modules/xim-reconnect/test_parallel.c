/* Exercise the XIM/IC lifecycle on independent Wine-like UI connections.
 * No Wine, user data or keyboard input. Run only with run_tests.py. */
#define _POSIX_C_SOURCE 200809L
#include <X11/Xlib.h>
#include <assert.h>
#include <locale.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define THREADS 5
#define RESTARTS 30
extern char **environ;

struct client {
    Display *dpy;
    Window window;
    XIM im;
    XIC ic;
    atomic_int opened, lost, failed;
};
static struct client clients[THREADS];
static pthread_barrier_t gate;
static atomic_int done;
static int overlap;
static void ready(Display *, XPointer, XPointer);

static void pause_ms(int ms)
{
    struct timespec delay = {0, ms * 1000000};
    nanosleep(&delay, NULL);
}

static void meet(void)
{
    int status = pthread_barrier_wait(&gate);
    assert(status == 0 || status == PTHREAD_BARRIER_SERIAL_THREAD);
}

static void subscribe(struct client *c)
{
    if (!XRegisterIMInstantiateCallback(c->dpy, NULL, NULL, NULL,
                                        ready, (XPointer)c))
        ++c->failed;
}

static void lost(XIM im, XPointer user, XPointer unused)
{
    struct client *c = (void *)user;
    (void)unused;
    assert(im == c->im);
    c->im = NULL;
    c->ic = NULL;
    subscribe(c);
    ++c->lost;
}

static void ready(Display *display, XPointer user, XPointer unused)
{
    struct client *c = (void *)user;
    XIMCallback on_destroy = {user, lost};
    (void)unused;
    assert(display == c->dpy && !c->im);

    if (overlap && c == clients) {
        /* Force B's registration to happen inside A's dispatch interval. */
        meet();
        meet();
    }
    c->im = XOpenIM(display, NULL, NULL, NULL);
    if (!c->im || XSetIMValues(c->im, XNDestroyCallback, &on_destroy, NULL) ||
        !XUnregisterIMInstantiateCallback(display, NULL, NULL, NULL,
                                           ready, user)) {
        ++c->failed;
        return;
    }
    c->ic = XCreateIC(c->im, XNInputStyle, XIMPreeditNothing | XIMStatusNothing,
                      XNClientWindow, c->window, XNFocusWindow, c->window,
                      NULL);
    if (!c->ic) {
        ++c->failed;
        return;
    }
    XSetICFocus(c->ic);
    XSync(display, False);
    ++c->opened;
}

static void init(struct client *c)
{
    c->dpy = XOpenDisplay(NULL);
    assert(c->dpy);
    c->window = XCreateSimpleWindow(c->dpy, DefaultRootWindow(c->dpy),
                                     0, 0, 1, 1, 0, 0, 0);
}

static void close_client(struct client *c)
{
    if (c->ic) XDestroyIC(c->ic);
    if (c->im) XCloseIM(c->im);
    XDestroyWindow(c->dpy, c->window);
    XCloseDisplay(c->dpy);
}

static void pump(struct client *c)
{
    XEvent event;
    XNextEvent(c->dpy, &event);
    XFilterEvent(&event, None);
}

static void *worker(void *data)
{
    struct client *c = data;
    if (overlap) meet();
    subscribe(c);
    if (overlap) meet();
    while (!done) {
        while (XPending(c->dpy)) pump(c);
        pause_ms(1 + (int)(c - clients));
    }
    close_client(c);
    return NULL;
}

static pid_t start_server(char *path, Display *dpy, Atom selection)
{
    pid_t pid;
    char *args[] = {path, NULL};
    assert(!posix_spawn(&pid, path, NULL, NULL, args, environ));
    for (int n = 0; n < 1000; n++) {
        if (XGetSelectionOwner(dpy, selection) != None) return pid;
        pause_ms(2);
    }
    abort();
}

static void stop_server(pid_t pid)
{
    assert(!kill(pid, SIGTERM));
    assert(waitpid(pid, NULL, 0) == pid);
}

static int await_counts(int count, int opened, int lost_count)
{
    for (int n = 0; n < 1500; n++) {
        int ok = 1;
        for (int i = 0; i < count; i++) {
            if (clients[i].failed) return 0;
            if (clients[i].opened != opened || clients[i].lost != lost_count)
                ok = 0;
        }
        if (ok) return 1;
        pause_ms(2);
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 3 || !getenv("DISPLAY") || strcmp(getenv("DISPLAY"), ":177"))
        return 2;
    overlap = !strcmp(argv[1], "parallel-register");
    if (!overlap && strcmp(argv[1], "restart-cycles")) return 2;
    assert(XInitThreads() && setlocale(LC_ALL, "C.UTF-8"));
    assert(XSetLocaleModifiers("@im=wecom_reconnect_test"));
    Display *ctl = XOpenDisplay(NULL);
    assert(ctl);
    Atom sel = XInternAtom(ctl, "@server=wecom_reconnect_test", False);
    assert(XGetSelectionOwner(ctl, sel) == None);
    pthread_t threads[THREADS];
    int count = overlap ? 2 : THREADS;
    for (int i = 0; i < count; ++i) init(&clients[i]);
    if (overlap) {
        assert(!pthread_barrier_init(&gate, NULL, 2));
        subscribe(&clients[0]);
        /* Ensure XSelectInput reached the server before the announcement. */
        XSync(clients[0].dpy, False);
    }
    pid_t pid = start_server(argv[2], ctl, sel);
    for (int i = overlap; i < count; ++i)
        assert(!pthread_create(&threads[i], NULL, worker, &clients[i]));
    if (overlap) {
        while (!clients[0].opened && !clients[0].failed) pump(&clients[0]);
    }

    int ok = await_counts(count, 1, 0);
    for (int n = 1; !overlap && ok && n <= RESTARTS; n++) {
        stop_server(pid);
        pid = 0;
        /* Alternate fast restarts and a gap with no server. */
        if (n % 2 == 0 && !await_counts(count, n, n)) {
            ok = 0;
            break;
        }
        pid = start_server(argv[2], ctl, sel);
        ok = await_counts(count, n + 1, n);
    }
    done = 1;
    for (int i = overlap; i < count; ++i)
        assert(!pthread_join(threads[i], NULL));
    if (overlap) {
        assert(!pthread_barrier_destroy(&gate));
        close_client(&clients[0]);
    }
    for (int i = 0; i < count; ++i)
        printf("client=%d opened=%d lost=%d errors=%d\n", i,
               clients[i].opened, clients[i].lost, clients[i].failed);
    if (pid) stop_server(pid);
    XCloseDisplay(ctl);
    return ok ? 0 : 1;
}
