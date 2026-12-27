// The stopwatch of the screenshot rig: hands, an eye and an ear for the clipboard, all on CLOCK_MONOTONIC.
// It refuses unless the only monitors are called R<n>, so it can never touch a real desktop.
//
//   stopwatch hand W H               a virtual pointer and keyboard (de layout). W H: the whole desktop, logical.
//       stdin: m X Y | d | u | b (press, 20 ms, release) | k CODE 1|0 | t CODE (tap) | s MS | ! ANYTHING (only echoed)
//       stdout: <ms> <the command>, the time taken just before the event is sent
//   stopwatch eye OUTPUT SECONDS X Y W H [--bar ROW] [--dump FILE SHRINK] [PX PY]...
//       a region of one monitor (logical, local to it), a frame whenever something in it was drawn. stdout, per frame:
//       <ms of the frame> <ms it was here> <pixels changed since the last> <pixels unlike the first> <bar x or -1> [rrggbb]...
//   stopwatch clip                   stdout, per new picture in the clipboard: <ms it was offered> <ms all of it was read> <bytes> <w> <h> <whole 0|1>
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>
#include "data-client.h"
#include "keyboard-client.h"
#include "pointer-client.h"
#include "screencopy-client.h"

static struct wl_shm *shm;
static struct wl_seat *seat;
static struct zwlr_virtual_pointer_manager_v1 *pointers;
static struct zwp_virtual_keyboard_manager_v1 *keyboards;
static struct zwlr_screencopy_manager_v1 *copies;
static struct zwlr_data_control_manager_v1 *datas;
static struct wl_output *outputs[8];
static char output_names[8][32];
static int count, bad;

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }

static void o_geometry(void *d, struct wl_output *o, int32_t x, int32_t y, int32_t w, int32_t h, int32_t s, const char *a, const char *b, int32_t t) {
    (void)d; (void)o; (void)x; (void)y; (void)w; (void)h; (void)s; (void)a; (void)b; (void)t;
}
static void o_mode(void *d, struct wl_output *o, uint32_t f, int32_t w, int32_t h, int32_t r) { (void)d; (void)o; (void)f; (void)w; (void)h; (void)r; }
static void o_done(void *d, struct wl_output *o) { (void)d; (void)o; }
static void o_scale(void *d, struct wl_output *o, int32_t s) { (void)d; (void)o; (void)s; }
static void o_name(void *d, struct wl_output *o, const char *n) {
    (void)o;
    if (n[0] != 'R' || n[1] < '1' || n[1] > '9' || n[2]) bad = 1;
    snprintf(output_names[(intptr_t)d], 32, "%s", n);
}
static void o_text(void *d, struct wl_output *o, const char *n) { (void)d; (void)o; (void)n; }
static const struct wl_output_listener naming = {o_geometry, o_mode, o_done, o_scale, o_name, o_text};

static void global(void *d, struct wl_registry *r, uint32_t name, const char *i, uint32_t v) {
    (void)d; (void)v;
    if (!strcmp(i, "wl_shm")) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (!strcmp(i, "wl_seat")) seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
    else if (!strcmp(i, "zwlr_virtual_pointer_manager_v1")) pointers = wl_registry_bind(r, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
    else if (!strcmp(i, "zwp_virtual_keyboard_manager_v1")) keyboards = wl_registry_bind(r, name, &zwp_virtual_keyboard_manager_v1_interface, 1);
    else if (!strcmp(i, "zwlr_screencopy_manager_v1")) copies = wl_registry_bind(r, name, &zwlr_screencopy_manager_v1_interface, 3);
    else if (!strcmp(i, "zwlr_data_control_manager_v1")) datas = wl_registry_bind(r, name, &zwlr_data_control_manager_v1_interface, 1);
    else if (!strcmp(i, "wl_output") && count < 8) {
        outputs[count] = wl_registry_bind(r, name, &wl_output_interface, 4);
        wl_output_add_listener(outputs[count], &naming, (void *)(intptr_t)count);
        count++;
    }
}
static void gone(void *d, struct wl_registry *r, uint32_t n) { (void)d; (void)r; (void)n; }
static const struct wl_registry_listener registry = {global, gone};

static struct wl_display *open_display(void) {
    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy) exit(2);
    wl_registry_add_listener(wl_display_get_registry(dpy), &registry, NULL);
    wl_display_roundtrip(dpy);
    wl_display_roundtrip(dpy);
    if (bad || !count) { fprintf(stderr, "REFUSED: not the nested session\n"); exit(3); }
    return dpy;
}

// -- hands ------------------------------------------------------------------------------------------

