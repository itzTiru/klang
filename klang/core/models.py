"""Dataclasses for DACs, capabilities, and profiles."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AltsetFormat(BaseModel):
    """One ALSA altset format entry (e.g. S24_3LE at 192 kHz)."""

    format: str
    bits: int
    channels: int
    rates: list[int] = Field(default_factory=list)
    dsd: bool = False


class Dac(BaseModel):
    """A detected playback-capable sound card."""

    card_index: int
    card_id: str
    name: str
    long_name: str
    is_usb: bool
    vendor_id: str | None = None
    product_id: str | None = None
    playback_formats: list[AltsetFormat] = Field(default_factory=list)

    @property
    def max_rate(self) -> int:
        return max((r for f in self.playback_formats for r in f.rates), default=0)

    @property
    def max_bits(self) -> int:
        return max((f.bits for f in self.playback_formats), default=0)

    @property
    def supports_dsd(self) -> bool:
        return any(f.dsd for f in self.playback_formats)

    @property
    def supported_rates(self) -> list[int]:
        rates: set[int] = set()
        for f in self.playback_formats:
            rates.update(f.rates)
        return sorted(rates)
