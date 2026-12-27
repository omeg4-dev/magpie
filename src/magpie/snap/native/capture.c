// Every monitor at once through ext-image-copy-capture into shared memory, for capture.py (ctypes).
// One Wayland connection and its buffers live as long as the process. No threads; every wait has a deadline.
// The pictures stay in memfds; the caller maps them itself (by `serial`), so nothing it holds can be unmapped under it.
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include "ext-image-capture-source-v1.h"
#include "ext-image-copy-capture-v1.h"

#define OUTPUTS 16

struct cap_out {                        // mirrored in capture.py
    char name[64];
    int32_t ok, width, height, stride;
    uint32_t format;
    int32_t fd;
    uint64_t size, serial;
};

struct buffer {
    struct wl_buffer *wl;
    void *map;
    size_t size;
    int fd;
    uint32_t width, height, format;
    uint64_t serial;
};

struct output {
    struct wl_output *wl;               // NULL: the place is free
    uint32_t global;
    char name[64];
    int transform, described;
    struct buffer buffers[2];
    // of the grab under way
    struct ext_image_capture_source_v1 *source;
    struct ext_image_copy_capture_session_v1 *session;
    struct ext_image_copy_capture_frame_v1 *frame;
    uint32_t width, height;
    int has_xrgb, has_argb, constrained, ready, failed, turned, finished;
};

struct cap {
    struct wl_display *display;
    struct wl_registry *registry;
    struct wl_shm *shm;
    struct ext_output_image_capture_source_manager_v1 *sources;
    struct ext_image_copy_capture_manager_v1 *copies;
    struct output outputs[OUTPUTS];
    int turn;                           // which of the two sets of buffers the next grab writes
};

static uint64_t serials;

static double clock_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}

// -- outputs ------------------------------------------------------------------------------------------------

static void drop_buffer(struct buffer *b) {
    if (b->wl) wl_buffer_destroy(b->wl);
    if (b->map) munmap(b->map, b->size);
    if (b->size) close(b->fd);
    memset(b, 0, sizeof *b);
}

static void end_capture(struct output *o) {
    if (o->frame) ext_image_copy_capture_frame_v1_destroy(o->frame);
    if (o->session) ext_image_copy_capture_session_v1_destroy(o->session);
    if (o->source) ext_image_capture_source_v1_destroy(o->source);
    o->frame = NULL; o->session = NULL; o->source = NULL;
}

static void drop_output(struct output *o) {
    end_capture(o);
    drop_buffer(&o->buffers[0]);
    drop_buffer(&o->buffers[1]);
    if (wl_output_get_version(o->wl) >= WL_OUTPUT_RELEASE_SINCE_VERSION) wl_output_release(o->wl);
    else wl_output_destroy(o->wl);
    memset(o, 0, sizeof *o);
}

static void o_geometry(void *d, struct wl_output *w, int32_t x, int32_t y, int32_t pw, int32_t ph, int32_t sub, const char *make, const char *model, int32_t transform) {
    (void)w; (void)x; (void)y; (void)pw; (void)ph; (void)sub; (void)make; (void)model;
    ((struct output *)d)->transform = transform;
}
static void o_mode(void *d, struct wl_output *w, uint32_t f, int32_t wi, int32_t he, int32_t r) { (void)d; (void)w; (void)f; (void)wi; (void)he; (void)r; }
static void o_done(void *d, struct wl_output *w) { (void)w; ((struct output *)d)->described = 1; }
static void o_scale(void *d, struct wl_output *w, int32_t s) { (void)d; (void)w; (void)s; }
static void o_name(void *d, struct wl_output *w, const char *name) { (void)w; snprintf(((struct output *)d)->name, 64, "%s", name); }
static void o_description(void *d, struct wl_output *w, const char *s) { (void)d; (void)w; (void)s; }
static const struct wl_output_listener output_events = {o_geometry, o_mode, o_done, o_scale, o_name, o_description};

