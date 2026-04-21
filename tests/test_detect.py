"""Unit tests for /proc/asound parsing."""

from __future__ import annotations

from pathlib import Path

from klang.core.detect import (
    _parse_altsets,
    _parse_cards,
    _parse_usbid,
    detect_dacs,
)

CARDS_TEXT = """\
 1 [Audio          ]: USB-Audio - C-Media(R) Audio
                      ASUSTeK COMPUTER INC. C-Media(R) Audio at usb-0000:00:14.0-9, full speed
 3 [sofhdadsp      ]: sof-hda-dsp - sof-hda-dsp
                      ASUSTeKCOMPUTERINC.-ASUSEXPERTBOOKB1500CEAEY_B1500CEAE-1.0-B1500CEAEY
"""

STREAM_TEXT = """\
ASUSTeK COMPUTER INC. C-Media(R) Audio at usb-0000:00:14.0-9, full speed : USB Audio

Playback:
  Status: Stop
  Interface 1
    Altset 1
    Format: S16_LE
    Channels: 2
    Endpoint: 0x01 (1 OUT) (SYNC)
    Rates: 44100, 48000
    Bits: 16
    Channel map: FL FR
    Altset 2
    Format: S24_3LE
    Channels: 2
    Endpoint: 0x01 (1 OUT) (SYNC)
    Rates: 44100, 48000, 88200, 96000, 176400, 192000
    Bits: 24
    Channel map: FL FR

Capture:
  Status: Stop
  Interface 2
    Altset 1
    Format: S16_LE
    Channels: 2
    Endpoint: 0x82 (2 IN) (SYNC)
    Rates: 44100, 48000
    Bits: 16
    Channel map: FL FR
"""

DSD_STREAM_TEXT = """\
FiiO DAC at usb-xxx : USB Audio

Playback:
  Interface 1
    Altset 1
    Format: S32_LE
    Channels: 2
    Rates: 44100, 48000, 88200, 96000, 176400, 192000, 352800, 384000
    Bits: 32
    Altset 2
    Format: DSD_U32_LE
    Channels: 2
    Rates: 352800, 705600
    Bits: 32
"""


def test_parse_cards_two_entries() -> None:
    entries = _parse_cards(CARDS_TEXT)
    assert len(entries) == 2
    assert entries[0].index == 1
    assert entries[0].card_id == "Audio"
    assert entries[0].driver == "USB-Audio"
    assert entries[0].name == "C-Media(R) Audio"
    assert entries[0].long_name.startswith("ASUSTeK COMPUTER INC.")
    assert entries[1].index == 3
    assert entries[1].card_id == "sofhdadsp"


def test_parse_cards_handles_blank_input() -> None:
    assert _parse_cards("") == []


def test_parse_usbid() -> None:
    assert _parse_usbid("0b05:6213\n") == ("0b05", "6213")
    assert _parse_usbid("garbage") == (None, None)


def test_parse_altsets_playback_only() -> None:
    from klang.core.detect import _extract_section

    playback = _extract_section(STREAM_TEXT, "Playback:")
    formats = _parse_altsets(playback)
    assert len(formats) == 2
    assert formats[0].format == "S16_LE"
    assert formats[0].bits == 16
    assert formats[0].channels == 2
    assert formats[0].rates == [44100, 48000]
    assert formats[0].dsd is False
    assert formats[1].format == "S24_3LE"
    assert formats[1].bits == 24
    assert 192000 in formats[1].rates


def test_parse_altsets_marks_dsd() -> None:
    from klang.core.detect import _extract_section

    playback = _extract_section(DSD_STREAM_TEXT, "Playback:")
    formats = _parse_altsets(playback)
    dsd = [f for f in formats if f.dsd]
    assert len(dsd) == 1
    assert dsd[0].format == "DSD_U32_LE"
    assert 705600 in dsd[0].rates


def test_detect_dacs_reads_from_fake_proc(tmp_path: Path) -> None:
    root = tmp_path / "asound"
    root.mkdir()
    (root / "cards").write_text(CARDS_TEXT)

    card1 = root / "card1"
    card1.mkdir()
    (card1 / "usbid").write_text("0b05:6213\n")
    (card1 / "stream0").write_text(STREAM_TEXT)

    card3 = root / "card3"
    card3.mkdir()
    # no usbid → not a USB card

    usb_only = detect_dacs(proc_asound=root)
    assert len(usb_only) == 1
    dac = usb_only[0]
    assert dac.card_index == 1
    assert dac.is_usb is True
    assert dac.vendor_id == "0b05"
    assert dac.product_id == "6213"
    assert dac.max_bits == 24
    assert dac.max_rate == 192000
    assert dac.supports_dsd is False
    assert 96000 in dac.supported_rates

    all_cards = detect_dacs(include_all=True, proc_asound=root)
    assert len(all_cards) == 2
    hda = next(d for d in all_cards if not d.is_usb)
    assert hda.card_id == "sofhdadsp"
    assert hda.vendor_id is None
    assert hda.playback_formats == []


def test_detect_dacs_missing_proc_returns_empty(tmp_path: Path) -> None:
    assert detect_dacs(proc_asound=tmp_path / "does-not-exist") == []
