#!/usr/bin/env python3
"""
ImagiPanel - Image, Vector, & Video Metadata and Folder Gallery Tools (Windows 11 Port)
Provides directory sibling discovery across images, vectors, and videos,
human-readable file metrics, Windows device/pipe path hardening, bounded SVG/SVGZ
inspection, and Qt6 / Pillow + pillow-heif format detection without full pixel decoding.
"""

import gzip
import math
import os
import re
import stat
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

from PIL import Image
from PySide6.QtGui import QImage, QImageReader, QPixmap

from win11_integration import is_windows_device_or_pipe_path

# Register HEIC/HEIF/AVIF support via pillow-heif when installed
try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    if hasattr(pillow_heif, "register_avif_opener"):
        try:
            pillow_heif.register_avif_opener()
        except Exception:
            pass
except Exception:
    pass


_SVG_NUM_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt|pc|mm|cm|in)?\s*$", re.IGNORECASE)
_SVG_UNIT_FACTORS = {
    "": 1.0,
    "px": 1.0,
    "pt": 96.0 / 72.0,
    "pc": 16.0,
    "in": 96.0,
    "cm": 96.0 / 2.54,
    "mm": 96.0 / 25.4,
}


def _parse_svg_length(raw: Optional[str]) -> Optional[float]:
    if not raw or "%" in raw:
        return None
    m = _SVG_NUM_RE.match(raw)
    if not m:
        return None
    val = float(m.group(1))
    unit = (m.group(2) or "").lower()
    return val * _SVG_UNIT_FACTORS.get(unit, 1.0)


@dataclass
class MediaMetadata:
    """Represents metadata for a loaded image, vector, or video file."""

    file_path: str
    filename: str
    format_name: str
    mime_type: str
    width: int
    height: int
    file_size_bytes: int
    has_alpha: bool
    bits_per_sample: int
    is_animated: bool
    is_vector: bool
    is_video: bool
    duration_sec: float
    modified_str: str

    @property
    def file_size_human(self) -> str:
        size = float(self.file_size_bytes)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024.0 or unit == "GB":
                return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
            size /= 1024.0
        return f"{int(self.file_size_bytes)} B"

    @property
    def aspect_ratio_str(self) -> str:
        if self.width <= 0 or self.height <= 0:
            return "N/A"
        g = math.gcd(self.width, self.height)
        rw, rh = self.width // g, self.height // g
        if rw > 64 or rh > 64:
            return f"{self.width / self.height:.2f}:1"
        return f"{rw}:{rh}"

    @property
    def duration_human(self) -> str:
        if self.duration_sec <= 0:
            return "00:00"
        total = int(round(self.duration_sec))
        hrs = total // 3600
        mins = (total % 3600) // 60
        secs = total % 60
        if hrs > 0:
            return f"{hrs:02d}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"