static void r_global(void *d, struct wl_registry *r, uint32_t name, const char *i, uint32_t version) {
    struct cap *c = d;
    if (!strcmp(i, wl_shm_interface.name)) c->shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (!strcmp(i, ext_output_image_capture_source_manager_v1_interface.name)) c->sources = wl_registry_bind(r, name, &ext_output_image_capture_source_manager_v1_interface, 1);
    else if (!strcmp(i, ext_image_copy_capture_manager_v1_interface.name)) c->copies = wl_registry_bind(r, name, &ext_image_copy_capture_manager_v1_interface, 1);
    else if (!strcmp(i, wl_output_interface.name) && version >= 4) {
        for (int n = 0; n < OUTPUTS; n++) {
            struct output *o = &c->outputs[n];
            if (o->wl) continue;
            o->wl = wl_registry_bind(r, name, &wl_output_interface, 4);
            if (!o->wl) break;
            o->global = name;
            wl_output_add_listener(o->wl, &output_events, o);
            break;
        }
    }
}
static void r_gone(void *d, struct wl_registry *r, uint32_t name) {
    (void)r;
    struct cap *c = d;
    for (int n = 0; n < OUTPUTS; n++)
        if (c->outputs[n].wl && c->outputs[n].global == name) drop_output(&c->outputs[n]);
}
static const struct wl_registry_listener registry_events = {r_global, r_gone};

// -- the connection -----------------------------------------------------------------------------------------

static void disconnect(struct cap *c) {
    if (!c->display) return;
    for (int n = 0; n < OUTPUTS; n++)
        if (c->outputs[n].wl) drop_output(&c->outputs[n]);
    if (c->sources) ext_output_image_capture_source_manager_v1_destroy(c->sources);
    if (c->copies) ext_image_copy_capture_manager_v1_destroy(c->copies);
    if (c->shm) wl_shm_destroy(c->shm);
    if (c->registry) wl_registry_destroy(c->registry);
    wl_display_disconnect(c->display);
    c->display = NULL; c->registry = NULL; c->shm = NULL; c->sources = NULL; c->copies = NULL;
}

// Waits for the next events: 1 some were handled, 0 the deadline passed, -1 the connection is gone.
static int pump(struct cap *c, double until) {
    struct wl_display *d = c->display;
    if (wl_display_prepare_read(d) != 0) return wl_display_dispatch_pending(d) < 0 ? -1 : 1;
    struct pollfd p = {wl_display_get_fd(d), POLLIN, 0};
    if (wl_display_flush(d) < 0) {
        if (errno != EAGAIN) { wl_display_cancel_read(d); return -1; }
        p.events |= POLLOUT;
    }
    double left = until - clock_ms();
    int got = poll(&p, 1, left > 0 ? (int)left + 1 : 0);
    // A dead or closed socket reports at once for ever: give up now, not at the deadline.
    if (got > 0 && ((p.revents & POLLNVAL) || ((p.revents & (POLLERR | POLLHUP)) && !(p.revents & POLLIN)))) {
        wl_display_cancel_read(d);
        return -1;
    }
    if (got <= 0 || !(p.revents & POLLIN)) {
        wl_display_cancel_read(d);
        if (got < 0 && errno != EINTR) return -1;
        return clock_ms() < until ? 1 : 0;
    }
    if (wl_display_read_events(d) < 0) return -1;
    return wl_display_dispatch_pending(d) < 0 ? -1 : 1;
}

static void sync_done(void *d, struct wl_callback *cb, uint32_t t) { (void)cb; (void)t; *(int *)d = 1; }
static const struct wl_callback_listener sync_events = {sync_done};

static int roundtrip(struct cap *c, double until) {
    int done = 0, r = 1;
    struct wl_callback *cb = wl_display_sync(c->display);
    if (!cb) return -1;
    wl_callback_add_listener(cb, &sync_events, &done);
    while (!done && r > 0) r = pump(c, until);
    wl_callback_destroy(cb);
    return done ? 1 : r;
}

// Connected and told of every monitor there is now.
static int up_to_date(struct cap *c, double until) {
    if (!c->display) {
        if (!(c->display = wl_display_connect(NULL))) return -1;
        if (!(c->registry = wl_display_get_registry(c->display))) return -1;
        wl_registry_add_listener(c->registry, &registry_events, c);
    }
    for (int round = 0; round < 3; round++) {
        if (roundtrip(c, until) <= 0) return -1;
        int waiting = 0;
        for (int n = 0; n < OUTPUTS; n++) waiting |= c->outputs[n].wl && !c->outputs[n].described;
        if (!waiting) break;
    }
    return c->shm && c->sources && c->copies ? 0 : -2;
}

// -- one grab -----------------------------------------------------------------------------------------------

