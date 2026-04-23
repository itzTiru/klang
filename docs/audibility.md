# Audibility, honestly

The short version: Klang does not make your music audibly better. What it
gives you is a verifiable signal path and fixes for two specific real
problems. Everything below is the long version of why.

## Nyquist, in one paragraph

Human hearing tops out around 20 kHz when you're young, 15-17 kHz as an
adult. To capture a sound of frequency F, a sample rate of 2F is sufficient.
CD's 44.1 kHz covers up to 22.05 kHz, already above human hearing. 96 kHz
covers up to 48 kHz. 192 kHz covers up to 96 kHz. 384 kHz covers up to
192 kHz. Every sample rate above 44.1 kHz is capturing frequencies nobody
on Earth has ever heard.

## What blind tests show

Meyer & Moran (2007, Journal of the Audio Engineering Society) ran blind
A/B tests comparing CD-quality audio against high-resolution. Listeners,
including audiophiles, could not distinguish at rates statistically
indistinguishable from chance. Dozens of follow-up studies have produced
the same result. This is not a fringe position, it's the mainstream
engineering consensus.

Jumping from 192 kHz to 384 kHz is, audibly, nothing. You cannot hear it.

## What actually changes what you hear

Ranked roughly by magnitude:

1. **Your headphones or speakers** dominate everything else.
2. **The recording and the room** are massive.
3. **Your DAC's analog stage** (noise floor, distortion) is small but real.
4. **Bit depth**: 16 vs 24 bit is about dynamic range. 16-bit's 96 dB
   floor is quieter than any listening room. 24-bit is useful for
   production headroom, not listening.

Sample rate above 44.1 kHz doesn't meaningfully appear on this list.

## What Klang actually fixes

Two of the items on the "bit-perfect is worth it" argument hold up:

**Suspend pops.** Many USB DACs produce an audible pop, click, or dropped
half-second when they wake from idle. Klang sets
`session.suspend-timeout-seconds = 0`, which keeps the DAC awake and
eliminates that. This is a real, audible fix.

**Broken hi-res promises.** If you bought a DAC advertised as 384 kHz and
Linux is silently resampling to 192 kHz because PipeWire's default
`default.clock.allowed-rates` doesn't include 352.8 or 384 kHz, your
hardware is being used below spec. Klang fixes that. Whether you hear
384 kHz is a separate question, but getting the capability you paid for
is a legitimate goal regardless of audibility.

## What bit-perfect really buys you

A clean, verifiable signal path. No resampling math between the file and
the DAC. No format conversions beyond lossless bit-depth padding. And, via
`klang verify`, proof that this is actually what's happening at the
kernel level, not just what the config says should happen.

For people who care about engineering integrity of the chain, this is
worth something. For people expecting a sonic revelation, it isn't.

## How to frame it

Honest framing Klang can defend in any audiophile forum:

- *"Guaranteed untouched signal path from file to DAC, verified at the
  kernel."*
- *"Delivers the sample rates your DAC advertises."*
- *"Eliminates suspend-induced pops."*

Framing to avoid (will be roasted, and correctly):

- *"Hear your music like never before."*
- *"Unlock the full potential of your DAC."* (with any implied sonic claim)
- *"Bit-perfect = better sound."*

The first set is true and defensible. The second set is marketing that
blind testing does not support.
