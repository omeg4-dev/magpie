// Real pointer and key events for the virtual KWin of tests/nested/run.py, and for nothing else.
// usage: fakein <wayland-display>    stdin: "m X Y" move | "b" click | "p" press | "r" release | "d CODE" | "u CODE" | "s MS"
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>
#include <wayland-client.h>
#include "fake-input-client.h"

static struct org_kde_kwin_fake_input *in;
static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t v) {
    (void)d; (void)v;
    if (!strcmp(iface, "org_kde_kwin_fake_input")) in = wl_registry_bind(r, name, &org_kde_kwin_fake_input_interface, 4);
}
static void gone(void *d, struct wl_registry *r, uint32_t n) { (void)d; (void)r; (void)n; }
static const struct wl_registry_listener reg = {global, gone};

int main(int argc, char **argv) {
    struct wl_display *dpy = argc == 2 ? wl_display_connect(argv[1]) : NULL;
    if (!dpy) return 2;
    struct ucred c; socklen_t l = sizeof c; char p[64], cmd[1024] = {0};
    getsockopt(wl_display_get_fd(dpy), SOL_SOCKET, SO_PEERCRED, &c, &l);
    snprintf(p, sizeof p, "/proc/%d/cmdline", c.pid);
    int f = open(p, O_RDONLY); ssize_t n = f < 0 ? 0 : read(f, cmd, sizeof cmd - 1);
    for (ssize_t i = 0; i < n; i++) if (!cmd[i]) cmd[i] = ' ';
    if (!strstr(cmd, "kwin_wayland") || !strstr(cmd, "--virtual") || !strstr(cmd, "magpie-test")) { fprintf(stderr, "REFUSED: %s\n", cmd); return 3; }
    wl_registry_add_listener(wl_display_get_registry(dpy), &reg, NULL);
    wl_display_roundtrip(dpy);
    if (!in) { fprintf(stderr, "no fake input\n"); return 2; }
    org_kde_kwin_fake_input_authenticate(in, "magpie tests", "input for the test session");
    char line[128];
    while (fgets(line, sizeof line, stdin)) {
        double x, y; unsigned k;
        if (sscanf(line, "m %lf %lf", &x, &y) == 2) org_kde_kwin_fake_input_pointer_motion_absolute(in, wl_fixed_from_double(x), wl_fixed_from_double(y));
        else if (sscanf(line, "w %lf", &y) == 1) org_kde_kwin_fake_input_axis(in, 0, wl_fixed_from_double(y));
        else if (line[0] == 'b') { org_kde_kwin_fake_input_button(in, 0x110, 1); wl_display_roundtrip(dpy); usleep(20000); org_kde_kwin_fake_input_button(in, 0x110, 0); }
        else if (line[0] == 'p' || line[0] == 'r') org_kde_kwin_fake_input_button(in, 0x110, line[0] == 'p');
        else if (sscanf(line, "d %u", &k) == 1) org_kde_kwin_fake_input_keyboard_key(in, k, 1);
        else if (sscanf(line, "u %u", &k) == 1) org_kde_kwin_fake_input_keyboard_key(in, k, 0);
        else if (sscanf(line, "s %u", &k) == 1) usleep(k * 1000);
        wl_display_roundtrip(dpy);
    }
    return 0;
}