static int hand(int width, int height) {
    struct wl_display *dpy = open_display();
    if (!pointers || !keyboards || !seat) return 3;
    struct zwlr_virtual_pointer_v1 *p = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(pointers, seat);
    struct zwp_virtual_keyboard_v1 *k = zwp_virtual_keyboard_manager_v1_create_virtual_keyboard(keyboards, seat);
    struct xkb_context *context = xkb_context_new(0);
    struct xkb_rule_names names = {.layout = "de"};
    struct xkb_keymap *map = xkb_keymap_new_from_names(context, &names, 0);
    struct xkb_state *state = xkb_state_new(map);
    char *text = xkb_keymap_get_as_string(map, XKB_KEYMAP_FORMAT_TEXT_V1);
    size_t size = strlen(text) + 1;
    int fd = memfd_create("keymap", 0);
    if (write(fd, text, size) != (ssize_t)size) return 2;
    zwp_virtual_keyboard_v1_keymap(k, WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1, fd, size);
    wl_display_roundtrip(dpy);
    setvbuf(stdout, NULL, _IOLBF, 0);
    printf("ready\n");
    char line[160];
    while (fgets(line, sizeof line, stdin)) {
        double x, y, pause; unsigned code, down;
        line[strcspn(line, "\n")] = 0;
        if (sscanf(line, "s %lf", &pause) == 1) { usleep((useconds_t)(pause * 1000)); printf("%.3f %s\n", now(), line); continue; }
        double at = now();
        uint32_t ms = (uint32_t)at;
        if (sscanf(line, "m %lf %lf", &x, &y) == 2) {
            zwlr_virtual_pointer_v1_motion_absolute(p, ms, (uint32_t)(x * 100 + .5), (uint32_t)(y * 100 + .5), width * 100, height * 100);
            zwlr_virtual_pointer_v1_frame(p);
        } else if (!strcmp(line, "d") || !strcmp(line, "u")) {
            zwlr_virtual_pointer_v1_button(p, ms, 0x110, line[0] == 'd');
            zwlr_virtual_pointer_v1_frame(p);
        } else if (!strcmp(line, "b")) {
            zwlr_virtual_pointer_v1_button(p, ms, 0x110, 1);
            zwlr_virtual_pointer_v1_frame(p);
            wl_display_flush(dpy);
            usleep(20000);
            zwlr_virtual_pointer_v1_button(p, ms + 20, 0x110, 0);
            zwlr_virtual_pointer_v1_frame(p);
        } else if (sscanf(line, "k %u %u", &code, &down) == 2 || (line[0] == 't' && sscanf(line, "t %u", &code) == 1)) {
            int tap = line[0] == 't';
            for (int n = 0; n <= tap; n++) {
                int press = tap ? !n : (int)down;
                if (n) { wl_display_flush(dpy); usleep(8000); }
                zwp_virtual_keyboard_v1_key(k, ms + n * 8, code, press);
                xkb_state_update_key(state, code + 8, press ? XKB_KEY_DOWN : XKB_KEY_UP);
                zwp_virtual_keyboard_v1_modifiers(k, xkb_state_serialize_mods(state, XKB_STATE_MODS_DEPRESSED), xkb_state_serialize_mods(state, XKB_STATE_MODS_LATCHED),
                                                  xkb_state_serialize_mods(state, XKB_STATE_MODS_LOCKED), xkb_state_serialize_layout(state, XKB_STATE_LAYOUT_EFFECTIVE));
            }
        }
        wl_display_flush(dpy);
        printf("%.3f %s\n", at, line);
        wl_display_roundtrip(dpy);
    }
    return 0;
}

// -- the eye ------------------------------------------------------------------------------------------

static uint32_t width, height, stride, format, frame_flags;
static int described, ready, failed;
static double at;
typedef struct zwlr_screencopy_frame_v1 Frame;
static void f_buffer(void *d, Frame *f, uint32_t fmt, uint32_t w, uint32_t h, uint32_t s) { (void)d; (void)f; format = fmt; width = w; height = h; stride = s; }
static void f_flags(void *d, Frame *f, uint32_t flags) { (void)d; (void)f; frame_flags = flags; }
static void f_ready(void *d, Frame *f, uint32_t hi, uint32_t lo, uint32_t ns) { (void)d; (void)f; at = (((uint64_t)hi << 32) | lo) * 1e3 + ns / 1e6; ready = 1; }
static void f_failed(void *d, Frame *f) { (void)d; (void)f; failed = 1; }
static void f_damage(void *d, Frame *f, uint32_t x, uint32_t y, uint32_t w, uint32_t h) { (void)d; (void)f; (void)x; (void)y; (void)w; (void)h; }
static void f_dmabuf(void *d, Frame *f, uint32_t a, uint32_t b, uint32_t c) { (void)d; (void)f; (void)a; (void)b; (void)c; }
static void f_done(void *d, Frame *f) { (void)d; (void)f; described = 1; }
static const struct zwlr_screencopy_frame_v1_listener frames = {f_buffer, f_flags, f_ready, f_failed, f_damage, f_dmabuf, f_done};

