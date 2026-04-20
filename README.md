# Klang

Bit-perfect audio for Linux, in three clicks.

Klang detects your USB DAC, configures PipeWire to match its native
capabilities, and verifies that audio reaches the hardware at the source
sample rate. No resampling, no downsampling, no guesswork.

## Why

Plugging a hi-res DAC into Linux currently means editing PipeWire config
files, running `pactl list sinks`, and hoping you guessed the right rates.
Klang does it for you. It reads what your DAC actually supports from the
kernel, writes a matched config, and plays a test tone to prove the chain
is bit-perfect.

## Status

Early alpha. Under active development.

## Install (once AUR package is live)

```sh
yay -S klang-git
```

## Usage

```sh
klang detect         # list USB DACs and their capabilities
klang configure KA11 # write PipeWire config for a specific DAC
klang verify         # play test tone and confirm bit-perfect output
klang-gui            # launch the wizard
```

## Roadmap

See [CHANGELOG.md](./CHANGELOG.md) and the project board.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
