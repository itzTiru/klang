"""Tests for WirePlumber config rendering."""

from __future__ import annotations

from pathlib import Path

import pytest

from klang.core.models import AltsetFormat, Dac
from klang.core.pipewire import (
    NoPlaybackFormatError,
    collect_graph_rates,
    config_path,
    graph_config_path,
    pick_best_format,
    render_config,
    render_graph_config,
)


def _dac(formats: list[AltsetFormat], *, card_id: str = "Audio", name: str = "Test DAC") -> Dac:
    return Dac(
        card_index=1,
        card_id=card_id,
        name=name,
        long_name="Test DAC long name",
        is_usb=True,
        vendor_id="0b05",
        product_id="6213",
        playback_formats=formats,
    )


def test_pick_best_format_prefers_highest_bits() -> None:
    dac = _dac(
        [
            AltsetFormat(format="S16_LE", bits=16, channels=2, rates=[44100, 48000]),
            AltsetFormat(
                format="S24_3LE",
                bits=24,
                channels=2,
                rates=[44100, 48000, 88200, 96000, 176400, 192000],
            ),
        ]
    )
    best = pick_best_format(dac)
    assert best.format == "S24_3LE"
    assert 192000 in best.rates


def test_pick_best_format_skips_dsd() -> None:
    dac = _dac(
        [
            AltsetFormat(format="S32_LE", bits=32, channels=2, rates=[44100, 48000, 384000]),
            AltsetFormat(
                format="DSD_U32_LE", bits=32, channels=2, rates=[352800, 705600], dsd=True
            ),
        ]
    )
    best = pick_best_format(dac)
    assert best.format == "S32_LE"


def test_pick_best_format_no_pcm_raises() -> None:
    dac = _dac([AltsetFormat(format="DSD_U32_LE", bits=32, channels=2, rates=[352800], dsd=True)])
    with pytest.raises(NoPlaybackFormatError):
        pick_best_format(dac)


def test_pick_best_format_dsd_selects_highest_dsd() -> None:
    dac = _dac(
        [
            AltsetFormat(format="S32_LE", bits=32, channels=2, rates=[44100, 48000]),
            AltsetFormat(format="DSD_U16_LE", bits=16, channels=2, rates=[2822400], dsd=True),
            AltsetFormat(
                format="DSD_U32_LE", bits=32, channels=2, rates=[352800, 705600], dsd=True
            ),
        ]
    )
    best = pick_best_format(dac, dsd=True)
    assert best.format == "DSD_U32_LE"
    assert best.dsd is True


def test_pick_best_format_dsd_no_dsd_altsets_raises() -> None:
    dac = _dac([AltsetFormat(format="S16_LE", bits=16, channels=2, rates=[48000])])
    with pytest.raises(NoPlaybackFormatError):
        pick_best_format(dac, dsd=True)


def test_render_config_dsd_path() -> None:
    dac = _dac(
        [
            AltsetFormat(format="S32_LE", bits=32, channels=2, rates=[44100, 192000]),
            AltsetFormat(
                format="DSD_U32_LE", bits=32, channels=2, rates=[352800, 705600], dsd=True
            ),
        ]
    )
    cfg = render_config(dac, dsd=True)
    assert 'audio.format = "DSD_U32_LE"' in cfg
    assert "audio.allowed-rates = [ 352800 705600 ]" in cfg
    assert "DSD (DoP)" in cfg


def test_config_path_dsd_variant_differs(tmp_path: Path) -> None:
    dac = _dac([AltsetFormat(format="S16_LE", bits=16, channels=2, rates=[48000])])
    pcm = config_path(dac, home=tmp_path)
    dsd = config_path(dac, home=tmp_path, dsd=True)
    assert pcm != dsd
    assert dsd.name.endswith("-dsd.conf")


def test_render_config_contains_match_and_props() -> None:
    dac = _dac(
        [
            AltsetFormat(format="S16_LE", bits=16, channels=2, rates=[44100, 48000]),
            AltsetFormat(
                format="S24_3LE",
                bits=24,
                channels=2,
                rates=[44100, 48000, 88200, 96000, 176400, 192000],
            ),
        ],
        name="C-Media(R) Audio",
    )
    cfg = render_config(dac)
    assert 'alsa.card_name = "C-Media(R) Audio"' in cfg
    assert 'audio.format = "S24_3LE"' in cfg
    assert "audio.allowed-rates = [ 44100 48000 88200 96000 176400 192000 ]" in cfg
    assert "session.suspend-timeout-seconds = 0" in cfg
    # audio.rate is intentionally omitted (pinning it breaks rate-switching)
    assert "\n        audio.rate = " not in cfg


def test_render_config_escapes_quotes_in_name() -> None:
    dac = _dac(
        [AltsetFormat(format="S16_LE", bits=16, channels=2, rates=[48000])],
        name='Weird "Quoted" DAC',
    )
    cfg = render_config(dac)
    assert r'"Weird \"Quoted\" DAC"' in cfg


def test_config_path_user(tmp_path: Path) -> None:
    dac = _dac([AltsetFormat(format="S16_LE", bits=16, channels=2, rates=[48000])])
    path = config_path(dac, home=tmp_path)
    assert path == tmp_path / ".config/wireplumber/wireplumber.conf.d/50-klang-Audio.conf"


def test_collect_graph_rates_union_and_defaults() -> None:
    ka11 = _dac(
        [
            AltsetFormat(
                format="S32_LE",
                bits=32,
                channels=2,
                rates=[44100, 48000, 88200, 96000, 176400, 192000, 352800, 384000],
            ),
        ],
        card_id="KA11",
    )
    cmedia = _dac(
        [AltsetFormat(format="S16_LE", bits=16, channels=2, rates=[44100, 48000])],
        card_id="Audio",
    )
    rates = collect_graph_rates([ka11, cmedia])
    # Union + PipeWire defaults, sorted.
    assert 352800 in rates
    assert 384000 in rates
    assert rates == sorted(rates)
    # Defaults always present even if the DACs don't list them.
    assert 96000 in rates
    assert 176400 in rates


def test_collect_graph_rates_ignores_dsd() -> None:
    dac = _dac(
        [
            AltsetFormat(format="S32_LE", bits=32, channels=2, rates=[44100, 48000]),
            AltsetFormat(format="DSD_U32_LE", bits=32, channels=2, rates=[2822400], dsd=True),
        ]
    )
    rates = collect_graph_rates([dac])
    assert 2822400 not in rates


def test_render_graph_config_contains_rates() -> None:
    out = render_graph_config([44100, 48000, 384000])
    assert "default.clock.allowed-rates = [ 44100 48000 384000 ]" in out
    assert out.startswith("# Generated by klang")


def test_render_graph_config_empty_raises() -> None:
    with pytest.raises(ValueError):
        render_graph_config([])


def test_graph_config_path_user(tmp_path: Path) -> None:
    p = graph_config_path(home=tmp_path)
    assert p == tmp_path / ".config/pipewire/pipewire.conf.d/50-klang-rates.conf"


def test_graph_config_path_system() -> None:
    p = graph_config_path(system=True)
    assert p == Path("/etc/pipewire/pipewire.conf.d/50-klang-rates.conf")


def test_config_path_system() -> None:
    dac = _dac(
        [AltsetFormat(format="S16_LE", bits=16, channels=2, rates=[48000])],
        card_id="My Card!",
    )
    path = config_path(dac, system=True)
    # card_id slugged: "My Card!" -> "My-Card"
    assert path == Path("/etc/wireplumber/wireplumber.conf.d/50-klang-My-Card.conf")
