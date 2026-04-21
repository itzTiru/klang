"""DAC detection. Parses /proc/asound/ to discover playback capabilities."""

from __future__ import annotations

import re
from pathlib import Path

from .models import AltsetFormat, Dac

_CARD_HEADER_RE = re.compile(r"^\s*(\d+)\s+\[([^\]]+?)\s*\]:\s*(\S+)\s*-\s*(.*)$")
_USBID_RE = re.compile(r"^([0-9a-fA-F]{4}):([0-9a-fA-F]{4})")


def detect_dacs(
    include_all: bool = False,
    proc_asound: Path | str = "/proc/asound",
) -> list[Dac]:
    """Detect playback-capable sound cards.

    By default returns only USB DACs. Pass include_all=True to also include
    built-in HDA, HDMI, and other non-USB playback devices.
    """
    root = Path(proc_asound)
    cards_file = root / "cards"
    if not cards_file.exists():
        return []

    dacs: list[Dac] = []
    for entry in _parse_cards(cards_file.read_text()):
        card_dir = root / f"card{entry.index}"
        is_usb = (card_dir / "usbid").exists()
        if not is_usb and not include_all:
            continue

        vendor_id, product_id = None, None
        if is_usb:
            vendor_id, product_id = _parse_usbid((card_dir / "usbid").read_text())

        playback_formats: list[AltsetFormat] = []
        stream_file = card_dir / "stream0"
        if stream_file.exists():
            playback_formats = _parse_stream_playback(stream_file.read_text())

        dacs.append(
            Dac(
                card_index=entry.index,
                card_id=entry.card_id,
                name=entry.name,
                long_name=entry.long_name,
                is_usb=is_usb,
                vendor_id=vendor_id,
                product_id=product_id,
                playback_formats=playback_formats,
            )
        )
    return dacs


class _CardEntry:
    __slots__ = ("card_id", "driver", "index", "long_name", "name")

    def __init__(self, index: int, card_id: str, driver: str, name: str, long_name: str) -> None:
        self.index = index
        self.card_id = card_id
        self.driver = driver
        self.name = name
        self.long_name = long_name


def _parse_cards(text: str) -> list[_CardEntry]:
    """Parse /proc/asound/cards. Each card is two lines: header + long_name."""
    entries: list[_CardEntry] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = _CARD_HEADER_RE.match(lines[i])
        if not m:
            i += 1
            continue
        index = int(m.group(1))
        card_id = m.group(2)
        driver = m.group(3)
        name = m.group(4).strip()
        long_name = lines[i + 1].strip() if i + 1 < len(lines) else ""
        entries.append(_CardEntry(index, card_id, driver, name, long_name))
        i += 2
    return entries


def _parse_usbid(text: str) -> tuple[str | None, str | None]:
    m = _USBID_RE.match(text.strip())
    if not m:
        return None, None
    return m.group(1).lower(), m.group(2).lower()


def _parse_stream_playback(text: str) -> list[AltsetFormat]:
    """Parse the Playback section of /proc/asound/cardN/stream0."""
    playback = _extract_section(text, "Playback:")
    if not playback:
        return []
    return _parse_altsets(playback)


def _extract_section(text: str, header: str) -> str:
    """Return lines between `header` and the next top-level section (or EOF)."""
    lines = text.splitlines()
    out: list[str] = []
    in_section = False
    for line in lines:
        stripped = line.rstrip()
        if stripped == header:
            in_section = True
            continue
        if in_section:
            # A new top-level section starts with a non-indented line ending in ':'
            if stripped and not line.startswith((" ", "\t")) and stripped.endswith(":"):
                break
            out.append(line)
    return "\n".join(out)


def _parse_altsets(text: str) -> list[AltsetFormat]:
    """Parse zero or more `Altset N` blocks into AltsetFormat entries."""
    formats: list[AltsetFormat] = []
    current: dict[str, object] | None = None

    def flush() -> None:
        if current is None:
            return
        fmt = current.get("format")
        if not fmt:
            return
        formats.append(
            AltsetFormat(
                format=str(fmt),
                bits=int(current.get("bits", 0) or 0),
                channels=int(current.get("channels", 0) or 0),
                rates=list(current.get("rates") or []),
                dsd=str(fmt).upper().startswith("DSD"),
            )
        )

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("Altset"):
            flush()
            current = {}
            continue
        if current is None:
            continue
        if line.startswith("Format:"):
            current["format"] = line.split(":", 1)[1].strip()
        elif line.startswith("Channels:"):
            current["channels"] = _safe_int(line.split(":", 1)[1])
        elif line.startswith("Bits:"):
            current["bits"] = _safe_int(line.split(":", 1)[1])
        elif line.startswith("Rates:"):
            current["rates"] = _parse_rates(line.split(":", 1)[1])
    flush()
    return formats


def _parse_rates(text: str) -> list[int]:
    rates: list[int] = []
    for token in text.replace(",", " ").split():
        try:
            rates.append(int(token))
        except ValueError:
            continue
    return rates


def _safe_int(text: str) -> int:
    try:
        return int(text.strip())
    except ValueError:
        return 0
