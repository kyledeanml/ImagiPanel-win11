#!/usr/bin/env python3
"""
ImagiPanel - Native Windows 11 Integration Helpers
Provides Win32 DWM dark title bar & Mica/caption theming, Taskbar AppUserModelID,
Windows reserved device / named-pipe path protection, Explorer reveal, and
multi-resolution Windows .ico generation from imagipanel.svg.
"""

import ctypes
import os
import re
import shutil
import subprocess
import sys
from typing import Optional

APP_USER_MODEL_ID = "KyleDean.ImagiPanel.Win11"

# Windows reserved DOS device names (invalid/blocking as regular files with or without extension)
_WIN_RESERVED_DEVICE_RE = re.compile(
    r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?$",
    re.IGNORECASE,
)

# DWMWA constants (Windows 10 1903+ and Windows 11 22000+)
_DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1 = 19
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_BORDER_COLOR = 34
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36


def _hex_to_colorref(hex_color: str) -> int:
    """Convert '#RRGGBB' to Win32 COLORREF (0x00BBGGRR)."""
    h = hex_color.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"Expected 6-digit hex color, got: {hex_color!r}")
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


def set_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """Register explicit Windows 11 AppUserModelID for proper taskbar grouping and icon."""
    if sys.platform != "win32":
        return False
    try:
        hr = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(str(app_id))
        return hr == 0
    except Exception:
        return False


