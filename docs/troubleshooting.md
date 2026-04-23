# Troubleshooting

## `klang verify` reports "PCM never opened"

Klang couldn't find a PipeWire sink matching the DAC's card name, and fell
back to the default sink, which isn't your DAC. Fix:

```sh
pactl list sinks | grep -E "(Name:|alsa\.card_name)"
```

If you don't see your DAC's `alsa.card_name` line, PipeWire hasn't created
a sink for it (check `systemctl --user status wireplumber`). If you see
the card but Klang still can't match it, open an issue with the output.

## `klang verify` reports resampling

**First stream locks the rate.** If a 48 kHz stream is already running
(YouTube tab, Discord, anything) when you start a 44.1 kHz source, the
graph stays at 48 kHz and the 44.1 kHz source gets resampled. Close other
audio streams and try again. This is a PipeWire graph-behavior gotcha,
not a Klang bug.

**Klang config not loaded.** After writing the config, you must restart
the audio stack:

```sh
systemctl --user restart pipewire pipewire-pulse wireplumber
```

A WirePlumber restart alone is often enough, but the full three-service
restart guarantees both graph-level and node-level rules reload.

**Rate above PipeWire defaults.** For 352.8 / 384 kHz (and some older
distros, 176.4 / 192 kHz too), you need the graph drop-in Klang writes at
`~/.config/pipewire/pipewire.conf.d/50-klang-rates.conf`. If that file is
missing, regenerate with `klang configure <id> --write`, it writes both
the WirePlumber and PipeWire drop-ins.

## The rule isn't applying at all

Check the drop-in parsed cleanly:

```sh
wpctl status           # does your DAC appear?
journalctl --user -u wireplumber -b --since "1 min ago"
```

SPA-JSON parse errors show up in the WirePlumber log. The most common
cause is a quote character in the card name that wasn't escaped, but
Klang handles that automatically, so this is rare.

## Uninstalling the config

```sh
rm ~/.config/wireplumber/wireplumber.conf.d/50-klang-*.conf
rm ~/.config/pipewire/pipewire.conf.d/50-klang-rates.conf
systemctl --user restart pipewire pipewire-pulse wireplumber
```

Klang only writes files with the `50-klang-` prefix. Nothing else in your
PipeWire or WirePlumber setup is modified.

## Only one side of the headphones plays after `klang configure --write`

The PipeWire / WirePlumber restart can shuffle your DAC to the wrong
**profile**. Two profiles commonly cause this:

- `output:iec958-stereo`: Digital S/PDIF output. The headphone jack isn't
  wired for it, so you get silence or one-channel artifacts.
- `pro-audio`: Pro Audio profile that splits each physical channel into
  its own mono sink. A stereo app can end up in just the left sink.

Check the active profile:

```sh
pactl list cards | grep -B1 "Active Profile" | grep -A1 "<your-dac-name>"
```

Fix it with:

```sh
pactl set-card-profile alsa_card.usb-<long-name>-XX output:analog-stereo
pactl set-default-sink alsa_output.usb-<long-name>-XX.analog-stereo
```

`klang verify` will flag this automatically: if the sink it targets has
`iec958` or `pro-output` in the name, it prints a warning with the fix
command. Klang itself doesn't pin the profile in config because users
with genuine S/PDIF or pro-audio setups would object.

## "I hear no difference after installing the config"

Expected. See [audibility.md](audibility.md). What Klang fixes that you
might actually hear:

- Pops or dropped first half-seconds at playback start (suspend timeout).
- Severe resampler artifacts, if your distro shipped a bad resampler
  (uncommon on modern PipeWire).

What Klang does **not** change audibly:

- Anything about 192 kHz vs 384 kHz playback of the same source.
- Anything about CD-quality vs hi-res sources through the same DAC.

## The GUI won't start

```sh
klang-gui
# → ImportError: PySide6
```

Install the GUI extra:

```sh
pip install 'klang[gui]'
```

Or on Arch:

```sh
sudo pacman -S pyside6
```

## I have two identical DACs

Klang's rules match on `alsa.card_name`, which will be identical for two
of the same DAC. Both will get the same per-DAC config, usually fine.
If you need different settings per physical card, you currently have to
edit the drop-in by hand and match on `alsa.long_card_name` or a
udev-assigned id. A future release may expose this.
