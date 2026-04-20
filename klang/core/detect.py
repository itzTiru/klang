"""DAC detection. Parses /proc/asound/ to discover playback capabilities."""

from __future__ import annotations

from .models import Dac


def detect_dacs(include_all: bool = False) -> list[Dac]:
    """Detect playback-capable sound cards. Stub; real parsing lands in Stage 1."""
    _ = include_all
    return []