def apply_win11_dark_titlebar(
    hwnd: int,
    caption_hex: str = "#0b0f19",
    border_hex: str = "#163a54",
    text_hex: str = "#ffffff",
) -> bool:
    """
    Apply native Windows 11 dark titlebar, rounded corners, custom dark-slate caption color,
    subtle cyan-tinted border, and white title text via DwmSetWindowAttribute.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        dwmapi = ctypes.windll.dwmapi
        hwnd_c = ctypes.c_void_p(int(hwnd))

        dark_val = ctypes.c_int(1)
        res = dwmapi.DwmSetWindowAttribute(
            hwnd_c,
            ctypes.c_uint(_DWMWA_USE_IMMERSIVE_DARK_MODE),
            ctypes.byref(dark_val),
            ctypes.sizeof(dark_val),
        )
        if res != 0:
            dwmapi.DwmSetWindowAttribute(
                hwnd_c,
                ctypes.c_uint(_DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1),
                ctypes.byref(dark_val),
                ctypes.sizeof(dark_val),
            )

        # Windows 11 build 22000+ caption, text, and border colors
        caption_cr = ctypes.c_uint32(_hex_to_colorref(caption_hex))
        dwmapi.DwmSetWindowAttribute(
            hwnd_c,
            ctypes.c_uint(_DWMWA_CAPTION_COLOR),
            ctypes.byref(caption_cr),
            ctypes.sizeof(caption_cr),
        )

        text_cr = ctypes.c_uint32(_hex_to_colorref(text_hex))
        dwmapi.DwmSetWindowAttribute(
            hwnd_c,
            ctypes.c_uint(_DWMWA_TEXT_COLOR),
            ctypes.byref(text_cr),
            ctypes.sizeof(text_cr),
        )

        border_cr = ctypes.c_uint32(_hex_to_colorref(border_hex))
        dwmapi.DwmSetWindowAttribute(
            hwnd_c,
            ctypes.c_uint(_DWMWA_BORDER_COLOR),
            ctypes.byref(border_cr),
            ctypes.sizeof(border_cr),
        )

        # Default rounded Windows 11 corners (DWMWCP_DEFAULT = 0, DWMWCP_ROUND = 2)
        corner_pref = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(
            hwnd_c,
            ctypes.c_uint(_DWMWA_WINDOW_CORNER_PREFERENCE),
            ctypes.byref(corner_pref),
            ctypes.sizeof(corner_pref),
        )
        return True
    except Exception:
        return False


def is_windows_device_or_pipe_path(file_path: str) -> bool:
    """
    Detect Windows device namespaces (\\\\.\\..., \\\\?\\PIPE\\...) and reserved DOS
    device filenames (CON, PRN, AUX, NUL, COM1-9, LPT1-9) to prevent blocking I/O or
    writing to kernel devices.
    """
    if not file_path or not isinstance(file_path, str):
        return False
    norm = file_path.replace("/", "\\").strip()
    upper = norm.upper()
    if upper.startswith("\\\\.\\") or upper.startswith("\\\\?\\PIPE\\"):
        return True
    if "\\PIPE\\" in upper and upper.startswith("\\\\"):
        return True

    # Inspect path components (excluding drive letter like C:)
    parts = [p for p in norm.split("\\") if p]
    for idx, part in enumerate(parts):
        if idx == 0 and len(part) == 2 and part[1] == ":":
            continue
        # Strip trailing dots/spaces which Windows normalizes away when resolving DOS devices
        cleaned = part.rstrip(" .")
        if _WIN_RESERVED_DEVICE_RE.match(cleaned):
            return True
    return False


def reveal_in_explorer(file_path: str) -> bool:
    """Open Windows File Explorer and highlight file_path."""
    if not file_path or "\x00" in str(file_path):
        raise ValueError("Refusing to reveal invalid file path.")
    abs_path = os.path.abspath(file_path)
    if not os.path.exists(abs_path):
        raise FileNotFoundError(f"File not found: {abs_path}")
    if sys.platform == "win32":
        subprocess.Popen(["explorer.exe", "/select,", abs_path])
        return True
    folder = os.path.dirname(abs_path)
    subprocess.Popen(["xdg-open", folder])
    return True


def open_in_pythonpanel_or_editor(file_path: Optional[str] = None) -> str:
    """
    Launch PythonPanel (if installed) to inspect SVG/media source, otherwise fall back
    to VS Code or Notepad on Windows 11. Returns the launched tool name.
    """
    if file_path is not None:
        if "\x00" in str(file_path):
            raise ValueError("Refusing to pass file path containing null bytes.")
        abs_path = os.path.abspath(file_path)
    else:
        abs_path = None

    # 1. Try companion PythonPanel if present on PATH or standard install locations
    pp_candidates = [
        shutil.which("pythonpanel"),
        shutil.which("pythonpanel.exe"),
        shutil.which("pythonpanel.cmd"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\PythonPanel\pythonpanel.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\ImagiPanel\bin\pythonpanel.cmd"),
    ]
    for cand in pp_candidates:
        if cand and os.path.isfile(cand):
            cmd = [cand]
            if abs_path:
                cmd.extend(["--", abs_path])
            subprocess.Popen(cmd, creationflags=_detached_flags())
            return "PythonPanel"

    # 2. Fall back to VS Code or Notepad on Windows 11 when opening an actual file
    if sys.platform == "win32":
        code_bin = shutil.which("code.cmd") or shutil.which("code")
        if code_bin and abs_path:
            subprocess.Popen([code_bin, abs_path], creationflags=_detached_flags())
            return "VS Code"
        if abs_path:
            subprocess.Popen(["notepad.exe", abs_path], creationflags=_detached_flags())
            return "Notepad"

    raise FileNotFoundError(
        "PythonPanel was not found on PATH. Open an SVG file first to inspect it in Notepad or VS Code."
    )


def _detached_flags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    return 0


def generate_ico_from_svg(svg_path: str, ico_path: str) -> bool:
    """
    Render imagipanel.svg into a crisp multi-resolution Windows .ico file
    (16, 24, 32, 48, 64, 128, 256 px) using QtSvg + Pillow.
    """
    from PIL import Image
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    if not os.path.isfile(svg_path):
        raise FileNotFoundError(f"SVG source not found: {svg_path}")

    with open(svg_path, "rb") as f:
        svg_bytes = f.read()

    renderer = QSvgRenderer(QByteArray(svg_bytes))
    if not renderer.isValid():
        raise ValueError(f"Invalid SVG icon source: {svg_path}")

    sizes = [16, 24, 32, 48, 64, 128, 256]
    pil_frames = []
    for sz in sizes:
        img = QImage(sz, sz, QImage.Format.Format_RGBA8888)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter, QRectF(0, 0, sz, sz))
        painter.end()

        buf = bytes(img.constBits())
        pil_img = Image.frombytes("RGBA", (sz, sz), buf)
        pil_frames.append(pil_img)

    # Save multi-size ICO starting from largest image (256x256) with explicit sizes
    pil_frames[-1].save(
        ico_path,
        format="ICO",
        append_images=pil_frames[:-1],
        sizes=[(s, s) for s in reversed(sizes)],
    )
    return os.path.isfile(ico_path)