static int eye(int argc, char **argv) {
    if (argc < 8) return 2;
    struct wl_display *dpy = open_display();
    struct wl_output *output = NULL;
    for (int i = 0; i < count; i++)
        if (!strcmp(output_names[i], argv[2])) output = outputs[i];
    if (!output || !copies || !shm) return 3;
    double until = now() + atof(argv[3]) * 1e3;
    int X = atoi(argv[4]), Y = atoi(argv[5]), W = atoi(argv[6]), H = atoi(argv[7]);
    int bar = -1, shrink = 1, points[32][2], npoints = 0;
    FILE *dump = NULL;
    for (int i = 8; i < argc; ) {
        if (!strcmp(argv[i], "--bar") && i + 1 < argc) { bar = atoi(argv[i + 1]); i += 2; }
        else if (!strcmp(argv[i], "--dump") && i + 2 < argc) { dump = fopen(argv[i + 1], "wb"); shrink = atoi(argv[i + 2]); i += 3; }
        else if (i + 1 < argc && npoints < 32) { points[npoints][0] = atoi(argv[i]); points[npoints][1] = atoi(argv[i + 1]); npoints++; i += 2; }
        else return 2;
    }
    uint32_t *seen = NULL, *before = NULL, *first = NULL;
    struct wl_buffer *buffer = NULL;
    size_t size = 0;
    setvbuf(stdout, NULL, _IOLBF, 0);
    long n = 0;
    while (now() < until && !failed) {
        described = ready = 0;
        Frame *frame = zwlr_screencopy_manager_v1_capture_output_region(copies, dump != NULL, output, X, Y, W, H);   // a film shows the pointer
        zwlr_screencopy_frame_v1_add_listener(frame, &frames, NULL);
        while (!described && !failed) if (wl_display_dispatch(dpy) < 0) return 1;
        if (!buffer) {
            size = (size_t)stride * height;
            int fd = memfd_create("eye", 0);
            if (ftruncate(fd, size)) return 2;
            seen = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
            before = calloc(1, size);
            first = calloc(1, size);
            buffer = wl_shm_pool_create_buffer(wl_shm_create_pool(shm, fd, size), 0, width, height, stride, format);
        }
        // the first one at once (what is there already), then only when something was drawn
        if (n) zwlr_screencopy_frame_v1_copy_with_damage(frame, buffer);
        else zwlr_screencopy_frame_v1_copy(frame, buffer);
        while (!ready && !failed) if (wl_display_dispatch(dpy) < 0) return 1;
        double here = now();
        zwlr_screencopy_frame_v1_destroy(frame);
        if (failed) break;
        long changed = 0, unlike = 0;
        size_t words = stride / 4;
        int flip = frame_flags & 1;
        if (!n) { memcpy(first, seen, size); memcpy(before, seen, size); }
        for (size_t i = 0; !dump && i < words * height; i++) {            // a film wants frames, not counts
            changed += ((seen[i] ^ before[i]) & 0xffffff) != 0;
            unlike += ((seen[i] ^ first[i]) & 0xffffff) != 0;
        }
        if (!dump) memcpy(before, seen, size);
        double mid = -1;
        if (bar >= 0) {
            int row = (int)((double)bar * height / H);
            if (flip) row = height - 1 - row;
            long sum = 0, hits = 0;
            for (uint32_t x = 0; x < width; x++)
                if (((seen[row * words + x] >> 8) & 0xff) > 90) { sum += x; hits++; }
            if (hits && hits < width / 4) mid = (double)sum / hits;
        }
        printf("%.3f %.3f %ld %ld %.1f", at, here, changed, unlike, mid);
        for (int i = 0; i < npoints; i++) {
            int px = (int)((double)(points[i][0] - X) * width / W), py = (int)((double)(points[i][1] - Y) * height / H);
            if (flip) py = height - 1 - py;
            printf(" %06x", px >= 0 && py >= 0 && px < (int)width && py < (int)height ? seen[py * words + px] & 0xffffff : 0);
        }
        printf("\n");
        if (dump) {                                  // time, width, height, then the pixels as BGRX
            uint32_t w = width / shrink, h = height / shrink;
            static uint32_t *small;
            if (!small) small = malloc((size_t)w * h * 4);
            for (uint32_t y = 0; y < h; y++) {
                uint32_t sy = flip ? height - 1 - y * shrink : y * shrink;
                if (shrink == 1) { memcpy(small + (size_t)y * w, seen + sy * words, (size_t)w * 4); continue; }
                const uint32_t *one = seen + sy * words, *two = seen + (flip ? sy - 1 : sy + 1) * words;
#define HALF(a, b) (((a) & (b)) + ((((a) ^ (b)) >> 1) & 0x7f7f7f7f))        // the mean of two pixels, all channels at once
                for (uint32_t x = 0; x < w; x++) small[(size_t)y * w + x] = HALF(HALF(one[2 * x], two[2 * x]), HALF(one[2 * x + 1], two[2 * x + 1]));
            }
            fwrite(&at, sizeof at, 1, dump);
            fwrite(&w, 4, 1, dump);
            fwrite(&h, 4, 1, dump);
            fwrite(small, 4, (size_t)w * h, dump);
            fflush(dump);
        }
        if (!n++) printf("ready %ux%u\n", width, height);
    }
    return failed;
}

