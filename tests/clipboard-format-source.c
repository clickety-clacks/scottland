// An independent Wayland clipboard owner for clipboard journeys.
// Usage: clipboard-format-source regular|primary READY_FILE MIME FILE [MIME FILE]...
// Offers every MIME type with the exact bytes of its file, writes READY_FILE once the
// compositor has the selection, and exits 0 when another client replaces it.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <wayland-client.h>
#include "wlr-data-control-unstable-v1-client-protocol.h"

struct format {
    const char *mime;
    char *data;
    size_t size;
};

static struct format formats[16];
static size_t format_count;
static struct wl_seat *seat;
static struct zwlr_data_control_manager_v1 *manager;
static int cancelled;

static void die(const char *message) {
    fprintf(stderr, "clipboard-format-source: %s\n", message);
    exit(2);
}

static void load(const char *mime, const char *path) {
    if (format_count == sizeof(formats) / sizeof(formats[0])) die("too many formats");
    struct format *format = &formats[format_count++];
    format->mime = mime;
    FILE *file = fopen(path, "rb");
    if (!file) die("cannot open a format file");
    if (fseek(file, 0, SEEK_END) != 0) die("cannot size a format file");
    long size = ftell(file);
    if (size < 0 || fseek(file, 0, SEEK_SET) != 0) die("cannot size a format file");
    format->size = (size_t)size;
    format->data = malloc(format->size ? format->size : 1);
    if (!format->data || fread(format->data, 1, format->size, file) != format->size) die("cannot read a format file");
    fclose(file);
}

static void send(void *data, struct zwlr_data_control_source_v1 *source, const char *mime, int32_t fd) {
    (void)data; (void)source;
    for (size_t i = 0; i < format_count; ++i) {
        if (strcmp(formats[i].mime, mime) != 0) continue;
        printf("send %s\n", mime);
        fflush(stdout);
        int flags = fcntl(fd, F_GETFL);
        if (flags >= 0) fcntl(fd, F_SETFL, flags & ~O_NONBLOCK);
        size_t written = 0;
        while (written < formats[i].size) {
            ssize_t count = write(fd, formats[i].data + written, formats[i].size - written);
            if (count < 0 && errno == EINTR) continue;
            if (count <= 0) break;
            written += (size_t)count;
        }
        break;
    }
    close(fd);
}

static void source_cancelled(void *data, struct zwlr_data_control_source_v1 *source) {
    (void)data; (void)source;
    cancelled = 1;
}

static const struct zwlr_data_control_source_v1_listener source_listener = {send, source_cancelled};

static void offer_mime(void *data, struct zwlr_data_control_offer_v1 *offer, const char *mime) {
    (void)data; (void)offer; (void)mime;
}
static const struct zwlr_data_control_offer_v1_listener offer_listener = {offer_mime};

static void device_offer(void *data, struct zwlr_data_control_device_v1 *device, struct zwlr_data_control_offer_v1 *offer) {
    (void)data; (void)device;
    zwlr_data_control_offer_v1_add_listener(offer, &offer_listener, NULL);
}
static void device_selection(void *data, struct zwlr_data_control_device_v1 *device, struct zwlr_data_control_offer_v1 *offer) {
    (void)data; (void)device;
    if (offer) zwlr_data_control_offer_v1_destroy(offer);
}
static void device_finished(void *data, struct zwlr_data_control_device_v1 *device) {
    (void)data; (void)device;
    die("the data control device finished");
}
static const struct zwlr_data_control_device_v1_listener device_listener = {
    device_offer, device_selection, device_finished, device_selection};

static void global(void *data, struct wl_registry *registry, uint32_t name, const char *interface, uint32_t version) {
    (void)data;
    if (!strcmp(interface, wl_seat_interface.name) && !seat) {
        seat = wl_registry_bind(registry, name, &wl_seat_interface, 1);
    } else if (!strcmp(interface, zwlr_data_control_manager_v1_interface.name)) {
        manager = wl_registry_bind(registry, name, &zwlr_data_control_manager_v1_interface, version < 2 ? version : 2);
    }
}
static void global_remove(void *data, struct wl_registry *registry, uint32_t name) {
    (void)data; (void)registry; (void)name;
}
static const struct wl_registry_listener registry_listener = {global, global_remove};

int main(int argc, char **argv) {
    if (argc < 5 || (argc - 3) % 2) die("usage: regular|primary READY_FILE MIME FILE [MIME FILE]...");
    const int primary = !strcmp(argv[1], "primary");
    if (!primary && strcmp(argv[1], "regular")) die("selection must be regular or primary");
    for (int i = 3; i + 1 < argc; i += 2) load(argv[i], argv[i + 1]);
    signal(SIGPIPE, SIG_IGN);

    struct wl_display *display = wl_display_connect(NULL);
    if (!display) die("cannot connect to the Wayland display");
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &registry_listener, NULL);
    wl_display_roundtrip(display);
    if (!seat || !manager) die("the compositor lacks a seat or wlr data control");
    if (primary && zwlr_data_control_manager_v1_get_version(manager) < 2) die("primary selection is unsupported");

    struct zwlr_data_control_device_v1 *device = zwlr_data_control_manager_v1_get_data_device(manager, seat);
    zwlr_data_control_device_v1_add_listener(device, &device_listener, NULL);
    struct zwlr_data_control_source_v1 *source = zwlr_data_control_manager_v1_create_data_source(manager);
    zwlr_data_control_source_v1_add_listener(source, &source_listener, NULL);
    for (size_t i = 0; i < format_count; ++i) zwlr_data_control_source_v1_offer(source, formats[i].mime);
    if (primary) zwlr_data_control_device_v1_set_primary_selection(device, source);
    else zwlr_data_control_device_v1_set_selection(device, source);
    if (wl_display_roundtrip(display) < 0) die("the compositor rejected the selection");

    int ready = open(argv[2], O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (ready < 0) die("cannot create the ready file");
    close(ready);
    while (!cancelled && wl_display_dispatch(display) >= 0) {}
    if (!cancelled) die("the Wayland connection ended before the selection was replaced");
    zwlr_data_control_source_v1_destroy(source);
    wl_display_roundtrip(display);
    return 0;
}
