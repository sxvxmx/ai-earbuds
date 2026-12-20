/*
 * keypost -- post synthetic keyboard events (optionally with modifier chords).
 *
 * usage:
 *   keypost down|up|tap <keycode> [flags]
 *   keypost tap-combo <keycode> <flags>
 *
 *   flags is a hex CGEventFlags mask:
 *     0x20000    Shift
 *     0x100000   Command
 *     0x80000    Option (Alt)
 *     0x40000    Control
 *     0x800000   Fn
 *   e.g. Shift+Command = 0x120000
 *
 * If flags is omitted and <keycode> is itself a modifier key, the matching
 * modifier flag is applied automatically (so `keypost down 58` still means
 * "hold Left Option").
 *
 * A chord posts: modifier flagsChanged (down) -> key down -> key up ->
 * modifier flagsChanged (up), so the modifier state is left clean.
 *
 * Needs Accessibility ("Input Monitoring"/"Accessibility") permission for the
 * posting binary. Exit code 77 means the permission is missing.
 */
#include <ApplicationServices/ApplicationServices.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* macOS virtual keycodes for the left-hand modifiers */
#define KC_CMD   55
#define KC_SHIFT 56
#define KC_OPT   58
#define KC_CTRL  59
#define KC_FN    63

struct mod { CGEventFlags flag; CGKeyCode kc; };

/* canonical press order: ctrl, opt, shift, cmd, fn */
static const struct mod MODS[] = {
    { kCGEventFlagMaskControl,   KC_CTRL  },
    { kCGEventFlagMaskAlternate, KC_OPT   },
    { kCGEventFlagMaskShift,     KC_SHIFT },
    { kCGEventFlagMaskCommand,   KC_CMD   },
    { kCGEventFlagMaskSecondaryFn, KC_FN  },
};
#define NMODS (sizeof(MODS) / sizeof(MODS[0]))

static CGEventFlags flagForKeycode(CGKeyCode kc) {
    switch (kc) {
        case 54: case KC_CMD:   return kCGEventFlagMaskCommand;
        case 56: case 60:       return kCGEventFlagMaskShift;
        case 58: case 61:       return kCGEventFlagMaskAlternate;
        case 59: case 62:       return kCGEventFlagMaskControl;
        case KC_FN:             return kCGEventFlagMaskSecondaryFn;
        default:                return 0;
    }
}

static void postFlagsChanged(CGEventSourceRef src, CGKeyCode kc, CGEventFlags flags) {
    CGEventRef e = CGEventCreate(src);
    CGEventSetType(e, kCGEventFlagsChanged);
    CGEventSetIntegerValueField(e, kCGKeyboardEventKeycode, kc);
    CGEventSetFlags(e, flags);
    CGEventPost(kCGHIDEventTap, e);
    CFRelease(e);
}

static void postKey(CGEventSourceRef src, CGKeyCode kc, int down, CGEventFlags flags) {
    CGEventRef e = CGEventCreateKeyboardEvent(src, kc, down != 0);
    CGEventSetFlags(e, flags);
    CGEventPost(kCGHIDEventTap, e);
    CFRelease(e);
}

/* press every modifier in `flags`, accumulating state; returns final flags.
 * Modifiers whose own keycode is the event key (kc) are skipped: the key
 * event itself carries that modifier transition. */
static CGEventFlags modsDown(CGEventSourceRef src, CGKeyCode kc, CGEventFlags flags) {
    CGEventFlags cur = 0;
    for (size_t i = 0; i < NMODS; i++) {
        if ((flags & MODS[i].flag) && MODS[i].kc != kc) {
            cur |= MODS[i].flag;
            postFlagsChanged(src, MODS[i].kc, cur);
        }
    }
    return cur;
}

/* release every modifier in `flags`, in reverse order */
static void modsUp(CGEventSourceRef src, CGKeyCode kc, CGEventFlags flags) {
    CGEventFlags cur = flags;
    for (size_t i = NMODS; i-- > 0; ) {
        if ((flags & MODS[i].flag) && MODS[i].kc != kc) {
            cur &= ~MODS[i].flag;
            postFlagsChanged(src, MODS[i].kc, cur);
        }
    }
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: keypost down|up|tap <keycode> [flags]\n");
        return 64;
    }
    const char *verb = argv[1];
    CGKeyCode kc = (CGKeyCode)strtoul(argv[2], NULL, 10);

    CGEventFlags flags = 0;
    if (argc >= 4) flags = (CGEventFlags)strtoull(argv[3], NULL, 0);
    else flags = flagForKeycode(kc);

    int doDown = !strcmp(verb, "down") || !strcmp(verb, "tap");
    int doUp   = !strcmp(verb, "up")   || !strcmp(verb, "tap");
    if (!doDown && !doUp) {
        fprintf(stderr, "unknown verb: %s\n", verb);
        return 64;
    }

    if (!CGPreflightPostEventAccess()) {
        fprintf(stderr, "NO_POST_ACCESS kc=%d (grant Accessibility to this binary)\n", (int)kc);
        CGRequestPostEventAccess();
        return 77;
    }

    CGEventSourceRef src = CGEventSourceCreate(kCGEventSourceStateHIDSystemState);

    /* Releasing a modifier key must drop that modifier from the event flags,
     * otherwise listeners still see it as held. */
    CGEventFlags own = flagForKeycode(kc);
    CGEventFlags upFlags = flags;
    if (own && (flags & own)) upFlags &= ~own;

    if (doDown) {
        modsDown(src, kc, flags);
        postKey(src, kc, 1, flags);
    }
    if (doDown && doUp) usleep(120000);
    if (doUp) {
        postKey(src, kc, 0, upFlags);
        if (flags) modsUp(src, kc, flags);
    }

    /* Let the WindowServer drain the queue: events posted immediately before
     * exit can be dropped when the connection closes. */
    CGEventSourceSetLocalEventsSuppressionInterval(src, 0);
    usleep(40000);
    CFRelease(src);
    return 0;
}
