// Passive observer for the isolated paste journey. Inspect the map fd that
// actually crossed the socket, and the keyboard events sent to each client.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <wayland-server-core.h>
#include <xkbcommon/xkbcommon.h>

static xkb_keysym_t y_position(int fd, uint32_t size)
{
    if (size < 2) return XKB_KEY_NoSymbol;
    char *text = mmap(NULL, size, PROT_READ, MAP_PRIVATE, fd, 0);
    if (text == MAP_FAILED) return XKB_KEY_NoSymbol;
    struct xkb_context *ctx = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    struct xkb_keymap *map = ctx ? xkb_keymap_new_from_buffer(ctx, text, size - 1,
        XKB_KEYMAP_FORMAT_TEXT_V1, XKB_KEYMAP_COMPILE_NO_FLAGS) : NULL;
    xkb_keysym_t symbol = XKB_KEY_NoSymbol;
    if (map) {
        const xkb_keysym_t *syms;
        xkb_keycode_t code = xkb_keymap_key_by_name(map, "AD06");
        if (xkb_keymap_key_get_syms_by_level(map, code, 0, 0, &syms) == 1)
            symbol = syms[0];
        xkb_keymap_unref(map);
    }
    xkb_context_unref(ctx);
    munmap(text, size);
    return symbol;
}

static void record(void *unused, enum wl_protocol_logger_type direction,
                   const struct wl_protocol_logger_message *message)
{
    (void)unused;
    const char *interface = wl_resource_get_class(message->resource);
    const char *name = message->message->name;
    const union wl_argument *args = message->arguments;
    pid_t pid;
    wl_client_get_credentials(wl_resource_get_client(message->resource), &pid, NULL, NULL);
    if (direction == WL_PROTOCOL_LOGGER_REQUEST &&
        !strcmp(interface, "zwp_virtual_keyboard_v1")) {
        uint32_t id = wl_resource_get_id(message->resource);
        if (!strcmp(name, "keymap"))
            fprintf(stderr, "clipboard-test %d map %u %u\n", pid,
                    id, y_position(args[1].h, args[2].u));
        else if (!strcmp(name, "key"))
            fprintf(stderr, "clipboard-test %d vk-key %u %u %u\n", pid,
                    id, args[1].u, args[2].u);
        else if (!strcmp(name, "modifiers"))
            fprintf(stderr, "clipboard-test %d vk-mods %u %u %u %u %u\n", pid,
                    id, args[0].u, args[1].u, args[2].u, args[3].u);
    } else if (direction == WL_PROTOCOL_LOGGER_EVENT &&
               !strcmp(interface, "zwlr_data_control_source_v1") && !strcmp(name, "send")) {
        fprintf(stderr, "clipboard-test %d transfer\n", pid);
    } else if (direction == WL_PROTOCOL_LOGGER_REQUEST &&
               !strcmp(interface, "wl_display") && !strcmp(name, "sync")) {
        fprintf(stderr, "clipboard-test %d sync\n", pid);
    } else if (direction == WL_PROTOCOL_LOGGER_REQUEST &&
               !strcmp(interface, "zwp_virtual_keyboard_manager_v1") &&
               !strcmp(name, "create_virtual_keyboard")) {
        fprintf(stderr, "clipboard-test %d create\n", pid);
    } else if (direction == WL_PROTOCOL_LOGGER_EVENT && !strcmp(interface, "wl_keyboard")) {
        if (!strcmp(name, "key"))
            fprintf(stderr, "clipboard-test %d key %u %u\n", pid, args[2].u, args[3].u);
        else if (!strcmp(name, "modifiers"))
            fprintf(stderr, "clipboard-test %d mods %u %u %u %u\n", pid,
                    args[1].u, args[2].u, args[3].u, args[4].u);
    }
}

struct wl_display *wl_display_create(void)
{
    struct wl_display *(*create)(void) = dlsym(RTLD_NEXT, "wl_display_create");
    struct wl_display *display = create();
    if (display) wl_display_add_protocol_logger(display, record, NULL);
    return display;
}
