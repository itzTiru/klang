# Changelog

All notable changes to Klang are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `klang verify` and `klang-gui` now warn when the DAC's PipeWire sink is
  on an IEC958 (Digital S/PDIF) or Pro Audio profile. Both profiles can
  silently replace the expected Analog Stereo profile after a
  WirePlumber restart, and both cause broken stereo on headphones. The
  warning includes the one-line `pactl set-card-profile` fix.
- `klang configure --write` prints a post-restart reminder with the
  `pactl` commands to check and correct the active profile.
- Troubleshooting docs cover the profile-shuffle scenario end to end.

## [0.1.1] - 2026-04-23

### Fixed
- `klang verify` now targets the DAC's own PipeWire sink via `--target
  <node.name>` (discovered by parsing `pactl list sinks` for a matching
  `alsa.card_name`), instead of playing to whatever sink happens to be
  default. Before this, verifying any DAC that wasn't the default sink
  produced "PCM never opened" even when playback was working.
- `klang configure` now also writes a graph-level PipeWire drop-in at
  `~/.config/pipewire/pipewire.conf.d/50-klang-rates.conf` containing
  `default.clock.allowed-rates` as the union of all detected DACs' PCM
  rates (plus PipeWire's defaults). Per-node `audio.allowed-rates` only
  declares what the sink *accepts*; the graph still has to agree to
  switch, and without this file any rate outside PipeWire's default set
  (e.g. 352.8/384 kHz on high-res DACs) would be silently resampled.
  Verified end-to-end on a FIIO KA11 at 44.1 → 384 kHz.

## [0.1.0] - 2026-04-23

### Added
- Repo scaffold, pyproject, CI, empty module structure (Stage 0).
- DAC detection (Stage 1): parses `/proc/asound/cards`, `cardN/usbid`, and
  `cardN/stream0` into `Dac` objects with playback formats, rates, bit depth,
  and DSD flag. `klang detect` renders live hardware; `--include-all` also
  lists non-USB playback devices. Parser is filesystem-injectable for tests.
- PipeWire configuration (Stage 2): `klang configure <card-id|index>` picks
  the highest-bit altset and emits a WirePlumber drop-in
  (`monitor.alsa.rules`) setting `audio.format`, `audio.allowed-rates`, and
  `session.suspend-timeout-seconds = 0`. Matches by `alsa.card_name`.
  Dry-run by default; `--write` installs to
  `~/.config/wireplumber/wireplumber.conf.d/`, `--system` to `/etc/`.
  `--dsd` targets the DAC's highest DSD altset for DoP-capable apps.
- Bit-perfect verification (Stage 3): `klang verify <card-id|index>` plays
  an in-memory 16-bit stereo sine via `pw-cat` and reads the kernel's
  `/proc/asound/cardN/pcm0p/sub0/hw_params` to confirm ALSA ran at the
  source rate with no resampling. `--rate`, `--duration`, and `--freq` are
  tunable; exits non-zero if the PCM stays closed or the rate mismatches.
- PySide6 GUI wizard (Stage 4): `klang-gui` launches a window that detects
  DACs, installs the bit-perfect config, and runs a verify pass, all from
  the same core helpers as the CLI.
- Icon asset (`data/icons/klang.svg`) and Arch AUR `PKGBUILD` under
  `packaging/aur/`, matching the README's `yay -S klang-git` promise.

### Fixed
- Config no longer pins `audio.rate` on the sink node; pinning it would
  force the graph into that rate and defeat `audio.allowed-rates`.
  Verified on real hardware: with the emitted config installed, 44.1 kHz
  and 48 kHz sources both reach ALSA at the source rate (bit-perfect).
