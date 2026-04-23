# How Klang works

Klang is a thin orchestration layer over PipeWire and WirePlumber. It doesn't
ship new audio code; it generates the same config files an experienced Linux
audio user would write by hand, but derives them from what your hardware
actually reports, and verifies the result.

## The four stages

### 1. Detect (`klang.core.detect`)

Parses `/proc/asound/` directly. No external tools invoked.

- `/proc/asound/cards` → index, card id, driver, display name, long name.
- `/proc/asound/cardN/usbid` → USB vendor/product, also flags the card as USB.
- `/proc/asound/cardN/stream0` → `Altset` blocks with `Format`, `Channels`,
  `Rates`, `Bits`. DSD is inferred from format strings starting with `DSD`.

The result is a list of `Dac` objects. The parser takes an injectable
`proc_asound` path so tests can drive it against fixture trees without
touching the real filesystem.

### 2. Configure (`klang.core.pipewire`)

Generates two drop-in files and rewrites both on each `--write`:

**Per-DAC WirePlumber rule** at `~/.config/wireplumber/wireplumber.conf.d/50-klang-<card_id>.conf`

```
monitor.alsa.rules = [
  {
    matches = [ { alsa.card_name = "FIIO KA11" } ]
    actions = {
      update-props = {
        audio.format = "S32_LE"
        audio.allowed-rates = [ 44100 48000 88200 96000 176400 192000 352800 384000 ]
        session.suspend-timeout-seconds = 0
      }
    }
  }
]
```

- `audio.format` pins the DAC's highest-bit native format (format conversion
  between bit depths is lossless padding, so this is safe).
- `audio.allowed-rates` is the set of rates this sink is willing to run at.
- `audio.rate` is deliberately **not** set. Pinning it forces the node to
  that rate and overrides rate switching, this was the bug fixed in 0.1.1.
- `session.suspend-timeout-seconds = 0` keeps the DAC awake so the first
  sample of playback isn't lost to a wake-up pop.

**PipeWire graph drop-in** at `~/.config/pipewire/pipewire.conf.d/50-klang-rates.conf`

```
context.properties = {
  default.clock.allowed-rates = [ 44100 48000 88200 96000 176400 192000 352800 384000 ]
}
```

Without this file, per-node `audio.allowed-rates` is silently ignored for
any rate outside PipeWire's compiled-in defaults, the graph has to agree
to switch before any sink can. The rate list is the union of all detected
DACs' PCM rates plus PipeWire's standard defaults.

### 3. Verify (`klang.core.verify`)

1. Generate a 16-bit stereo sine at the requested rate in memory (Python's
   `wave` stdlib, no numpy, no sox).
2. Find the DAC's sink node name by parsing `pactl list sinks` for the
   sink whose `alsa.card_name` matches the DAC. This matters because
   `pw-cat` plays to the default sink by default, not to the DAC you're
   trying to verify.
3. Spawn `pw-cat --playback --target <node.name> <tone.wav>`.
4. Poll `/proc/asound/cardN/pcm0p/sub0/hw_params` every 200 ms until the
   PCM opens (or time out).
5. Parse the rate and format, compare to the source rate. If the kernel
   says ALSA ran at the source rate and bit depth is ≥ 16, you're
   bit-perfect. If not, report what PipeWire actually did.

The kernel is the ground truth here, not `pw-top`, not `pactl`. If
something in the graph resamples, the ALSA `rate:` field will disagree
with the source rate, and Klang will tell you so.

### 4. GUI (`klang.gui.app`)

A PySide6 wrapper around the same `klang.core` helpers. On launch it runs
detection, exposes each DAC's supported rates in a dropdown, and offers
two buttons: `Install config` (writes both drop-ins) and `Verify` (runs
the flow above in a worker thread, streams the result to a log pane).

Nothing in the GUI duplicates logic that exists in `klang.core`, it's a
thin view.

## Match strategy

All per-DAC rules match on `alsa.card_name`, which is the exact card name
ALSA exposes (e.g. `C-Media(R) Audio`, `KA11`). This is the same string
you see in `/proc/asound/cards` and in `pactl list sinks`, so the match
key is consistent across the detect → configure → verify pipeline.

If the kernel renames the card (rare, but possible with udev rules), the
rule will stop matching, regenerate with `klang configure` and the new
name will be picked up from `/proc/asound` on the next pass.

## DSD

`klang configure --dsd` picks the DAC's highest DSD altset instead of
PCM. The emitted config sets `audio.format = "DSD_U32_LE"` (or similar)
and lists the DSD rates in `audio.allowed-rates`. Native DoP playback
requires player-side support, PipeWire doesn't invent DSD streams, it
passes them through. In practice very few Linux players send DoP, so
treat this as a config convenience, not a product feature.
