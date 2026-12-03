#define _GNU_SOURCE
#define WLR_USE_UNSTABLE
#include <dlfcn.h>
#include <stdio.h>
#include <wlr/interfaces/wlr_keyboard.h>
#include <wlr/types/wlr_seat.h>

static struct wlr_seat *observed_seat;

static void describe(struct wlr_keyboard *keyboard, uint32_t code)
{
    if (!keyboard) {
        fprintf(stderr, "none");
        return;
    }
    char symbol[64] = "-";
    const xkb_keysym_t *syms;
    xkb_layout_index_t group = XKB_LAYOUT_INVALID;
    if (keyboard->keymap && keyboard->xkb_state) {
        group = xkb_state_key_get_layout(keyboard->xkb_state, code + 8);
        if (xkb_keymap_key_get_syms_by_level(keyboard->keymap, code + 8, group, 0, &syms) == 1)
            xkb_keysym_get_name(syms[0], symbol, sizeof(symbol));
    }
    fprintf(stderr, "%p/%s/group=%u/sym=%s", (void *)keyboard, keyboard->base.name, group, symbol);
}

void wlr_seat_set_keyboard(struct wlr_seat *seat, struct wlr_keyboard *keyboard)
{
    static void (*real_set)(struct wlr_seat *, struct wlr_keyboard *);
    if (!real_set)
        real_set = dlsym(RTLD_NEXT, "wlr_seat_set_keyboard");
    observed_seat = seat;
    flockfile(stderr);
    fprintf(stderr, "LAB SELECT previous=");
    describe(wlr_seat_get_keyboard(seat), 30);
    fprintf(stderr, " new=");
    describe(keyboard, 30);
    fputc('\n', stderr);
    funlockfile(stderr);
    real_set(seat, keyboard);
}

void wlr_keyboard_notify_key(struct wlr_keyboard *keyboard, struct wlr_keyboard_key_event *event)
{
    static void (*real_notify)(struct wlr_keyboard *, struct wlr_keyboard_key_event *);
    if (!real_notify)
        real_notify = dlsym(RTLD_NEXT, "wlr_keyboard_notify_key");
    flockfile(stderr);
    fprintf(stderr, "LAB KEY code=%u state=%u origin=", event->keycode, event->state);
    describe(keyboard, event->keycode);
    fprintf(stderr, " previous=");
    describe(observed_seat ? wlr_seat_get_keyboard(observed_seat) : NULL, event->keycode);
    fputc('\n', stderr);
    funlockfile(stderr);
    real_notify(keyboard, event);
}
