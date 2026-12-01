"""Het eigen icoon. Home Assistant (vanaf 2026.3) toont het uit de map brand."""

from __future__ import annotations

import struct
from pathlib import Path

BRAND = Path(__file__).parents[1] / "custom_components" / "zendure_lokaal" / "brand"


def afmeting(png: Path) -> tuple[int, int]:
    data = png.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", png
    breedte, hoogte = struct.unpack(">II", data[16:24])
    return breedte, hoogte


def test_icoon_in_de_juiste_maten() -> None:
    assert afmeting(BRAND / "icon.png") == (256, 256)
    assert afmeting(BRAND / "icon@2x.png") == (512, 512)
