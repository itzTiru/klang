"""Tests for bit-perfect verification helpers."""

from __future__ import annotations

import io
import wave
from pathlib import Path

from klang.core.verify import (
    HwParams,
    check_bit_perfect,
    find_sink_node_name,
    generate_sine_wav,
    hw_params_path,
    parse_hw_params,
    profile_hint,
)

PACTL_SINKS = """\
Sink #270
\tState: IDLE
\tName: alsa_output.usb-ASUSTeK_COMPUTER_INC._C-Media_R__Audio-00.analog-stereo
\tDescription: C-Media(R) Audio Analog Stereo
\tProperties:
\t\talsa.card_name = "C-Media(R) Audio"
\t\tdevice.vendor.id = "0x0b05"
Sink #274
\tState: SUSPENDED
\tName: alsa_output.usb-FIIO_FIIO_KA11-01.pro-output-0
\tDescription: FIIO KA11 Pro
\tProperties:
\t\talsa.card_name = "KA11"
\t\tdevice.vendor.id = "0x2972"
"""

OPEN_HW_PARAMS = """\
access: RW_INTERLEAVED
format: S24_3LE
subformat: STD
channels: 2
rate: 96000 (96000/1)
period_size: 1024
buffer_size: 16384
"""

CLOSED_HW_PARAMS = "closed\n"


def test_parse_hw_params_open() -> None:
    params = parse_hw_params(OPEN_HW_PARAMS)
    assert params is not None
    assert params.format == "S24_3LE"
    assert params.rate == 96000
    assert params.bits == 24
    assert params.channels == 2


def test_parse_hw_params_closed() -> None:
    assert parse_hw_params(CLOSED_HW_PARAMS) is None
    assert parse_hw_params("") is None


def test_parse_hw_params_unknown_format_has_zero_bits() -> None:
    text = "format: WEIRD_FMT\nchannels: 2\nrate: 44100 (44100/1)\n"
    params = parse_hw_params(text)
    assert params is not None
    assert params.bits == 0


def test_check_bit_perfect_match() -> None:
    actual = HwParams(format="S24_3LE", rate=96000, bits=24, channels=2)
    result = check_bit_perfect(expected_rate=96000, actual=actual)
    assert result.ok
    assert "Bit-perfect" in result.reason
    assert result.actual is actual


def test_check_bit_perfect_rate_mismatch() -> None:
    actual = HwParams(format="S16_LE", rate=48000, bits=16, channels=2)
    result = check_bit_perfect(expected_rate=44100, actual=actual)
    assert not result.ok
    assert "resampled" in result.reason
    assert "44100" in result.reason and "48000" in result.reason


def test_check_bit_perfect_closed_pcm() -> None:
    result = check_bit_perfect(expected_rate=48000, actual=None)
    assert not result.ok
    assert "never opened" in result.reason


def test_hw_params_path_shape(tmp_path: Path) -> None:
    p = hw_params_path(card_index=1, proc_asound=tmp_path)
    assert p == tmp_path / "card1" / "pcm0p" / "sub0" / "hw_params"


def test_find_sink_node_name_matches_by_card_name() -> None:
    assert (
        find_sink_node_name("C-Media(R) Audio", pactl_output=PACTL_SINKS)
        == "alsa_output.usb-ASUSTeK_COMPUTER_INC._C-Media_R__Audio-00.analog-stereo"
    )
    assert (
        find_sink_node_name("KA11", pactl_output=PACTL_SINKS)
        == "alsa_output.usb-FIIO_FIIO_KA11-01.pro-output-0"
    )


def test_find_sink_node_name_no_match_returns_none() -> None:
    assert find_sink_node_name("Nonexistent DAC", pactl_output=PACTL_SINKS) is None


def test_find_sink_node_name_empty_input() -> None:
    assert find_sink_node_name("anything", pactl_output="") is None


def test_profile_hint_flags_iec958() -> None:
    hint = profile_hint("alsa_output.usb-FIIO_FIIO_KA11-01.iec958-stereo")
    assert hint is not None
    assert "Digital" in hint or "iec958" in hint


def test_profile_hint_flags_pro_audio() -> None:
    hint = profile_hint("alsa_output.usb-FIIO_FIIO_KA11-01.pro-output-0")
    assert hint is not None
    assert "Pro Audio" in hint or "mono" in hint


def test_profile_hint_silent_on_analog_stereo() -> None:
    assert profile_hint("alsa_output.usb-FIIO_FIIO_KA11-01.analog-stereo") is None
    assert profile_hint(None) is None
    assert profile_hint("") is None


def test_generate_sine_wav_round_trips() -> None:
    data = generate_sine_wav(rate=48000, duration=0.1, freq=1000.0)
    with wave.open(io.BytesIO(data), "rb") as wav:
        assert wav.getnchannels() == 2
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 48000
        assert wav.getnframes() == 4800
        frames = wav.readframes(wav.getnframes())
    assert len(frames) == 4800 * 4
    # The sine touches zero at i=0 and is non-silent overall.
    assert frames[:4] == b"\x00\x00\x00\x00"
    assert any(b != 0 for b in frames)
