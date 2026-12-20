#!/usr/bin/env python3
"""Detect a Bluetooth earbud gesture via bluetoothd's unified log.

On macOS, a headset button assigned to "voice assistant" (e.g. REDMI Buds 8
Lite, left long-press -> Voice assistant in the Xiaomi Earbuds app) arrives as
an HFP voice-recognition event. It never appears as a keyboard/HID/media-key
event, so Karabiner-style remapping cannot see it. bluetoothd does, however,
log it:

    Received voice recognition event from device <addr>
    Received 'start voice command' event for device <addr>
    Received Start Voice Command - Activating Siri for <private>

This daemon tails that log (`/usr/bin/log stream`, predicate-filtered to
bluetoothd) and fires an action on each detection. Actions:

    --mode log                    just record detections
    --mode opt-toggle             toggle-hold Left Option (keycode 58) -- hold-to-talk
                                  dictation apps (Typeless/Superwhisper/Wispr style)
    --mode shift-cmd-f1           toggle-hold Shift+Command+F1 (keycode 122)
    --mode key-toggle:<kc>[:<flags>]   toggle-hold any keycode/chord
    --mode key-tap:<kc>[:<flags>]      tap any keycode/chord once per detection
    --mode fn2                    tap Fn twice (macOS Dictation toggle)
    --mode cmd:<command>          run an arbitrary shell command per detection

Keycodes: 58/61 Option, 59/62 Control, 55/54 Command, 56/60 Shift, 63 Fn,
          105 F13, 122 F1.
Flags (hex): 0x20000 Shift, 0x100000 Command, 0x80000 Option,
             0x40000 Control, 0x800000 Fn.  Shift+Command = 0x120000.
See README.md for the full investigation and setup.
"""
import argparse, os, signal, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
KEYPOST = os.path.join(HERE, "keypost")
LOGFILE = os.path.join(HERE, "detector.log")

def logmsg(s):
    line = f"[{time.strftime('%H:%M:%S')}] {s}"
    print(line, flush=True)
    with open(LOGFILE, "a") as f:
        f.write(line + "\n")

def post(action, kc, flags=0):
    argv = [KEYPOST, action, str(kc)]
    if flags:
        argv.append(hex(flags))
    r = subprocess.run(argv, capture_output=True, text=True)
    if r.returncode != 0 or "NO_POST_ACCESS" in r.stderr:
        logmsg(f"keypost {action} {kc} flags={flags:#x} FAILED: {r.stderr.strip()}")

# named presets: mode -> (keycode, CGEventFlags)
# NOTE: function keys (F1..F12) must carry kCGEventFlagMaskSecondaryFn (0x800000)
# or Carbon RegisterEventHotKey (Electron globalShortcut, many apps) will not
# match the chord. NSEventModifierFlagFunction is set on real F-key presses.
PRESETS = {
    "opt-toggle":     (58,  0x80000),                  # Left Option, hold-to-talk
    "shift-cmd-f1":   (122, 0x20000 | 0x100000 | 0x800000),  # Shift+Command+F1
}

class Detector:
    def __init__(self, args):
        self.addr = args.address.upper()
        self.mode = args.mode
        self.debounce = args.debounce
        self.last = 0.0
        self.held = None          # (keycode, flags) currently held, or None

    def _toggle(self, kc, flags):
        if self.held == (kc, flags):
            post("up", kc, flags); self.held = None
            logmsg(f"  -> key {kc} flags={flags:#x} UP")
        else:
            if self.held is not None:
                post("up", self.held[0], self.held[1])
            post("down", kc, flags); self.held = (kc, flags)
            logmsg(f"  -> key {kc} flags={flags:#x} DOWN")

    def fire(self):
        now = time.time()
        if now - self.last < self.debounce:
            return
        self.last = now
        logmsg(f"DETECTED voice-command from {self.addr} mode={self.mode}")
        m = self.mode
        if m == "log":
            pass
        elif m in PRESETS:
            kc, flags = PRESETS[m]
            self._toggle(kc, flags)
        elif m.startswith("key-toggle:") or m.startswith("key-tap:"):
            kind, _, spec = m.partition(":")
            parts = spec.split(":")
            kc = int(parts[0])
            flags = int(parts[1], 0) if len(parts) > 1 else 0
            if kind == "key-toggle":
                self._toggle(kc, flags)
            else:
                post("tap", kc, flags)
                logmsg(f"  -> key {kc} flags={flags:#x} TAP")
        elif m == "fn2":
            post("tap", 63, 0x800000); time.sleep(0.15); post("tap", 63, 0x800000)
            logmsg("  -> Fn x2 (dictation toggle)")
        elif m.startswith("cmd:"):
            cmd = m[4:]
            logmsg(f"  -> running: {cmd}")
            subprocess.Popen(cmd, shell=True)
        else:
            logmsg(f"  -> unknown mode {m}")

    def cleanup(self):
        if self.held is not None:
            post("up", self.held[0], self.held[1]); self.held = None

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--address", default=os.environ.get("BUDS_ADDRESS", "AA:BB:CC:DD:EE:FF"),
                    help="Bluetooth address of the buds (env BUDS_ADDRESS)")
    ap.add_argument("--mode", default="log")
    ap.add_argument("--debounce", type=float, default=0.8)
    args = ap.parse_args()
    det = Detector(args)
    signal.signal(signal.SIGTERM, lambda *a: (det.cleanup(), sys.exit(0)))
    signal.signal(signal.SIGINT, lambda *a: (det.cleanup(), sys.exit(0)))
    logmsg(f"detector start addr={args.address} mode={args.mode}")
    while True:
        p = subprocess.Popen(
            ["/usr/bin/log", "stream", "--style", "compact",
             "--predicate", 'process == "bluetoothd"'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        try:
            for line in p.stdout:
                if "start voice command" in line and args.address.upper() in line.upper():
                    det.fire()
        finally:
            p.terminate()
        logmsg("log stream ended, restarting in 2s...")
        time.sleep(2)

if __name__ == "__main__":
    main()
