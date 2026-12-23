// What the monitor of the nested session shows, frame by frame, seen from outside of the program under test.
// usage: watch SECONDS X Y W H [PX PY]...     device pixels; prints, per captured frame:
//   <time in ms, CLOCK_MONOTONIC> <pixels in X Y W H that changed since the last frame> [rrggbb of each point]...
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include "copy-client.h"
#include "source-client.h"

static struct wl_shm *shm;
static struct wl_output *output;
static struct ext_output_image_capture_source_manager_v1 *sources;
static struct ext_image_copy_capture_manager_v1 *copies;
static uint32_t width, height, format;
static int ready, failed, done;
static double at;

static double clock_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
static void global(void *d, struct wl_registry *r, uint32_t name, const char *i, uint32_t v) {
    (void)d; (void)v;
    if (!strcmp(i, "wl_shm")) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (!strcmp(i, "wl_output") && !output) output = wl_registry_bind(r, name, &wl_output_interface, 1);
    else if (!strcmp(i, "ext_output_image_capture_source_manager_v1")) sources = wl_registry_bind(r, name, &ext_output_image_capture_source_manager_v1_interface, 1);
    else if (!strcmp(i, "ext_image_copy_capture_manager_v1")) copies = wl_registry_bind(r, name, &ext_image_copy_capture_manager_v1_interface, 1);
}
static void gone(void *d, struct wl_registry *r, uint32_t n) { (void)d; (void)r; (void)n; }
static const struct wl_registry_listener registry = {global, gone};

typedef struct ext_image_copy_capture_session_v1 Session;
typedef struct ext_image_copy_capture_frame_v1 Frame;
static void s_size(void *d, Session *s, uint32_t w, uint32_t h) { (void)d; (void)s; width = w; height = h; }
static void s_shm(void *d, Session *s, uint32_t f) { (void)d; (void)s; if (f <= 1) format = f; }
static void s_dev(void *d, Session *s, struct wl_array *a) { (void)d; (void)s; (void)a; }
static void s_dma(void *d, Session *s, uint32_t f, struct wl_array *a) { (void)d; (void)s; (void)f; (void)a; }
static void s_done(void *d, Session *s) { (void)d; (void)s; done = 1; }
static void s_stop(void *d, Session *s) { (void)d; (void)s; failed = 1; }
static const struct ext_image_copy_capture_session_v1_listener session_events = {s_size, s_shm, s_dev, s_dma, s_done, s_stop};
static void f_transform(void *d, Frame *f, uint32_t t) { (void)d; (void)f; (void)t; }
static void f_damage(void *d, Frame *f, int32_t x, int32_t y, int32_t w, int32_t h) { (void)d; (void)f; (void)x; (void)y; (void)w; (void)h; }
static void f_time(void *d, Frame *f, uint32_t hi, uint32_t lo, uint32_t ns) { (void)d; (void)f; at = (((uint64_t)hi << 32) | lo) * 1e3 + ns / 1e6; }
static void f_ready(void *d, Frame *f) { (void)d; (void)f; ready = 1; }
static void f_failed(void *d, Frame *f, uint32_t why) { (void)d; (void)f; (void)why; failed = 1; }
static const struct ext_image_copy_capture_frame_v1_listener frame_events = {f_transform, f_damage, f_time, f_ready, f_failed};

int main(int argc, char **argv) {
    if (argc < 6) return 2;
    double until = clock_ms() + atof(argv[1]) * 1e3;
    int X = atoi(argv[2]), Y = atoi(argv[3]), W = atoi(argv[4]), H = atoi(argv[5]);
    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy) return 2;
    wl_registry_add_listener(wl_display_get_registry(dpy), &registry, NULL);
    wl_display_roundtrip(dpy);
    if (!shm || !output || !sources || !copies) { fprintf(stderr, "no screen capture here\n"); return 3; }
    Session *session = ext_image_copy_capture_manager_v1_create_session(copies, ext_output_image_capture_source_manager_v1_create_source(sources, output), 0);
    ext_image_copy_capture_session_v1_add_listener(session, &session_events, NULL);
    while (!done && !failed) wl_display_dispatch(dpy);
    size_t stride = width * 4, size = stride * height;
    int fd = memfd_create("watch", 0);
    if (ftruncate(fd, size)) return 2;
    uint32_t *now = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0), *before = calloc(1, size);
    struct wl_buffer *buffer = wl_shm_pool_create_buffer(wl_shm_create_pool(shm, fd, size), 0, width, height, stride, format);
    setvbuf(stdout, NULL, _IOLBF, 0);
    printf("ready %ux%u\n", width, height);
    if (X + W > (int)width) W = width - X;
    if (Y + H > (int)height) H = height - Y;
    while (clock_ms() < until && !failed) {
        ready = 0;
        Frame *frame = ext_image_copy_capture_session_v1_create_frame(session);
        ext_image_copy_capture_frame_v1_add_listener(frame, &frame_events, NULL);
        ext_image_copy_capture_frame_v1_attach_buffer(frame, buffer);
        ext_image_copy_capture_frame_v1_damage_buffer(frame, 0, 0, width, height);
        ext_image_copy_capture_frame_v1_capture(frame);
        while (!ready && !failed) if (wl_display_dispatch(dpy) < 0) return 1;
        ext_image_copy_capture_frame_v1_destroy(frame);
        long changed = 0;
        for (int y = Y; y < Y + H; y++) {
            uint32_t *a = now + (size_t)y * width + X, *b = before + (size_t)y * width + X;
            for (int x = 0; x < W; x++) changed += ((a[x] ^ b[x]) & 0xffffff) != 0;
            memcpy(b, a, (size_t)W * 4);
        }
        printf("%.2f %ld", at, changed);
        for (int i = 6; i + 1 < argc; i += 2) printf(" %06x", now[(size_t)atoi(argv[i + 1]) * width + atoi(argv[i])] & 0xffffff);
        printf("\n");
    }
    return failed;
}
