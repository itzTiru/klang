"""Smoke tests. Every stage gate should at least pass these."""

from __future__ import annotations

import klang
from klang.core.detect import detect_dacs


def test_version_is_string() -> None:
    assert isinstance(klang.__version__, str)
    assert klang.__version__.count(".") >= 2


def test_detect_returns_list() -> None:
    result = detect_dacs()
    assert isinstance(result, list)
