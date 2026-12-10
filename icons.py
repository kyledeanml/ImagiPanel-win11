#!/usr/bin/env python3
"""
ImagiPanel - Crisp HiDPI Vector UI Icons
Renders clean inline SVG icons via QtSvg so every toolbar and video transport control
stays razor-sharp across all Windows 11 DPI scaling levels (100%–250%+).
"""

from functools import lru_cache
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_ICON_SVGS = {
    "open": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>'
    ),
    "save": (
        '<path d="M5 4h11l3 3v12a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/>'
        '<path d="M8 4v5h7V4"/>'
        '<rect x="8" y="13" width="8" height="7" rx="1"/>'
    ),
    "prev": '<polyline points="15 5 8 12 15 19"/>',
    "next": '<polyline points="9 5 16 12 9 19"/>',
    "rotate_ccw": (
        '<path d="M7.5 8H4V4.5"/>'
        '<path d="M4.6 8A8 8 0 1 1 6 17.6"/>'
    ),
    "rotate_cw": (
        '<path d="M16.5 8H20V4.5"/>'
        '<path d="M19.4 8A8 8 0 1 0 18 17.6"/>'
    ),
    "flip_h": (
        '<line x1="12" y1="4" x2="12" y2="20" stroke-dasharray="2 2"/>'
        '<polygon points="9,7 4,12 9,17"/>'
        '<polygon points="15,7 20,12 15,17"/>'
    ),
    "flip_v": (
        '<line x1="4" y1="12" x2="20" y2="12" stroke-dasharray="2 2"/>'
        '<polygon points="7,9 12,4 17,9"/>'
        '<polygon points="7,15 12,20 17,15"/>'
    ),
    "crop": (
        '<path d="M7 3v13a1 1 0 0 0 1 1h13"/>'
        '<path d="M3 7h13a1 1 0 0 1 1 1v13"/>'
    ),
    "undo": (
        '<polyline points="8 6 4 10 8 14"/>'
        '<path d="M4 10h10a5 5 0 1 1 0 10H10"/>'
    ),
    "zoom_in": (
        '<circle cx="10.5" cy="10.5" r="6.5"/>'
        '<line x1="15.5" y1="15.5" x2="20.5" y2="20.5"/>'
        '<line x1="10.5" y1="7.5" x2="10.5" y2="13.5"/>'
        '<line x1="7.5" y1="10.5" x2="13.5" y2="10.5"/>'
    ),
    "zoom_out": (
        '<circle cx="10.5" cy="10.5" r="6.5"/>'
        '<line x1="15.5" y1="15.5" x2="20.5" y2="20.5"/>'
        '<line x1="7.5" y1="10.5" x2="13.5" y2="10.5"/>'
    ),
    "menu": (
        '<line x1="4" y1="7" x2="20" y2="7"/>'
        '<line x1="4" y1="12" x2="20" y2="12"/>'
        '<line x1="4" y1="17" x2="20" y2="17"/>'
    ),
    "play": '<polygon points="7,5 19,12 7,19" fill="currentColor"/>',
    "pause": (
        '<rect x="6" y="5" width="4" height="14" rx="1" fill="currentColor"/>'
        '<rect x="14" y="5" width="4" height="14" rx="1" fill="currentColor"/>'
    ),
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5" fill="currentColor"/>',
    "seek_back": (
        '<polygon points="11,6 4,12 11,18" fill="currentColor"/>'
        '<polygon points="19,6 12,12 19,18" fill="currentColor"/>'
    ),
    "seek_fwd": (
        '<polygon points="5,6 12,12 5,18" fill="currentColor"/>'
        '<polygon points="13,6 20,12 13,18" fill="currentColor"/>'
    ),
    "volume": (
        '<polygon points="4,9 8,9 13,5 13,19 8,15 4,15" fill="currentColor"/>'
        '<path d="M16.5 8.5a5 5 0 0 1 0 7"/>'
        '<path d="M19 6a8.5 8.5 0 0 1 0 12"/>'
    ),
    "mute": (
        '<polygon points="4,9 8,9 13,5 13,19 8,15 4,15" fill="currentColor"/>'
        '<line x1="16.5" y1="9" x2="21" y2="15"/>'
        '<line x1="21" y1="9" x2="16.5" y2="15"/>'
    ),
    "close": (
        '<line x1="6" y1="6" x2="18" y2="18"/>'
        '<line x1="18" y1="6" x2="6" y2="18"/>'
    ),
}


@lru_cache(maxsize=128)
def make_svg_icon(name: str, color: str = "#e2e8f0", size: int = 18) -> QIcon:
    """Create a cached HiDPI QIcon rendered from an inline SVG glyph."""
    body = _ICON_SVGS.get(name, "")
    if not body:
        return QIcon()

    svg_doc = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'width="{size}" height="{size}" fill="none" stroke="{color}" '
        f'color="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg_doc.encode("utf-8")))
    icon = QIcon()
    for scale in (1, 2):
        px = size * scale
        pm = QPixmap(px, px)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(painter, QRectF(0, 0, px, px))
        painter.end()
        pm.setDevicePixelRatio(float(scale))
        icon.addPixmap(pm)
    return icon
