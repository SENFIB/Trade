"""Resource path helper (works in source checkouts and PyInstaller bundles)."""

from __future__ import annotations

import sys
from pathlib import Path


def resource_path(*parts: str) -> Path:
    """Absolute path to a bundled resource (e.g. fonts, icons, samples)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS) / "esmairo_data"  # type: ignore[attr-defined]
    else:
        base = Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)


def font_files() -> list[Path]:
    return [
        resource_path("app", "resources", "fonts", "Vazirmatn-Regular.ttf"),
        resource_path("app", "resources", "fonts", "Vazirmatn-Medium.ttf"),
        resource_path("app", "resources", "fonts", "Vazirmatn-Bold.ttf"),
    ]


def icon_file() -> Path:
    return resource_path("app", "resources", "icons", "esmairo-trade.png")


def sample_csv(name: str) -> Path:
    return resource_path("data_samples", name)