static void s_size(void *d, struct ext_image_copy_capture_session_v1 *s, uint32_t w, uint32_t h) { (void)s; struct output *o = d; o->width = w; o->height = h; }
static void s_shm(void *d, struct ext_image_copy_capture_session_v1 *s, uint32_t f) {
    (void)s;
    struct output *o = d;
    if (f == WL_SHM_FORMAT_XRGB8888) o->has_xrgb = 1;
    if (f == WL_SHM_FORMAT_ARGB8888) o->has_argb = 1;
}
static void s_device(void *d, struct ext_image_copy_capture_session_v1 *s, struct wl_array *a) { (void)d; (void)s; (void)a; }
static void s_dmabuf(void *d, struct ext_image_copy_capture_session_v1 *s, uint32_t f, struct wl_array *a) { (void)d; (void)s; (void)f; (void)a; }
static void s_done(void *d, struct ext_image_copy_capture_session_v1 *s) { (void)s; ((struct output *)d)->constrained = 1; }
static void s_stopped(void *d, struct ext_image_copy_capture_session_v1 *s) { (void)s; ((struct output *)d)->failed = 1; }
static const struct ext_image_copy_capture_session_v1_listener session_events = {s_size, s_shm, s_device, s_dmabuf, s_done, s_stopped};

static void f_transform(void *d, struct ext_image_copy_capture_frame_v1 *f, uint32_t t) { (void)f; if (t) ((struct output *)d)->turned = 1; }
static void f_damage(void *d, struct ext_image_copy_capture_frame_v1 *f, int32_t x, int32_t y, int32_t w, int32_t h) { (void)d; (void)f; (void)x; (void)y; (void)w; (void)h; }
static void f_time(void *d, struct ext_image_copy_capture_frame_v1 *f, uint32_t hi, uint32_t lo, uint32_t ns) { (void)d; (void)f; (void)hi; (void)lo; (void)ns; }
static void f_ready(void *d, struct ext_image_copy_capture_frame_v1 *f) { (void)f; ((struct output *)d)->ready = 1; }
static void f_failed(void *d, struct ext_image_copy_capture_frame_v1 *f, uint32_t why) { (void)f; (void)why; ((struct output *)d)->failed = 1; }
static const struct ext_image_copy_capture_frame_v1_listener frame_events = {f_transform, f_damage, f_time, f_ready, f_failed};

static int fit_buffer(struct cap *c, struct output *o, struct buffer *b) {
    uint32_t format = o->has_xrgb ? WL_SHM_FORMAT_XRGB8888 : WL_SHM_FORMAT_ARGB8888;
    if (b->wl && b->width == o->width && b->height == o->height && b->format == format) return 0;
    drop_buffer(b);
    if (!o->width || !o->height || o->width > 16384 || o->height > 16384) return -1;
    size_t stride = (size_t)o->width * 4, size = stride * o->height;
    int fd = memfd_create("magpie-shot", MFD_CLOEXEC);
    if (fd < 0) return -1;
    if (ftruncate(fd, size)) { close(fd); return -1; }
    void *map = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_POPULATE, fd, 0);
    if (map == MAP_FAILED) { close(fd); return -1; }
    struct wl_shm_pool *pool = wl_shm_create_pool(c->shm, fd, size);
    if (pool) {
        b->wl = wl_shm_pool_create_buffer(pool, 0, o->width, o->height, stride, format);
        wl_shm_pool_destroy(pool);
    }
    if (!b->wl) { munmap(map, size); close(fd); return -1; }
    b->map = map; b->size = size; b->fd = fd; b->width = o->width; b->height = o->height; b->format = format; b->serial = ++serials;
    return 0;
}

// The fourth byte means nothing in what is captured; whoever reads these pixels takes it for alpha.
#ifdef __x86_64__
__attribute__((target_clones("avx2", "default")))
#endif
static void opaque(uint32_t *px, size_t count) {
    for (size_t at = 0; at < count; at += 4096) {
        size_t end = at + 4096 < count ? at + 4096 : count;
        uint32_t all = 0xffffffffu;
        for (size_t i = at; i < end; i++) all &= px[i];
        if (all >> 24 != 0xff)
            for (size_t i = at; i < end; i++) px[i] |= 0xff000000u;
    }
}

static int settled(struct cap *c, int frames) {
    for (int n = 0; n < OUTPUTS; n++) {
        struct output *o = &c->outputs[n];
        if (o->wl && o->session && !o->failed && !(frames ? o->ready || !o->frame : o->constrained)) return 0;
    }
    return 1;
}