// -- the clipboard -------------------------------------------------------------------------------------

typedef struct zwlr_data_control_offer_v1 Offer;
static int has_png, armed;
static struct wl_display *clip_display;
static void of_offer(void *d, Offer *o, const char *type) { (void)d; (void)o; if (!strcmp(type, "image/png")) has_png = 1; }
static const struct zwlr_data_control_offer_v1_listener offers = {of_offer};
static void dv_data(void *d, struct zwlr_data_control_device_v1 *v, Offer *o) { (void)d; (void)v; has_png = 0; zwlr_data_control_offer_v1_add_listener(o, &offers, NULL); }
static void dv_selection(void *d, struct zwlr_data_control_device_v1 *v, Offer *o) {
    (void)d; (void)v;
    if (!o || !has_png || !armed) return;
    double offered = now();
    int fds[2];
    if (pipe(fds)) return;
    zwlr_data_control_offer_v1_receive(o, "image/png", fds[1]);
    close(fds[1]);
    wl_display_flush(clip_display);
    static unsigned char chunk[1 << 16], head[24], tail[8];
    size_t total = 0, have = 0;
    ssize_t got;
    while ((got = read(fds[0], chunk, sizeof chunk)) > 0) {
        for (ssize_t i = 0; i < got && have < sizeof head; i++) head[have++] = chunk[i];
        if (got >= 8) memcpy(tail, chunk + got - 8, 8);
        else { memmove(tail, tail + got, 8 - got); memcpy(tail + 8 - got, chunk, got); }
        total += got;
    }
    double read_at = now();
    close(fds[0]);
    unsigned w = head[16] << 24 | head[17] << 16 | head[18] << 8 | head[19], h = head[20] << 24 | head[21] << 16 | head[22] << 8 | head[23];
    printf("%.3f %.3f %zu %u %u %d\n", offered, read_at, total, w, h, total > 32 && !memcmp(tail, "IEND\xae\x42\x60\x82", 8));
}
static void dv_finished(void *d, struct zwlr_data_control_device_v1 *v) { (void)d; (void)v; }
static void dv_primary(void *d, struct zwlr_data_control_device_v1 *v, Offer *o) { (void)d; (void)v; (void)o; }
static const struct zwlr_data_control_device_v1_listener devices = {dv_data, dv_selection, dv_finished, dv_primary};

static int clip(void) {
    clip_display = open_display();
    if (!datas || !seat) return 3;
    struct zwlr_data_control_device_v1 *device = zwlr_data_control_manager_v1_get_data_device(datas, seat);
    zwlr_data_control_device_v1_add_listener(device, &devices, NULL);
    wl_display_roundtrip(clip_display);
    armed = 1;                                       // what was there before is not news
    setvbuf(stdout, NULL, _IOLBF, 0);
    printf("ready\n");
    while (wl_display_dispatch(clip_display) >= 0) {}
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 4 && !strcmp(argv[1], "hand")) return hand(atoi(argv[2]), atoi(argv[3]));
    if (argc > 1 && !strcmp(argv[1], "eye")) return eye(argc, argv);
    if (argc == 2 && !strcmp(argv[1], "clip")) return clip();
    fprintf(stderr, "usage: stopwatch hand W H | eye OUTPUT SECONDS X Y W H [...] | clip\n");
    return 2;
}
