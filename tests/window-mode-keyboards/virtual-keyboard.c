#define _GNU_SOURCE
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>
#include "virtual-keyboard-client.h"

static struct wl_seat *seat;
static struct zwp_virtual_keyboard_manager_v1 *manager;

static void global(void *data, struct wl_registry *registry, uint32_t name,
                   const char *interface, uint32_t version)
{
    if (!strcmp(interface, wl_seat_interface.name))
        seat = wl_registry_bind(registry, name, &wl_seat_interface, 1);
    if (!strcmp(interface, zwp_virtual_keyboard_manager_v1_interface.name))
        manager = wl_registry_bind(registry, name, &zwp_virtual_keyboard_manager_v1_interface, 1);
}

static void removed(void *data, struct wl_registry *registry, uint32_t name) {}

int main(int argc, char **argv)
{
    assert(argc == 2);
    struct wl_display *display = wl_display_connect(NULL);
    assert(display);
    struct wl_registry *registry = wl_display_get_registry(display);
    static const struct wl_registry_listener listener = {global, removed};
    wl_registry_add_listener(registry, &listener, NULL);
    assert(wl_display_roundtrip(display) >= 0 && manager && seat);
    struct zwp_virtual_keyboard_v1 *keyboard =
        zwp_virtual_keyboard_manager_v1_create_virtual_keyboard(manager, seat);

    struct xkb_context *context = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    struct xkb_rule_names names = {
        .layout = !strcmp(argv[1], "neo") ? "de" : "us",
        .variant = !strcmp(argv[1], "neo") ? "neo" : NULL,
        .options = "compose:caps",
    };
    struct xkb_keymap *map = xkb_keymap_new_from_names(context, &names, XKB_KEYMAP_COMPILE_NO_FLAGS);
    assert(map);
    char *text = xkb_keymap_get_as_string(map, XKB_KEYMAP_FORMAT_TEXT_V1);
    assert(text);
    FILE *file = tmpfile();
    assert(file && fwrite(text, 1, strlen(text) + 1, file) == strlen(text) + 1 && fflush(file) == 0);
    zwp_virtual_keyboard_v1_keymap(keyboard, WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1,
                                  fileno(file), strlen(text) + 1);
    assert(wl_display_roundtrip(display) >= 0);
    fclose(file);
    puts("ready");
    fflush(stdout);

    if (getchar() == 'm') {
        xkb_mod_index_t num = xkb_keymap_mod_get_index(map, XKB_MOD_NAME_NUM);
        assert(num < 32);
        zwp_virtual_keyboard_v1_modifiers(keyboard, 0, 0, (uint32_t)1 << num, 0);
        assert(wl_display_roundtrip(display) >= 0);
        puts("modifier delivered");
        fflush(stdout);
        while (getchar() != EOF) {}
    }
    zwp_virtual_keyboard_v1_destroy(keyboard);
    assert(wl_display_roundtrip(display) >= 0);
    wl_display_disconnect(display);
    free(text);
    xkb_keymap_unref(map);
    xkb_context_unref(context);
}
