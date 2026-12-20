# Bud Gesture Detector for macOS

Detect a Bluetooth earbud's long-press (e.g. **REDMI Buds 8 Lite, left bud long-press → "Voice assistant"**) on macOS and turn it into a keystroke or any shell command — for push-to-talk dictation and similar tricks.

**Why this exists:** headset gestures never reach macOS as keyboard/media-key events, so the usual remapping tools (Karabiner-Elements, CGEventTap-based remappers) see nothing. But `bluetoothd` logs the gesture the instant it arrives. This repo tails that log and acts on it. Detection latency measured: same-second.

Tested on: MacBook Air, macOS 14.8.7 (23J520), REDMI Buds 8 Lite (model M2539E1).

## TL;DR

1. In the **Xiaomi Earbuds** phone app: *Gestures → Press and hold left earphone → Voice assistant*.
2. Build the key poster: `./build.sh`
3. Run the detector with your buds' Bluetooth address:
   ```sh
   ./detector.py --address AA:BB:CC:DD:EE:FF --mode opt-toggle
   ```
4. Long-press the left bud → detector posts a held Left Option (for hold-to-talk dictation apps). Long-press again → releases it.

## How it works

```
left bud long-press
  → HFP voice-recognition activation (AT+BVRA)
  → bluetoothd logs: Received 'start voice command' event for device <addr>
  → detector.py tails /usr/bin/log stream (predicate: process == "bluetoothd")
  → keypost posts a synthetic key event (CGEvent, kCGHIDEventTap)
  → frontmost app receives it (dictation app, Shortcuts, anything)
```

Detection is **observation, not interception**: the original voice-assistant activation still happens (harmless when Siri/Assistant is disabled), and if you map a gesture to Play/Pause it will still toggle playback. For push-to-talk that's fine — you only need the trigger.

## Modes

| Mode | Effect |
|---|---|
| `--mode log` | Record detections to `detector.log` only |
| `--mode opt-toggle` | Toggle-hold Left Option (keycode 58) — Typeless / Superwhisper style |
| `--mode shift-cmd-f1` | Toggle-hold **⇧⌘F1** (keycode 122) — hold-to-talk apps bound to that chord |
| `--mode key-toggle:<kc>[:<flags>]` | Toggle-hold any key or chord. 59/62 Ctrl, 55/54 Cmd, 56/60 Shift, 58/61 Option, 63 Fn, 105 F13, 122 F1 |
| `--mode key-tap:<kc>[:<flags>]` | Tap any key or chord once per detection |
| `--mode fn2` | Tap Fn twice (macOS Dictation, if its shortcut is Fn) |
| `--mode cmd:<command>` | Run any shell command, e.g. `--mode 'cmd:open -a Superwhisper'` or `--mode 'cmd:shortcuts run "Toggle Dictation"'` |

`<flags>` is a hex `CGEventFlags` mask for chords: `0x20000` Shift, `0x100000` Command, `0x80000` Option, `0x40000` Control, `0x800000` Fn. So ⇧⌘F1 is `key-tap:122:0x920000` (note the `0x800000` — function keys need the Fn flag or app-level Carbon hotkeys won't match):

```sh
./detector.py --mode shift-cmd-f1                 # toggle-hold ⇧⌘F1
./detector.py --mode 'key-tap:122:0x920000'       # tap ⇧⌘F1
./detector.py --mode 'key-toggle:122:0x920000'    # same as shift-cmd-f1
```

Chord posting is exact: modifier `flagsChanged` events are sent around the key event and released afterwards, so no modifier is left stuck.

The buds' address can also be set via the `BUDS_ADDRESS` env var. Find yours with:

```sh
system_profiler SPBluetoothDataType | grep -A2 -i redmi
# or watch the log once and copy it from a "start voice command" line
```

## Build & permissions

```sh
./build.sh   # clang -O2 -o keypost keypost.c -framework ApplicationServices -framework CoreFoundation
```

- **Accessibility**: `keypost` needs it to post synthetic key events. Grant in *System Settings → Privacy & Security → Accessibility*. (If launched from a terminal that already has Accessibility, it inherits that.)
- **Input Monitoring**: not required for the detector itself.
- Dictation apps: set your app's push-to-talk key to match the mode you choose (e.g. Left Option).

## Run at login (optional)

Create `~/Library/LaunchAgents/com.example.buddetector.plist` pointing at `detector.py` with your `--mode`/`--address`, then:

```sh
launchctl load ~/Library/LaunchAgents/com.example.buddetector.plist
```

## Investigation findings

Full experiment log with raw excerpts: [FINDINGS.md](FINDINGS.md). Summary:

- **Xiaomi side:** gestures are assigned in the Xiaomi Earbuds app (iOS/Android only) and stored on the buds. Assignable presets include play/pause, previous/next, volume ±, voice assistant, and noise-cancellation cycling. The app path for voice assistant is *Gestures → Press and hold left/right earphone → Voice assistant* (Xiaomi FAQ KA-649332).
- **HID remapping (Karabiner / CGEventTap): does not work.** Three capture rounds (session tap, HID tap, HID tap + keyboard control) logged normal keyboard presses (`A` keycodes decoded correctly) but **zero** events from any bud gesture — while music playback demonstrably reacted (pause/volume). AVRCP/voice events are routed by bluetoothd through the private MediaRemote path, bypassing the public `NSSystemDefined` channel remappers listen to. This matches published limitations for manufacturer long-press gestures in CGEventTap remappers.
- **IOHIDManager:** the buds expose no HID device on macOS (`hidutil list`, `ioreg`) — nothing to match.
- **IOBluetooth HandsFree Audio Gateway API:** exists publicly, but bluetoothd owns the HFP RFCOMM link as the system audio gateway; a second gateway client can't attach to the same channel in practice.
- **`media-control stream`** (MediaRemote): observes Now Playing diffs only — needs music playing, and cannot see voice-recognition events at all.
- **Unified log (`bluetoothd`): works.** Every relevant command is logged with the device address, e.g.:
  ```
  Received voice recognition event from device AA:BB:CC:DD:EE:FF
  Received 'start voice command' event for device AA:BB:CC:DD:EE:FF
  Received Start Voice Command - Activating Siri for <private>
  Received AVRCP Pause command from device AA:BB:CC:DD:EE:FF
  Received AVRCP Play command from device AA:BB:CC:DD:EE:FF
  ```
  A predicate-filtered `/usr/bin/log stream` subprocess is a public, unprivileged CLI — no root, no private entitlements, no kernel/system extension.

## Limitations

- Detection only — the gesture's built-in effect (Siri activation attempt, playback toggle) still occurs.
- The action model is toggle-based for hold-to-talk keys: press once to start, again to stop. If a detection is ever missed, the synthetic key can stay held until the next press (the daemon releases it on SIGTERM/SIGINT).
- Tested on macOS 14.8.7 with one earbud model. Log wording (`start voice command`) could change in future macOS versions — if detections stop, grep the bluetoothd log while pressing the bud to find the new phrasing and update `detector.py`.
- Bluetooth multipoint: if the buds are connected to a phone at the same time, gestures may be routed to the phone instead. Try with the phone disconnected first.

## Files

- `detector.py` — log tailer + action dispatch (restart-on-crash, 0.8s debounce)
- `keypost.c` — CGEvent key/chord poster (`down|up|tap <keycode> [flags]`)
- `build.sh` — builds `keypost`
- `FINDINGS.md` — raw experiment captures and decoding

## License

MIT — see `LICENSE`.