// Done while the other monitors are still on their way.
static void finish_ready(struct cap *c) {
    for (int n = 0; n < OUTPUTS; n++) {
        struct output *o = &c->outputs[n];
        if (!o->wl || !o->ready || o->failed || o->turned || o->finished) continue;
        struct buffer *b = &o->buffers[c->turn];
        opaque(b->map, (size_t)b->width * b->height);
        o->finished = 1;
    }
}

static int shoot(struct cap *c, double until) {
    for (int n = 0; n < OUTPUTS; n++) {
        struct output *o = &c->outputs[n];
        if (!o->wl) continue;
        end_capture(o);
        o->width = o->height = 0;
        o->has_xrgb = o->has_argb = o->constrained = o->ready = o->failed = o->turned = o->finished = 0;
        // A rotated monitor is left to the fallback.
        if (o->transform) continue;
        // A new session every time: a later frame of an old one may wait until something on the screen changes.
        o->source = ext_output_image_capture_source_manager_v1_create_source(c->sources, o->wl);
        if (!o->source) continue;
        o->session = ext_image_copy_capture_manager_v1_create_session(c->copies, o->source, 0);
        if (!o->session) continue;
        ext_image_copy_capture_session_v1_add_listener(o->session, &session_events, o);
    }
    int r = 1;
    while (!settled(c, 0) && r > 0) r = pump(c, until);
    if (r < 0) return -1;
    for (int n = 0; n < OUTPUTS; n++) {
        struct output *o = &c->outputs[n];
        if (!o->wl || !o->session || !o->constrained || o->failed || !(o->has_xrgb || o->has_argb)) continue;
        struct buffer *b = &o->buffers[c->turn];
        if (fit_buffer(c, o, b)) continue;
        o->frame = ext_image_copy_capture_session_v1_create_frame(o->session);
        if (!o->frame) continue;
        ext_image_copy_capture_frame_v1_add_listener(o->frame, &frame_events, o);
        ext_image_copy_capture_frame_v1_attach_buffer(o->frame, b->wl);
        ext_image_copy_capture_frame_v1_damage_buffer(o->frame, 0, 0, o->width, o->height);
        ext_image_copy_capture_frame_v1_capture(o->frame);
    }
    r = 1;
    while (!settled(c, 1) && r > 0) {
        r = pump(c, until);
        finish_ready(c);
    }
    finish_ready(c);
    return r < 0 ? -1 : 0;
}

// -- what Python calls --------------------------------------------------------------------------------------

struct cap *cap_open(void) { return calloc(1, sizeof(struct cap)); }

void cap_close(struct cap *c) {
    if (!c) return;
    disconnect(c);
    free(c);
}

int cap_fd(struct cap *c) { return c->display ? wl_display_get_fd(c->display) : -1; }

// Nothing is going on: the pages of the buffers leave this mapping. What is in them stays in the memfd.
void cap_rest(struct cap *c) {
    for (int n = 0; n < OUTPUTS; n++)
        for (int i = 0; i < 2; i++)
            if (c->outputs[n].buffers[i].map) madvise(c->outputs[n].buffers[i].map, c->outputs[n].buffers[i].size, MADV_DONTNEED);
}

// Fills one entry per monitor and returns how many, or: -1 no connection or no answer, -2 the compositor cannot capture.
int cap_grab(struct cap *c, struct cap_out *out, int max, int timeout_ms) {
    double until = clock_ms() + timeout_ms;
    int fresh = !c->display;
    int state = up_to_date(c, until);
    if (state == -1) {
        disconnect(c);
        // The connection of an earlier grab may be dead: once more with a new one.
        if (!fresh && clock_ms() < until) state = up_to_date(c, until);
    }
    if (state) { disconnect(c); return state; }
    if (shoot(c, until)) { disconnect(c); return -1; }
    int count = 0, good = 0;
    for (int n = 0; n < OUTPUTS && count < max; n++) {
        struct output *o = &c->outputs[n];
        if (!o->wl) continue;
        struct cap_out *p = &out[count++];
        memset(p, 0, sizeof *p);
        memcpy(p->name, o->name, sizeof p->name);
        if (o->finished && !o->failed) {
            struct buffer *b = &o->buffers[c->turn];
            p->ok = 1; p->width = b->width; p->height = b->height; p->stride = b->width * 4;
            p->format = b->format; p->fd = b->fd; p->size = b->size; p->serial = b->serial;
            good++;
        } else if (o->frame) {
            // It may still be written to later: not to be used again.
            drop_buffer(&o->buffers[c->turn]);
        }
        end_capture(o);
    }
    wl_display_flush(c->display);
    if (good) c->turn ^= 1;
    return count;
}
