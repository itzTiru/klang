"""Bit-perfect verification. Plays a tone and reads ALSA's real hw_params."""

from __future__ import annotations

import io
import math
import re
import struct
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path


@dataclass
class HwParams:
    """Parsed contents of /proc/asound/cardN/pcmMp/subK/hw_params."""

    format: str
    rate: int
    bits: int
    channels: int


@dataclass
class VerifyResult:
    ok: bool
    reason: str
    expected_rate: int
    actual: HwParams | None


def generate_sine_wav(
    rate: int,
    duration: float = 3.0,
    freq: float = 1000.0,
    amplitude: float = 0.3,
) -> bytes:
    """Generate a 16-bit stereo sine WAV. 16-bit is universal and PipeWire will
    pad the bit depth to match the DAC without altering sample values."""
    n = int(rate * duration)
    peak = int(32767 * max(0.0, min(amplitude, 1.0)))
    frames = bytearray(n * 4)
    two_pi_f_over_r = 2.0 * math.pi * freq / rate
    for i in range(n):
        s = int(peak * math.sin(two_pi_f_over_r * i))
        struct.pack_into("<hh", frames, i * 4, s, s)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(bytes(frames))
    return buf.getvalue()


def parse_hw_params(text: str) -> HwParams | None:
    """Parse hw_params content. Returns None if the PCM is closed."""
    stripped = text.strip()
    if not stripped or stripped == "closed":
        return None
    fields: dict[str, str] = {}
    for line in stripped.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    try:
        rate_token = fields["rate"].split()[0]
        return HwParams(
            format=fields["format"],
            rate=int(rate_token),
            bits=_bits_for_format(fields["format"]),
            channels=int(fields["channels"]),
        )
    except (KeyError, ValueError):
        return None


def hw_params_path(
    card_index: int,
    device: int = 0,
    sub: int = 0,
    proc_asound: Path | str = "/proc/asound",
) -> Path:
    return Path(proc_asound) / f"card{card_index}" / f"pcm{device}p" / f"sub{sub}" / "hw_params"


def check_bit_perfect(expected_rate: int, actual: HwParams | None) -> VerifyResult:
    """Return a pass/fail judgement given expected source rate and observed ALSA params."""
    if actual is None:
        return VerifyResult(
            ok=False,
            reason="PCM never opened, playback didn't reach the DAC.",
            expected_rate=expected_rate,
            actual=None,
        )
    if actual.rate != expected_rate:
        return VerifyResult(
            ok=False,
            reason=(
                f"PipeWire resampled: source {expected_rate} Hz → ALSA {actual.rate} Hz. "
                "Check audio.allowed-rates in the klang config."
            ),
            expected_rate=expected_rate,
            actual=actual,
        )
    if actual.bits < 16:
        return VerifyResult(
            ok=False,
            reason=f"ALSA bit-depth {actual.bits} is below the 16-bit source.",
            expected_rate=expected_rate,
            actual=actual,
        )
    return VerifyResult(
        ok=True,
        reason=(
            f"Bit-perfect: ALSA running at {actual.rate} Hz, {actual.format} "
            f"({actual.bits}-bit, {actual.channels} ch)."
        ),
        expected_rate=expected_rate,
        actual=actual,
    )


def profile_hint(sink_name: str | None) -> str | None:
    """Return a short human-readable hint if the sink's name suggests the card
    is on an unusual profile. After a PipeWire/WirePlumber restart, some cards
    switch to IEC958 (digital S/PDIF) or Pro Audio (split mono channels) even
    though the user wanted analog stereo, both sound broken on headphones.
    """
    if not sink_name:
        return None
    lowered = sink_name.lower()
    if "iec958" in lowered:
        return (
            "sink is on a Digital/SPDIF profile (iec958). Headphone output on "
            "this card probably needs the Analog Stereo profile, run "
            "`pactl set-card-profile <card> output:analog-stereo`."
        )
    if "pro-output" in lowered or "pro-input" in lowered:
        return (
            "sink is on the Pro Audio profile, which splits each physical "
            "channel into its own mono sink. Stereo apps can end up in one "
            "ear. Switch to Analog Stereo with "
            "`pactl set-card-profile <card> output:analog-stereo`."
        )
    return None


def find_sink_node_name(card_name: str, pactl_output: str | None = None) -> str | None:
    """Return the first PipeWire sink node.name whose alsa.card_name matches `card_name`.

    Pass pactl_output for tests; otherwise shells out to `pactl list sinks`.
    Returns None if pactl fails or no sink matches.
    """
    if pactl_output is None:
        try:
            pactl_output = subprocess.run(
                ["pactl", "list", "sinks"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            ).stdout
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None
    return _parse_sink_for_card(pactl_output, card_name)


def _parse_sink_for_card(text: str, card_name: str) -> str | None:
    """Scan `pactl list sinks` output for a sink whose alsa.card_name matches."""
    current_name: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        m = re.match(r"^Name:\s+(\S+)", stripped)
        if m:
            current_name = m.group(1)
            continue
        m = re.match(r'^alsa\.card_name\s*=\s*"(.+)"$', stripped)
        if m and m.group(1) == card_name and current_name is not None:
            return current_name
    return None


_FORMAT_BITS = {
    "S8": 8,
    "U8": 8,
    "S16_LE": 16,
    "S16_BE": 16,
    "U16_LE": 16,
    "U16_BE": 16,
    "S24_LE": 24,
    "S24_BE": 24,
    "S24_3LE": 24,
    "S24_3BE": 24,
    "S32_LE": 32,
    "S32_BE": 32,
    "FLOAT_LE": 32,
    "FLOAT_BE": 32,
    "FLOAT64_LE": 64,
    "FLOAT64_BE": 64,
}


def _bits_for_format(fmt: str) -> int:
    return _FORMAT_BITS.get(fmt, 0)
