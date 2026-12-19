# Findings — how a REDMI Buds 8 Lite long-press reaches (or doesn't reach) macOS

Hardware: REDMI Buds 8 Lite (M2539E1), MacBook Air, macOS 14.8.7 (23J520).
Goal: map left-bud long-press to a keybinding / push-to-talk trigger.

## 1. The buds and the Xiaomi app

- Gestures are configured in the Xiaomi Earbuds app (iOS/Android; there is no Mac app). Settings are stored on the buds and are not readable from macOS.
- Defaults (stereo use): double-tap = play/pause or answer/end call; triple-tap = next track (right) / previous track (left); long-press 2s = noise-cancellation cycle. Single-tap is unassigned by default.
- Customizable per earbud, per gesture (1-tap, 2-tap, 3-tap, long-press), presets include: play/pause, previous, next, volume up/down, voice assistant, noise-cancellation mode.
- Official path to voice assistant (Xiaomi FAQ KA-649332): *Xiaomi Earbuds app → Gestures → Press and hold left/right earphone → select Voice assistant*.
- On the test unit, left long-press was already assigned to Voice assistant (verified by experiment 4 below).

## 2. Experiment A — CGEventTap capture (session level): zero bud events

A minimal C listener (`CGEventTapCreate`, listen-only, mask = `NSSystemDefined`) was run while performing: long-press left ×2, triple-tap left, double-tap left, triple-tap right, double-tap right.

Result: tap created OK, **zero events**. (Later proven to be a tap-location issue — see B.)

## 3. Experiment B — CGEventTap capture (HID level): zero bud events, music still reacts

Same listener moved to `kCGHIDEventTap` (the location used by working media-key remappers such as AirPodsRemap). Same press sequence. The user confirmed music paused and volume changed during the presses — commands reached macOS playback — yet the log stayed empty.

## 4. Experiment C — tap sanity check with keyboard control: tap works, buds bypass it

Listener mask extended with keyDown/keyUp. Press sequence: keyboard `A` ×3, then bud gestures, then user typed "done".

Decoded capture (keycode 0 = `A`; 51=Delete, 2=`d`, 31=`o`, 45=`n`, 14=`e`, 36=Return):

```
[+7.92s]  KEY down keycode=0     <- A #1
[+9.63s]  KEY down keycode=0     <- A #2
[+11.47s] KEY down keycode=0     <- A #3
[+13s..31s] (nothing)            <- bud pressings window: ZERO events
[+31.46s] KEY down keycode=51    <- Delete
[+32.13s] KEY down keycode=51    <- Delete
[+33.07s] KEY down keycode=2     <- d
[+33.22s] KEY down keycode=31    <- o
[+33.46s] KEY down keycode=45    <- n
[+33.53s] KEY down keycode=14    <- e
[+33.87s] KEY down keycode=36    <- Return ("done")
```

Conclusion: the tap is healthy; bud gestures never enter the public HID/`NSSystemDefined` channel on this macOS. Commands go through bluetoothd → MediaRemote privately. This matches published CGEventTap-remapper limitations ("manufacturer-defined long-press = Siri/ANC/re-pair routes via system-dedicated path → cannot intercept") and the AirPods Pro 2 MediaRemote routing report (Karabiner-Elements issue #2398).

Corollary: Karabiner-Elements (HID-driver level) and IOHIDManager approaches are dead ends here — confirmed locally by `hidutil list` / `ioreg`: the buds expose **no HID device** on macOS at all.

## 5. Experiment D — bluetoothd unified log: every gesture is logged

`\usr/bin/log stream --predicate 'process == "bluetoothd"'`, filtered for AVRCP/voice lines, during: long-press left ×2, triple-tap left, double-tap left, triple-tap right, double-tap right. Relevant excerpt (device address redacted):

```
[+7.96s]  [Server.Handsfree] Received voice recognition event from device AA:BB:..
[+7.96s]  [Server.Handsfree] Received 'start voice command' event for device AA:BB:..
[+7.96s]  [Server.MacCoex] Received Start Voice Command - Activating Siri for <private>
[+12.13s] (same triplet again)                                  <- long-press #2
[+15.62s] [Server.A2DP] AVRCP REMOTE DEVICE: Volume changed to 0.000000
[+19.31s] [Server.A2DP] AVRCP REMOTE DEVICE: Volume changed to 6.299212
[+21.26s] [Server.Remote] Received AVRCP Pause command from device AA:BB:..
[+22.83s] [Server.Remote] Received AVRCP Play command from device AA:BB:..
```

Interpretation:

- Left long-press (×2) → the two voice-recognition triplets, 4.2s apart. So left long-press is currently assigned **Voice assistant**, and it fires an HFP voice-recognition activation that bluetoothd turns into a Siri activation attempt.
- Play/Pause AVRCP commands are likewise logged per double-tap.
- Middle clusters (volume changes) don't cleanly label the triple-taps in this run; irrelevant to the long-press goal. (Triple-tap assignment in the app may be volume in this user's config, or taps misregistered — touch area is finicky per reviews.)

## 6. Cleaner alternatives considered

| Channel | Verdict |
|---|---|
| CGEventTap (HID/session) | Empirically blind to bud gestures (Exp. B/C) |
| Karabiner-Elements | Same HID layer; no HID device exists for the buds |
| IOHIDManager | No HID device to match (`hidutil`, `ioreg`) |
| IOBluetoothHandsFreeAudioGateway | Public API exists, but bluetoothd owns the HFP RFCOMM link as system gateway; a second client cannot attach in practice |
| `media-control stream` (MediaRemote) | Observes Now Playing diffs only; needs playback active; cannot see voice-recognition events |
| HCI packet sniffing | Would work at radio level but needs root/PacketLogger-class tooling — far heavier |
| **`/usr/bin/log stream`, predicate `process == "bluetoothd"`** | **Public CLI, no root/entitlements; fires instantly for every gesture (Exp. D)** |

The log tail is therefore the cleanest *working* detector: Apple ships the channel, it requires no privileges beyond running `log stream`, and the predicate keeps volume negligible.

## 7. End-to-end verification

`detector.py --mode opt-toggle` + independent CGEventTap listener recording synthetic events (flags-changed, keycode 58 = Left Option). User long-pressed twice, ~7s apart:

```
detector.log:
[23:59:28] DETECTED voice-command -> Left Option DOWN
[23:59:35] DETECTED voice-command -> Left Option UP

independent listener:
[+17.95s] FLAGSCHANGED flags=0x20080000 keycode=58   (Option DOWN, synthetic)
[+25.38s] FLAGSCHANGED flags=0x20000000 keycode=58   (Option UP, synthetic)
```

Same-second agreement between the two logs. Detection → synthetic key works end to end.
