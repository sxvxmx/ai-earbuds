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

    --mode log               just record detections
    --mode opt-toggle        toggle-hold Left Option (keycode 58) -- hold-to-talk
                             dictation apps (Typeless/Superwhisper/Wispr style)
    --mode key-toggle:<kc>   toggle-hold any keycode (e.g. key-toggle:59 = Ctrl)
    --mode key-tap:<kc>      tap any keycode once per detection
    --mode fn2               tap Fn twice (macOS Dictation toggle)
    --mode cmd:<command>     run an arbitrary shell command per detection

Keycodes: 58/61 Option, 59/62 Control, 56/60 Command, 63 Fn, 105 F13.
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

def post(action, kc):
    r = subprocess.run([KEYPOST, action, str(kc)], capture_output=True, text=True)
    if r.returncode != 0 or "NO_POST_ACCESS" in r.stderr:
        logmsg(f"keypost {action} {kc} FAILED: {r.stderr.strip()}")

class Detector:
    def __init__(self, args):
        self.addr = args.address.upper()
        self.mode = args.mode
        self.debounce = args.debounce
        self.last = 0.0
        self.held_key = None

    def _toggle(self, kc):
        if self.held_key == kc:
            post("up", kc); self.held_key = None
            logmsg(f"  -> key {kc} UP")
        else:
            if self.held_key is not None:
                post("up", self.held_key)
            post("down", kc); self.held_key = kc
            logmsg(f"  -> key {kc} DOWN")

    def fire(self):
        now = time.time()
        if now - self.last < self.debounce:
            return
        self.last = now
        logmsg(f"DETECTED voice-command from {self.addr} mode={self.mode}")
        m = self.mode
        if m == "log":
            pass
        elif m == "opt-toggle":
            self._toggle(58)
        elif m.startswith("key-toggle:"):
            self._toggle(int(m.split(":", 1)[1]))
        elif m.startswith("key-tap:"):
            kc = int(m.split(":", 1)[1]); post("tap", kc)
            logmsg(f"  -> key {kc} TAP")
        elif m == "fn2":
            post("tap", 63); time.sleep(0.15); post("tap", 63)
            logmsg("  -> Fn x2 (dictation toggle)")
        elif m.startswith("cmd:"):
            cmd = m[4:]
            logmsg(f"  -> running: {cmd}")
            subprocess.Popen(cmd, shell=True)
        else:
            logmsg(f"  -> unknown mode {m}")

    def cleanup(self):
        if self.held_key is not None:
            post("up", self.held_key); self.held_key = None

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