class MediaTools:
    """Directory scanning, format detection, and metadata extraction for ImagiPanel."""

    MAX_SVG_UNCOMPRESSED_BYTES = 64 * 1024 * 1024  # 64 MB cap for SVG / SVGZ decompression

    IMAGE_EXTENSIONS = {
        ".svg", ".svgz",
        ".png",
        ".jpg", ".jpeg", ".jpe", ".jfif",
        ".gif",
        ".webp",
        ".bmp",
        ".tif", ".tiff",
        ".ico", ".cur",
        ".pbm", ".pgm", ".ppm", ".pnm",
        ".xpm", ".xbm",
        ".avif", ".heic", ".heif",
        ".tga", ".icns",
    }

    VIDEO_EXTENSIONS = {
        ".mp4", ".m4v",
        ".mkv", ".webm",
        ".avi", ".mov", ".qt",
        ".flv", ".wmv", ".asf",
        ".mpg", ".mpeg", ".mpe",
        ".ogv", ".ogg",
        ".ts", ".m2ts", ".mts",
        ".3gp", ".3g2", ".vob",
    }

    VECTOR_EXTENSIONS = {".svg", ".svgz"}

    SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS

    IMAGE_MIMES = {
        ".svg": "image/svg+xml",
        ".svgz": "image/svg+xml-compressed",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".jpe": "image/jpeg",
        ".jfif": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
        ".ico": "image/x-icon",
        ".cur": "image/x-win-bitmap",
        ".pbm": "image/x-portable-bitmap",
        ".pgm": "image/x-portable-graymap",
        ".ppm": "image/x-portable-pixmap",
        ".pnm": "image/x-portable-anymap",
        ".xpm": "image/x-xpixmap",
        ".xbm": "image/x-xbitmap",
        ".avif": "image/avif",
        ".heic": "image/heic",
        ".heif": "image/heif",
        ".tga": "image/x-tga",
        ".icns": "image/x-icns",
    }

    VIDEO_MIMES = {
        ".mp4": "video/mp4",
        ".m4v": "video/x-m4v",
        ".mkv": "video/x-matroska",
        ".webm": "video/webm",
        ".avi": "video/x-msvideo",
        ".mov": "video/quicktime",
        ".qt": "video/quicktime",
        ".flv": "video/x-flv",
        ".wmv": "video/x-ms-wmv",
        ".asf": "video/x-ms-asf",
        ".mpg": "video/mpeg",
        ".mpeg": "video/mpeg",
        ".mpe": "video/mpeg",
        ".ogv": "video/ogg",
        ".ogg": "video/ogg",
        ".ts": "video/mp2t",
        ".m2ts": "video/mp2t",
        ".mts": "video/mp2t",
        ".3gp": "video/3gpp",
        ".3g2": "video/3gpp2",
        ".vob": "video/mpeg",
    }

    @classmethod
    def is_supported_media(cls, file_path: str) -> bool:
        if not file_path:
            return False
        ext = os.path.splitext(file_path)[1].lower()
        return ext in cls.SUPPORTED_EXTENSIONS

    @classmethod
    def is_video_file(cls, file_path: Optional[str]) -> bool:
        if not file_path:
            return False
        ext = os.path.splitext(file_path)[1].lower()
        return ext in cls.VIDEO_EXTENSIONS

    @classmethod
    def is_vector_file(cls, file_path: Optional[str]) -> bool:
        if not file_path:
            return False
        ext = os.path.splitext(file_path)[1].lower()
        return ext in cls.VECTOR_EXTENSIONS

    @classmethod
    def verify_regular_media_file(
        cls,
        file_path: str,
        max_bytes: Optional[int] = None,
    ) -> str:
        """
        Validate that file_path is a regular file (not a directory, Windows device/named pipe,
        FIFO, socket, or device node) and optionally within max_bytes.
        Returns normalized absolute path.
        """
        if not file_path or not isinstance(file_path, str):
            raise ValueError("Invalid or empty media file path.")
        if "\x00" in file_path:
            raise ValueError("Null byte in media file path.")
        if is_windows_device_or_pipe_path(file_path):
            raise ValueError(f"Refusing to open Windows device or named pipe path: {file_path}")

        abs_path = os.path.abspath(file_path)
        st = os.stat(abs_path)
        if stat.S_ISDIR(st.st_mode):
            raise IsADirectoryError(f"Expected a media file, got a directory: {abs_path}")
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Refusing to open non-regular file (FIFO/device/socket): {abs_path}")
        if max_bytes is not None and st.st_size > max_bytes:
            raise ValueError(
                f"File size ({st.st_size:,} bytes) exceeds safety limit ({max_bytes:,} bytes)."
            )
        return abs_path

    @classmethod
    def list_directory_media(cls, file_path: str) -> List[str]:
        """Return sorted list of supported image & video file paths in the same directory."""
        if not file_path or "\x00" in str(file_path):
            return []
        if is_windows_device_or_pipe_path(str(file_path)):
            return []
        abs_path = os.path.abspath(file_path)
        folder = os.path.dirname(abs_path) if os.path.isfile(abs_path) else abs_path
        if not os.path.isdir(folder):
            return [abs_path] if os.path.isfile(abs_path) else []

        results = []
        try:
            for entry in os.scandir(folder):
                try:
                    if is_windows_device_or_pipe_path(entry.name):
                        continue
                    if entry.is_file() and cls.is_supported_media(entry.name):
                        st = entry.stat()
                        if stat.S_ISREG(st.st_mode):
                            results.append(os.path.abspath(entry.path))
                except OSError:
                    continue
        except OSError:
            pass
        results.sort(key=lambda p: os.path.basename(p).lower())
        return results

    @classmethod
    def read_svg_bytes(cls, file_path: str, max_bytes: Optional[int] = None) -> bytes:
        """Read raw SVG XML bytes from .svg or gzip-compressed .svgz with size limits."""
        cap = max_bytes if max_bytes is not None else cls.MAX_SVG_UNCOMPRESSED_BYTES
        abs_path = cls.verify_regular_media_file(file_path, max_bytes=cap)
        with open(abs_path, "rb") as raw:
            magic = raw.read(2)
            raw.seek(0)
            if magic == b"\x1f\x8b" or abs_path.lower().endswith(".svgz"):
                with gzip.GzipFile(fileobj=raw, mode="rb") as gz:
                    data = gz.read(cap + 1)
            else:
                data = raw.read(cap + 1)
        if len(data) > cap:
            raise ValueError(f"SVG content exceeds safety limit ({cap:,} bytes).")
        return data

    @classmethod
    def get_svg_intrinsic_size(cls, svg_bytes: bytes) -> Tuple[int, int]:
        """Extract intrinsic pixel width/height from SVG root attributes or viewBox."""
        try:
            root = ET.fromstring(svg_bytes)
            w = _parse_svg_length(root.attrib.get("width"))
            h = _parse_svg_length(root.attrib.get("height"))
            vb = root.attrib.get("viewBox") or root.attrib.get("viewbox")
            vb_w = vb_h = None
            if vb:
                parts = [p for p in re.split(r"[\s,]+", vb.strip()) if p]
                if len(parts) == 4:
                    vb_w = float(parts[2])
                    vb_h = float(parts[3])
            if w and h and w > 0 and h > 0:
                return max(1, int(round(w))), max(1, int(round(h)))
            if vb_w and vb_h and vb_w > 0 and vb_h > 0:
                if w and w > 0:
                    return max(1, int(round(w))), max(1, int(round(w * (vb_h / vb_w))))
                if h and h > 0:
                    return max(1, int(round(h * (vb_w / vb_h)))), max(1, int(round(h)))
                return max(1, int(round(vb_w))), max(1, int(round(vb_h)))
        except Exception:
            pass
        return 0, 0

    @classmethod
    def probe_image_header(cls, abs_path: str) -> Tuple[str, str, int, int, bool, int]:
        """
        Inspect image format, MIME type, width, height, alpha, and bit depth from header
        without decoding the full pixel payload (safe against decompression bombs).
        """
        ext = os.path.splitext(abs_path)[1].lower()
        default_fmt = ext.lstrip(".").upper() or "IMAGE"
        default_mime = cls.IMAGE_MIMES.get(ext, f"image/{default_fmt.lower()}")
        default_alpha = ext in (".png", ".svg", ".svgz", ".webp", ".gif", ".ico", ".cur", ".tga", ".icns")

        if ext in cls.VECTOR_EXTENSIONS:
            try:
                svg_bytes = cls.read_svg_bytes(abs_path)
                w, h = cls.get_svg_intrinsic_size(svg_bytes)
                return ("SVG", default_mime, w, h, True, 8)
            except Exception:
                return ("SVG", default_mime, 0, 0, True, 8)

        # 1. Try Qt QImageReader header probe (fast, no full decode)
        w = h = 0
        fmt_name = default_fmt
        has_alpha = default_alpha
        bps = 8
        try:
            reader = QImageReader(abs_path)
            reader.setAutoTransform(True)
            fmt_bytes = bytes(reader.format()).decode("ascii", errors="ignore").strip()
            if fmt_bytes:
                fmt_name = fmt_bytes.upper()
            qsize = reader.size()
            if qsize.isValid() and qsize.width() > 0 and qsize.height() > 0:
                w, h = qsize.width(), qsize.height()
                # Account for 90/270 EXIF orientation when reader reports transformed size
                try:
                    t = reader.transformation()
                    if int(t) & int(QImageReader.Transformation.TransformationRotate90):
                        w, h = h, w
                except Exception:
                    pass
            qfmt = reader.imageFormat()
            if qfmt != QImage.Format.Format_Invalid:
                has_alpha = QImage(1, 1, qfmt).hasAlphaChannel()
        except Exception:
            pass

        # 2. Fall back to Pillow lazy header inspection (handles HEIC/AVIF/TGA/ICNS/TIFF/etc.)
        if w <= 0 or h <= 0:
            prev_max = Image.MAX_IMAGE_PIXELS
            try:
                Image.MAX_IMAGE_PIXELS = None
                with Image.open(abs_path) as im:
                    w, h = im.size
                    if im.format:
                        fmt_name = im.format.upper()
                    has_alpha = im.mode in ("RGBA", "LA", "PA", "RGBa", "La") or ("transparency" in im.info)
                    if im.mode in ("I;16", "I;16L", "I;16B", "I;16N"):
                        bps = 16
            except Exception:
                pass
            finally:
                Image.MAX_IMAGE_PIXELS = prev_max

        mime_str = cls.IMAGE_MIMES.get(ext, f"image/{fmt_name.lower()}")
        return fmt_name, mime_str, max(0, w), max(0, h), has_alpha, bps

    @classmethod
    def inspect_media(
        cls,
        file_path: str,
        image: Optional[Any] = None,
        is_animated: bool = False,
        video_width: int = 0,
        video_height: int = 0,
        duration_sec: float = 0.0,
    ) -> MediaMetadata:
        if not file_path or not isinstance(file_path, str) or "\x00" in str(file_path):
            raise ValueError("Invalid media file path.")
        if is_windows_device_or_pipe_path(file_path):
            raise ValueError(f"Refusing to inspect Windows device or named pipe: {file_path}")

        abs_path = os.path.abspath(file_path)
        fname = os.path.basename(abs_path)
        ext = os.path.splitext(fname)[1].lower()
        is_vec = ext in cls.VECTOR_EXTENSIONS
        is_vid = ext in cls.VIDEO_EXTENSIONS

        st = None
        try:
            st = os.stat(abs_path)
            if stat.S_ISDIR(st.st_mode):
                raise IsADirectoryError(f"Cannot inspect directory as media file: {abs_path}")
            if not stat.S_ISREG(st.st_mode):
                raise ValueError(f"Refusing to inspect non-regular file: {abs_path}")
            fsize = st.st_size
            mtime_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))
        except OSError as exc:
            if isinstance(exc, IsADirectoryError):
                raise
            fsize = 0
            mtime_str = "Unknown"

        if is_vid:
            fmt_name = ext.lstrip(".").upper() or "VIDEO"
            mime_str = cls.VIDEO_MIMES.get(ext, f"video/{fmt_name.lower()}")
            return MediaMetadata(
                file_path=abs_path,
                filename=fname,
                format_name=fmt_name,
                mime_type=mime_str,
                width=max(0, video_width),
                height=max(0, video_height),
                file_size_bytes=fsize,
                has_alpha=False,
                bits_per_sample=8,
                is_animated=False,
                is_vector=False,
                is_video=True,
                duration_sec=max(0.0, duration_sec),
                modified_str=mtime_str,
            )

        if st is not None:
            fmt_name, mime_str, w, h, has_alpha, bps = cls.probe_image_header(abs_path)
        else:
            fmt_name = ext.lstrip(".").upper() or "IMAGE"
            mime_str = cls.IMAGE_MIMES.get(ext, f"image/{fmt_name.lower()}")
            w, h = 0, 0
            has_alpha = ext in (".png", ".svg", ".svgz", ".webp", ".gif", ".ico")
            bps = 8

        if image is not None:
            if isinstance(image, QImage) and not image.isNull():
                w = image.width() if w <= 0 else w
                h = image.height() if h <= 0 else h
                has_alpha = image.hasAlphaChannel()
                bps = 16 if image.depth() >= 64 else 8
            elif isinstance(image, QPixmap) and not image.isNull():
                w = image.width() if w <= 0 else w
                h = image.height() if h <= 0 else h
                has_alpha = image.hasAlpha()
                bps = 8

        return MediaMetadata(
            file_path=abs_path,
            filename=fname,
            format_name=fmt_name,
            mime_type=mime_str,
            width=max(0, w),
            height=max(0, h),
            file_size_bytes=fsize,
            has_alpha=has_alpha,
            bits_per_sample=bps,
            is_animated=is_animated,
            is_vector=is_vec,
            is_video=False,
            duration_sec=0.0,
            modified_str=mtime_str,
        )
