// A pointer for the nested Hyprland, and for nothing else: it refuses unless the only monitors are called R<n>.
// usage: pointer    stdin, logical pixels of the desktop: "m X Y" move | "d" press | "u" release | "b" click | "w STEPS" wheel | "s MS" wait
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include "pointer-client.h"

static struct zwlr_virtual_pointer_manager_v1 *manager;
static struct wl_seat *seat;
static struct wl_output *outputs[8];
static int count, bad;
static uint32_t ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000 + t.tv_nsec / 1000000; }
static void o_geometry(void *d, struct wl_output *o, int32_t x, int32_t y, int32_t w, int32_t h, int32_t s, const char *a, const char *b, int32_t t) { (void)d;(void)o;(void)x;(void)y;(void)w;(void)h;(void)s;(void)a;(void)b;(void)t; }
static void o_mode(void *d, struct wl_output *o, uint32_t f, int32_t w, int32_t h, int32_t r) { (void)d;(void)o;(void)f;(void)w;(void)h;(void)r; }
static void o_done(void *d, struct wl_output *o) { (void)d;(void)o; }
static void o_scale(void *d, struct wl_output *o, int32_t s) { (void)d;(void)o;(void)s; }
static void o_name(void *d, struct wl_output *o, const char *n) { (void)d;(void)o; if (n[0] != 'R' || n[1] < '1' || n[1] > '9' || n[2]) bad = 1; }
static void o_text(void *d, struct wl_output *o, const char *n) { (void)d;(void)o;(void)n; }
static const struct wl_output_listener names = {o_geometry, o_mode, o_done, o_scale, o_name, o_text};
static void global(void *d, struct wl_registry *r, uint32_t name, const char *i, uint32_t v) {
    (void)d;(void)v;
    if (!strcmp(i, "zwlr_virtual_pointer_manager_v1")) manager = wl_registry_bind(r, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
    else if (!strcmp(i, "wl_seat")) seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
    else if (!strcmp(i, "wl_output") && count < 8) { outputs[count] = wl_registry_bind(r, name, &wl_output_interface, 4); wl_output_add_listener(outputs[count++], &names, NULL); }
}
static void gone(void *d, struct wl_registry *r, uint32_t n) { (void)d;(void)r;(void)n; }
static const struct wl_registry_listener registry = {global, gone};

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    int width = atoi(argv[1]), height = atoi(argv[2]);              // of the whole desktop, logical
    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy) return 2;
    wl_registry_add_listener(wl_display_get_registry(dpy), &registry, NULL);
    wl_display_roundtrip(dpy);
    wl_display_roundtrip(dpy);
    if (bad || !count || !manager) { fprintf(stderr, "REFUSED: not the nested session\n"); return 3; }
    struct zwlr_virtual_pointer_v1 *p = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(manager, seat);
    char line[128];
    while (fgets(line, sizeof line, stdin)) {
        double x, y; unsigned k;
        if (sscanf(line, "m %lf %lf", &x, &y) == 2) zwlr_virtual_pointer_v1_motion_absolute(p, ms(), x * 100, y * 100, width * 100, height * 100);
        else if (line[0] == 'd') zwlr_virtual_pointer_v1_button(p, ms(), 0x110, 1);
        else if (line[0] == 'u') zwlr_virtual_pointer_v1_button(p, ms(), 0x110, 0);
        else if (line[0] == 'b') { zwlr_virtual_pointer_v1_button(p, ms(), 0x110, 1); zwlr_virtual_pointer_v1_frame(p); wl_display_roundtrip(dpy); usleep(20000); zwlr_virtual_pointer_v1_button(p, ms(), 0x110, 0); }
        else if (sscanf(line, "w %lf", &y) == 1) { zwlr_virtual_pointer_v1_axis_source(p, 0); zwlr_virtual_pointer_v1_axis_discrete(p, ms(), 0, wl_fixed_from_double(y * 15), (int)y); }
        else if (sscanf(line, "s %u", &k) == 1) usleep(k * 1000);
        zwlr_virtual_pointer_v1_frame(p);
        wl_display_roundtrip(dpy);
        printf("ok\n"); fflush(stdout);
    }
    return 0;
}
