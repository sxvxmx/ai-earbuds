#include <ApplicationServices/ApplicationServices.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* usage: keypost down|up|tap <keycode> */
int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: keypost down|up|tap <keycode>\n"); return 64; }
    CGKeyCode kc = (CGKeyCode)strtoul(argv[2], NULL, 10);
    int doDown = !strcmp(argv[1], "down") || !strcmp(argv[1], "tap");
    int doUp   = !strcmp(argv[1], "up")   || !strcmp(argv[1], "tap");
    if (!CGPreflightPostEventAccess()) {
        fprintf(stderr, "NO_POST_ACCESS kc=%d (grant Accessibility to this binary)\n", (int)kc);
        CGRequestPostEventAccess();
    }
    CGEventSourceRef src = CGEventSourceCreate(kCGEventSourceStateHIDSystemState);
    if (doDown) {
        CGEventRef e = CGEventCreateKeyboardEvent(src, kc, true);
        if (kc == 58 || kc == 61) CGEventSetFlags(e, kCGEventFlagMaskAlternate);
        if (kc == 56 || kc == 60) CGEventSetFlags(e, kCGEventFlagMaskCommand);
        if (kc == 59 || kc == 62) CGEventSetFlags(e, kCGEventFlagMaskControl);
        if (kc == 63) CGEventSetFlags(e, kCGEventFlagMaskSecondaryFn);
        CGEventPost(kCGHIDEventTap, e); CFRelease(e);
    }
    if (doDown && doUp) usleep(120000);
    if (doUp) {
        CGEventRef e = CGEventCreateKeyboardEvent(src, kc, false);
        CGEventSetFlags(e, 0);
        CGEventPost(kCGHIDEventTap, e); CFRelease(e);
    }
    CFRelease(src);
    return 0;
}
