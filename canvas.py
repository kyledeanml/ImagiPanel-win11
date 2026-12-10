#!/usr/bin/env python3
"""
ImagiPanel - High-DPI Qt6 Image, Vector, & Native Video Canvas Component (Windows 11 Port)
Provides smooth Retina zooming (10% to 800%), Ctrl + Mouse Wheel zoom,
click-and-drag panning, animated GIF / WebP playback, true SVG vector re-rasterization,
native Qt6 FFmpeg/Media Foundation video playback (MP4, MKV, WebM, AVI, MOV, FLV, WMV,
MPEG, OGV) with timeline scrubbing, volume/mute, loop & playback speed controls,
interactive neon cropping with multi-step undo, and the translucent yoga-pad watermark.
"""

import math
import os
import stat
import tempfile
from typing import Optional, Tuple

from PIL import Image, ImageOps
from PySide6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QPoint, QRect, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QImage,
    QImageReader,
    QMovie,
    QPainter,
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

from icons import make_svg_icon
from image_tools import MediaMetadata, MediaTools
from win11_integration import is_windows_device_or_pipe_path

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget

    HAS_MULTIMEDIA = True
except Exception:
    HAS_MULTIMEDIA = False
    QAudioOutput = None
    QMediaMetaData = None
    QMediaPlayer = None
    QVideoWidget = None


def _pil_to_qimage(pil_img: Image.Image) -> QImage:
    """Safely convert a Pillow Image into an owned QImage copy."""
    if pil_img.mode in ("RGBA", "LA", "PA", "RGBa", "La") or ("transparency" in pil_img.info):
        rgba = pil_img.convert("RGBA")
        data = rgba.tobytes("raw", "RGBA")
        qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888)
        return qimg.copy()
    rgb = pil_img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return qimg.copy()


def _qimage_to_pil(qimg: QImage) -> Image.Image:
    """Convert a QImage into a Pillow RGBA/RGB Image."""
    if qimg.hasAlphaChannel():
        conv = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
        ptr = bytes(conv.constBits())
        return Image.frombytes("RGBA", (conv.width(), conv.height()), ptr, "raw", "RGBA", conv.bytesPerLine())
    conv = qimg.convertToFormat(QImage.Format.Format_RGB888)
    ptr = bytes(conv.constBits())
    return Image.frombytes("RGB", (conv.width(), conv.height()), ptr, "raw", "RGB", conv.bytesPerLine())


class _ClickSeekSlider(QSlider):
    """Horizontal slider that supports instant click-to-seek anywhere along the groove."""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            groove = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, self
            )
            handle = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, self
            )
            if groove.width() > 0:
                span = max(1, groove.width() - handle.width())
                pos = event.position().x() - groove.x() - (handle.width() / 2.0)
                ratio = max(0.0, min(1.0, pos / float(span)))
                val = int(round(self.minimum() + ratio * (self.maximum() - self.minimum())))
                self.setValue(val)
                self.sliderMoved.emit(val)
        super().mousePressEvent(event)


class _ImageSurfaceWidget(QWidget):
    """Custom QPainter surface rendering the dark-slate backdrop, watermark, checkerboard, image, and crop overlay."""

    def __init__(self, canvas: "MediaCanvas"):
        super().__init__()
        self._canvas = canvas
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumSize(400, 300)

    def _image_draw_rect(self) -> Tuple[float, float, float, float]:
        if self._canvas.scaled_image is None:
            return 16.0, 16.0, 0.0, 0.0
        img_w = float(self._canvas.scaled_image.width())
        img_h = float(self._canvas.scaled_image.height())
        ix = max(16.0, (self.width() - img_w) / 2.0)
        iy = max(16.0, (self.height() - img_h) / 2.0)
        return ix, iy, img_w, img_h

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = self.width()
        h = self.height()

        # Deep dark slate background (#0a0e1a)
        painter.fillRect(event.rect(), QColor(10, 14, 26))

        # Translucent ImagiPanel yoga-pad watermark
        wm = self._canvas._get_watermark_pixmap()
        if wm is not None and not wm.isNull() and w >= 120 and h >= 120:
            wm_w = wm.width() / wm.devicePixelRatio()
            wm_h = wm.height() / wm.devicePixelRatio()
            has_img = self._canvas.scaled_image is not None
            wx = max(20.0, (w - wm_w) * 0.55) if has_img else (w - wm_w) / 2.0
            wy = max(20.0, (h - wm_h) * 0.58) if has_img else (h - wm_h) / 2.0
            painter.save()
            painter.setOpacity(0.28 if has_img else 0.45)
            painter.drawPixmap(int(round(wx)), int(round(wy)), wm)
            painter.restore()

        if self._canvas.scaled_image is None:
            painter.end()
            return

        ix, iy, img_w, img_h = self._image_draw_rect()

        # Transparency checkerboard behind images with alpha
        if self._canvas.show_checkerboard and self._canvas.scaled_image.hasAlphaChannel():
            self._draw_checkerboard(painter, ix, iy, img_w, img_h, event.rect())

        # Subtle neon cyan frame around image
        painter.save()
        painter.setPen(QPen(QColor(0, 240, 255, 72), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(ix - 0.5, iy - 0.5, img_w + 1.0, img_h + 1.0))
        painter.restore()

        # Draw cached HiDPI pixmap or QImage
        painter.save()
        if (
            self._canvas._svg_renderer is None
            and self._canvas.get_scale_factor() >= 3.0
        ):
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        if self._canvas._display_pixmap is not None and not self._canvas._display_pixmap.isNull():
            painter.drawPixmap(QRectF(ix, iy, img_w, img_h), self._canvas._display_pixmap, QRectF(self._canvas._display_pixmap.rect()))
        else:
            painter.drawImage(QRectF(ix, iy, img_w, img_h), self._canvas.scaled_image)
        painter.restore()

        # Interactive neon cropping overlay
        if self._canvas.crop_mode or self._canvas.crop_rect is not None:
            self._draw_crop_overlay(painter, ix, iy, img_w, img_h)

        painter.end()

    @staticmethod
    def _draw_checkerboard(painter: QPainter, x: float, y: float, width: float, height: float, dirty: QRect):
        tile = 12
        img_rect = QRectF(x, y, width, height)
        clip = img_rect.intersected(QRectF(dirty))
        if clip.isEmpty():
            return

        painter.save()
        painter.setClipRect(clip)
        painter.fillRect(clip, QColor(20, 28, 46))

        light = QColor(33, 46, 71)
        start_c = max(0, int((clip.left() - x) // tile))
        end_c = min(int(width // tile) + 2, int((clip.right() - x) // tile) + 2)
        start_r = max(0, int((clip.top() - y) // tile))
        end_r = min(int(height // tile) + 2, int((clip.bottom() - y) // tile) + 2)
        for r in range(start_r, end_r):
            first_c = start_c + ((r % 2) - (start_c % 2)) % 2
            for c in range(first_c, end_c, 2):
                painter.fillRect(QRectF(x + c * tile, y + r * tile, tile, tile), light)
        painter.restore()

    def _draw_crop_overlay(self, painter: QPainter, ix: float, iy: float, img_w: float, img_h: float):
        if self._canvas.working_image is None:
            return
        src_w = max(1, self._canvas.working_image.width())
        src_h = max(1, self._canvas.working_image.height())
        scale_x = img_w / float(src_w)
        scale_y = img_h / float(src_h)

        if self._canvas.crop_rect is None:
            # Armed crop mode: subtle dashed cyan frame
            painter.save()
            pen = QPen(QColor(0, 240, 255, 191), 1.5)
            pen.setDashPattern([6.0, 4.0])
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(ix + 0.5, iy + 0.5, img_w - 1.0, img_h - 1.0))
            painter.restore()
            return

        cx, cy, cw, ch = self._canvas.crop_rect
        sx = ix + cx * scale_x
        sy = iy + cy * scale_y
        sw = max(1.0, cw * scale_x)
        sh = max(1.0, ch * scale_y)

        # 1. Dimmed mask outside crop box
        dim = QColor(10, 14, 26, 166)
        if sy > iy:
            painter.fillRect(QRectF(ix, iy, img_w, sy - iy), dim)
        if sy + sh < iy + img_h:
            painter.fillRect(QRectF(ix, sy + sh, img_w, (iy + img_h) - (sy + sh)), dim)
        if sx > ix:
            painter.fillRect(QRectF(ix, sy, sx - ix, sh), dim)
        if sx + sw < ix + img_w:
            painter.fillRect(QRectF(sx + sw, sy, (ix + img_w) - (sx + sw), sh), dim)

        # 2. Rule-of-thirds guides inside crop box
        if sw >= 36.0 and sh >= 36.0:
            painter.save()
            guide_pen = QPen(QColor(0, 240, 255, 72), 1.0)
            guide_pen.setDashPattern([3.0, 3.0])
            painter.setPen(guide_pen)
            for step in (1.0 / 3.0, 2.0 / 3.0):
                vx = sx + sw * step
                vy = sy + sh * step
                painter.drawLine(int(round(vx)), int(round(sy)), int(round(vx)), int(round(sy + sh)))
                painter.drawLine(int(round(sx)), int(round(vy)), int(round(sx + sw)), int(round(vy)))
            painter.restore()

        # 3. Neon cyan crop rectangle border
        painter.save()
        painter.setPen(QPen(QColor(0, 240, 255, 242), 1.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(sx, sy, sw, sh))

        # 4. Bold corner L-handles
        handle_len = min(14.0, max(6.0, min(sw, sh) * 0.25))
        painter.setPen(QPen(QColor(0, 240, 255, 255), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap))
        corners = [
            (sx, sy + handle_len, sx, sy, sx + handle_len, sy),
            (sx + sw - handle_len, sy, sx + sw, sy, sx + sw, sy + handle_len),
            (sx, sy + sh - handle_len, sx, sy + sh, sx + handle_len, sy + sh),
            (sx + sw - handle_len, sy + sh, sx + sw, sy + sh, sx + sw, sy + sh - handle_len),
        ]
        for x1, y1, x2, y2, x3, y3 in corners:
            painter.drawLine(int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2)))
            painter.drawLine(int(round(x2)), int(round(y2)), int(round(x3)), int(round(y3)))

        # 5. Live monospace pixel dimension badge
        label = f"{cw} × {ch} px"
        font = QFont("Consolas", 9, QFont.Weight.Bold)
        font.setStyleHint(QFont.StyleHint.Monospace)
        painter.setFont(font)
        fm = QFontMetrics(font)
        bw = float(fm.horizontalAdvance(label)) + 12.0
        bh = 20.0
        bx = max(ix, min(sx, ix + img_w - bw))
        by = sy - bh - 4.0 if (sy - bh - 4.0) >= 4.0 else sy + 4.0

        badge_rect = QRectF(bx, by, bw, bh)
        painter.fillRect(badge_rect, QColor(11, 15, 25, 235))
        painter.setPen(QPen(QColor(0, 240, 255, 217), 1.0))
        painter.drawRect(badge_rect)

        painter.setPen(QColor(255, 255, 255, 250))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()

    def mousePressEvent(self, event):
        self._canvas._handle_mouse_press(event)

    def mouseDoubleClickEvent(self, event):
        self._canvas._handle_mouse_double_click(event)

    def mouseMoveEvent(self, event):
        self._canvas._handle_mouse_move(event)

    def mouseReleaseEvent(self, event):
        self._canvas._handle_mouse_release(event)


class MediaCanvas(QWidget):
    """
    Retina-optimized image, vector, and video canvas widget for Windows 11 with:
    - Translucent ImagiPanel watermark (open human profile with wispy lines on a yoga pad)
    - Ctrl + Mouse Wheel smooth zooming (10% to 800%)
    - Fit-to-Window & 1:1 Actual Pixels modes
    - Click-and-drag panning
    - Animated GIF / WebP playback via QMovie
    - Crisp SVG / SVGZ vector re-rendering at high zoom levels
    - Native Qt6 multimedia video player (MP4, MKV, WebM, AVI, MOV, FLV, WMV, MPEG, OGV, etc.)
    - Interactive neon cropping with rule-of-thirds guides and 10-step undo stack
    """

    zoom_changed = Signal(int)
    media_loaded = Signal()
    cursor_pixel = Signal(int, int)
    crop_changed = Signal()
    media_error = Signal(str)

    ZOOM_STEPS = [
        0.10, 0.15, 0.20, 0.25, 0.33, 0.50, 0.67, 0.75, 0.90,
        1.00,
        1.10, 1.25, 1.50, 1.75, 2.00, 2.50, 3.00, 4.00, 5.00, 6.00, 8.00,
    ]
    DEFAULT_ZOOM_INDEX = 9  # 1.00 (100%)
    PLAYBACK_SPEEDS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
    MAX_IMAGE_FILE_BYTES = 250 * 1024 * 1024  # 250 MB safety limit for still/animated images
    MAX_SOURCE_DIMENSION = 16384              # Max single raster dimension (px)
    MAX_SOURCE_PIXELS = 100_000_000           # 100 MP decompression-bomb cap
    MAX_SCALED_DIMENSION = 8192               # Max zoomed image dimension (px)
    MAX_SCALED_PIXELS = 36_000_000            # Max zoomed image area (~144 MB RGBA cap)

    _watermark_image: Optional[QImage] = None
    _watermark_pixmap: Optional[QPixmap] = None
    _watermark_loaded = False

    def __init__(self, file_path: Optional[str] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)

        self.file_path: Optional[str] = None
        self.orig_image: Optional[QImage] = None
        self.working_image: Optional[QImage] = None
        self.scaled_image: Optional[QImage] = None
        self._display_pixmap: Optional[QPixmap] = None
        self._svg_renderer: Optional[QSvgRenderer] = None
        self._is_cropped: bool = False
        self.metadata: Optional[MediaMetadata] = None

        # Animated GIF / WebP state
        self._movie: Optional[QMovie] = None
        self._movie_buffer: Optional[QBuffer] = None
        self._movie_bytes: Optional[QByteArray] = None
        self.is_animated: bool = False

        # Video state (Qt6 Multimedia)
        self.is_video: bool = False
        self.player: Optional[QMediaPlayer] = None
        self.audio_output: Optional[QAudioOutput] = None
        self.video_widget: Optional[QVideoWidget] = None
        self.video_playing: bool = False
        self.video_loop: bool = False
        self.video_duration_ms: int = 0
        self._speed_index: int = 2  # 1.0x
        self._seeking_slider: bool = False

        # View state
        self.zoom_index: int = self.DEFAULT_ZOOM_INDEX
        self.fit_to_window: bool = True
        self.show_checkerboard: bool = True
        self.rotation_angle: int = 0  # 0, 90, 180, 270
        self.flipped_h: bool = False
        self.flipped_v: bool = False
        self._wheel_angle_accum: int = 0

        # Panning state
        self._dragging: bool = False
        self._drag_start_global = QPoint(0, 0)
        self._hval_start: int = 0
        self._vval_start: int = 0

        # Cropping state
        self.crop_mode: bool = False
        self.crop_rect: Optional[Tuple[int, int, int, int]] = None
        self._crop_selecting: bool = False
        self._crop_start_px: Tuple[int, int] = (0, 0)
        self._crop_undo_stack = []

        # Layout & Mode Stack ('image' vs 'video')
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.mode_stack = QStackedWidget()
        root_layout.addWidget(self.mode_stack)

        # 1. Image & Vector Scrolled Canvas
        self.scrolled_image = QScrollArea()
        self.scrolled_image.setWidgetResizable(False)
        self.scrolled_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scrolled_image.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scrolled_image.setStyleSheet("QScrollArea { background-color: #0a0e1a; border: none; }")

        self.drawing_area = _ImageSurfaceWidget(self)
        self.scrolled_image.setWidget(self.drawing_area)
        self.scrolled_image.viewport().installEventFilter(self)
        self.drawing_area.installEventFilter(self)
        self.mode_stack.addWidget(self.scrolled_image)  # index 0: image

        # 2. Native Video Player View
        self._build_video_view()  # index 1: video
        self.mode_stack.setCurrentIndex(0)

        if file_path and os.path.isfile(os.path.expanduser(file_path)):
            self.load_media(os.path.abspath(os.path.expanduser(file_path)))

    def _build_video_view(self):
        self.video_container = QWidget()
        self.video_container.setStyleSheet("background-color: #0a0e1a;")
        vlayout = QVBoxLayout(self.video_container)
        vlayout.setContentsMargins(0, 0, 0, 0)
        vlayout.setSpacing(0)

        self.video_scrolled = QScrollArea()
        self.video_scrolled.setWidgetResizable(True)
        self.video_scrolled.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video_scrolled.setFrameShape(QScrollArea.Shape.NoFrame)
        self.video_scrolled.setStyleSheet("QScrollArea { background-color: #0a0e1a; border: none; }")
        self.video_scrolled.viewport().installEventFilter(self)

        if HAS_MULTIMEDIA:
            try:
                self.player = QMediaPlayer(self)
                self.audio_output = QAudioOutput(self)
                self.audio_output.setVolume(0.85)
                self.player.setAudioOutput(self.audio_output)

                self.video_widget = QVideoWidget()
                self.video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
                self.video_widget.setStyleSheet("background-color: #050811;")
                self.video_widget.installEventFilter(self)
                self.player.setVideoOutput(self.video_widget)

                self.player.durationChanged.connect(self._on_video_duration_changed)
                self.player.positionChanged.connect(self._on_video_position_changed)
                self.player.playbackStateChanged.connect(self._on_video_state_changed)
                self.player.mediaStatusChanged.connect(self._on_video_status_changed)
                self.player.metaDataChanged.connect(self._on_video_metadata_changed)
                self.player.errorOccurred.connect(self._on_video_error)

                self.video_scrolled.setWidget(self.video_widget)
            except Exception:
                self.player = None
                self.video_widget = None

        if self.video_widget is None:
            fallback = QLabel("Video playback requires PySide6 QtMultimedia.")
            fallback.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.video_scrolled.setWidget(fallback)

        vlayout.addWidget(self.video_scrolled, 1)

        # Video Transport & Timeline Control Bar
        ctrl_bar = QWidget()
        ctrl_bar.setObjectName("videoControlBar")
        ctrl_layout = QHBoxLayout(ctrl_bar)
        ctrl_layout.setContentsMargins(12, 6, 12, 6)
        ctrl_layout.setSpacing(8)

        self.btn_vid_play = QPushButton()
        self.btn_vid_play.setIcon(make_svg_icon("play"))
        self.btn_vid_play.setToolTip("Play / Pause Video (Space)")
        self.btn_vid_play.setFixedSize(32, 28)
        self.btn_vid_play.clicked.connect(self.toggle_video_playback)
        ctrl_layout.addWidget(self.btn_vid_play)

        btn_vid_stop = QPushButton()
        btn_vid_stop.setIcon(make_svg_icon("stop"))
        btn_vid_stop.setToolTip("Stop & Rewind Video")
        btn_vid_stop.setFixedSize(32, 28)
        btn_vid_stop.clicked.connect(lambda: self.stop_video(rewind=True))
        ctrl_layout.addWidget(btn_vid_stop)

        btn_seek_back = QPushButton()
        btn_seek_back.setIcon(make_svg_icon("seek_back"))
        btn_seek_back.setToolTip("Seek Backward 5s (Left)")
        btn_seek_back.setFixedSize(32, 28)
        btn_seek_back.clicked.connect(lambda: self.seek_relative(-5.0))
        ctrl_layout.addWidget(btn_seek_back)

        btn_seek_fwd = QPushButton()
        btn_seek_fwd.setIcon(make_svg_icon("seek_fwd"))
        btn_seek_fwd.setToolTip("Seek Forward 5s (Right)")
        btn_seek_fwd.setFixedSize(32, 28)
        btn_seek_fwd.clicked.connect(lambda: self.seek_relative(5.0))
        ctrl_layout.addWidget(btn_seek_fwd)

        self.lbl_vid_time = QLabel("00:00 / 00:00")
        self.lbl_vid_time.setMinimumWidth(92)
        ctrl_layout.addWidget(self.lbl_vid_time)

        self.vid_slider = _ClickSeekSlider(Qt.Orientation.Horizontal)
        self.vid_slider.setRange(0, 1000)
        self.vid_slider.setValue(0)
        self.vid_slider.sliderPressed.connect(self._on_slider_pressed)
        self.vid_slider.sliderReleased.connect(self._on_slider_released)
        self.vid_slider.sliderMoved.connect(self._on_slider_moved)
        ctrl_layout.addWidget(self.vid_slider, 1)

        self.btn_vid_speed = QPushButton("1.0x")
        self.btn_vid_speed.setToolTip("Cycle Playback Speed (0.5x – 2.0x)")
        self.btn_vid_speed.setFixedHeight(28)
        self.btn_vid_speed.setMinimumWidth(46)
        self.btn_vid_speed.clicked.connect(self.cycle_playback_speed)
        ctrl_layout.addWidget(self.btn_vid_speed)

        self.btn_mute = QPushButton()
        self.btn_mute.setCheckable(True)
        self.btn_mute.setIcon(make_svg_icon("volume"))
        self.btn_mute.setToolTip("Mute / Unmute Audio (M)")
        self.btn_mute.setFixedSize(32, 28)
        self.btn_mute.toggled.connect(self._on_mute_toggled)
        ctrl_layout.addWidget(self.btn_mute)

        self.vol_slider = _ClickSeekSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(85)
        self.vol_slider.setFixedWidth(90)
        self.vol_slider.setToolTip("Audio Volume")
        self.vol_slider.valueChanged.connect(self._on_volume_changed)
        ctrl_layout.addWidget(self.vol_slider)

        self.chk_vid_loop = QPushButton("Loop")
        self.chk_vid_loop.setCheckable(True)
        self.chk_vid_loop.setToolTip("Loop Video Playback (L)")
        self.chk_vid_loop.setFixedHeight(28)
        self.chk_vid_loop.toggled.connect(self._on_loop_toggled)
        ctrl_layout.addWidget(self.chk_vid_loop)

        vlayout.addWidget(ctrl_bar)
        self.mode_stack.addWidget(self.video_container)

    # --------------------------------------------------------------------------
    # Watermark Asset Loader
    # --------------------------------------------------------------------------
    @classmethod
    def _get_watermark_image(cls) -> Optional[QImage]:
        """Load and cache the official ImagiPanel SVG watermark as a crisp 340x340 QImage."""
        if not cls._watermark_loaded:
            cls._watermark_loaded = True
            svg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "imagipanel.svg")
            if os.path.isfile(svg_path):
                try:
                    with open(svg_path, "rb") as f:
                        data = f.read()
                    renderer = QSvgRenderer(QByteArray(data))
                    if renderer.isValid():
                        img = QImage(340, 340, QImage.Format.Format_ARGB32_Premultiplied)
                        img.fill(Qt.GlobalColor.transparent)
                        painter = QPainter(img)
                        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                        renderer.render(painter, QRectF(0, 0, 340, 340))
                        painter.end()
                        cls._watermark_image = img
                except Exception:
                    cls._watermark_image = None
        return cls._watermark_image

    @classmethod
    def _get_watermark_pixmap(cls) -> Optional[QPixmap]:
        if cls._watermark_pixmap is None:
            img = cls._get_watermark_image()
            if img is not None and not img.isNull():
                cls._watermark_pixmap = QPixmap.fromImage(img)
        return cls._watermark_pixmap

    # --------------------------------------------------------------------------
    # Media Loading (Images, Vectors, Animated GIFs/WebPs, and Videos)
    # --------------------------------------------------------------------------
    def stop_all_media(self):
        self.stop_animation()
        self.stop_video(rewind=False)

    def cleanup(self):
        """Release animation timers, QMovie, and QtMultimedia pipeline cleanly."""
        self.stop_all_media()
        if self.player is not None:
            try:
                self.player.stop()
                self.player.setSource(QUrl())
            except Exception:
                pass

    def stop_animation(self):
        if self._movie is not None:
            try:
                self._movie.stop()
                self._movie.frameChanged.disconnect(self._on_movie_frame_changed)
            except Exception:
                pass
            try:
                self._movie.setDevice(None)
                self._movie.setFileName("")
            except Exception:
                pass
            self._movie.deleteLater()
            self._movie = None
        if self._movie_buffer is not None:
            try:
                self._movie_buffer.close()
                self._movie_buffer.deleteLater()
            except Exception:
                pass
            self._movie_buffer = None
        self._movie_bytes = None
        self.is_animated = False

    def load_media(self, path: str) -> bool:
        self.stop_all_media()
        if not path or not isinstance(path, str):
            raise ValueError("Invalid media path.")
        if "\x00" in path:
            raise ValueError("Null byte in media path.")
        if is_windows_device_or_pipe_path(path):
            raise ValueError(f"Refusing to open Windows device or named pipe: {path}")

        abs_path = os.path.abspath(path)
        if not os.path.exists(abs_path):
            raise FileNotFoundError(f"Media file not found: {abs_path}")
        max_bytes = None if MediaTools.is_video_file(abs_path) else self.MAX_IMAGE_FILE_BYTES
        abs_path = MediaTools.verify_regular_media_file(abs_path, max_bytes=max_bytes)

        self.file_path = abs_path
        self._svg_renderer = None
        self._is_cropped = False
        self.rotation_angle = 0
        self.flipped_h = False
        self.flipped_v = False
        self.crop_mode = False
        self.crop_rect = None
        self._crop_selecting = False
        self._crop_undo_stack.clear()
        self._update_cursor()

        if MediaTools.is_video_file(abs_path):
            return self._load_video_file(abs_path)
        return self._load_image_file(abs_path)

    # Alias for backwards compatibility
    load_image = load_media

    def _load_video_file(self, abs_path: str) -> bool:
        self.is_video = True
        self.orig_image = None
        self.working_image = None
        self.scaled_image = None
        self._display_pixmap = None
        self.fit_to_window = True
        self.zoom_index = self.DEFAULT_ZOOM_INDEX
        self.video_duration_ms = 0
        self._speed_index = 2
        self.btn_vid_speed.setText("1.0x")
        self.lbl_vid_time.setText("00:00 / 00:00")
        self.vid_slider.setValue(0)

        self.metadata = MediaTools.inspect_media(abs_path)
        self.mode_stack.setCurrentIndex(1)

        if HAS_MULTIMEDIA and self.player is not None:
            url = QUrl.fromLocalFile(abs_path)
            self.player.stop()
            self.player.setSource(url)
            self.player.setPlaybackRate(1.0)
            self.player.setLoops(QMediaPlayer.Loops.Infinite if self.video_loop else 1)
            if self.audio_output is not None:
                self.audio_output.setVolume(self.vol_slider.value() / 100.0)
                self.audio_output.setMuted(self.btn_mute.isChecked())
            self.player.play()
            self.video_playing = True
            self.btn_vid_play.setIcon(make_svg_icon("pause"))

        self._rebuild_scaled_image()
        self.media_loaded.emit()
        return True

    def _render_svg_to_image(self, renderer: QSvgRenderer, target_w: int, target_h: int) -> QImage:
        img = QImage(target_w, target_h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter, QRectF(0.0, 0.0, float(target_w), float(target_h)))
        painter.end()
        return img

    def _load_image_file(self, abs_path: str) -> bool:
        abs_path = MediaTools.verify_regular_media_file(abs_path, max_bytes=self.MAX_IMAGE_FILE_BYTES)
        self.is_video = False
        self.mode_stack.setCurrentIndex(0)

        ext = os.path.splitext(abs_path)[1].lower()
        is_vec = MediaTools.is_vector_file(abs_path)
        _, _, info_w, info_h, _, _ = MediaTools.probe_image_header(abs_path)

        if not is_vec and info_w > 0 and info_h > 0:
            if (
                info_w > self.MAX_SOURCE_DIMENSION
                or info_h > self.MAX_SOURCE_DIMENSION
                or (info_w * info_h) > self.MAX_SOURCE_PIXELS
            ):
                raise ValueError(
                    f"Image dimensions ({info_w}x{info_h}) exceed safety limits "
                    f"({self.MAX_SOURCE_DIMENSION}px / {self.MAX_SOURCE_PIXELS:,} pixels)."
                )

        if is_vec:
            svg_bytes = MediaTools.read_svg_bytes(abs_path)
            renderer = QSvgRenderer(QByteArray(svg_bytes))
            if not renderer.isValid():
                raise ValueError(f"Could not parse SVG vector file: {abs_path}")
            self._svg_renderer = renderer

            w, h = MediaTools.get_svg_intrinsic_size(svg_bytes)
            if w <= 0 or h <= 0:
                ds = renderer.defaultSize()
                w = ds.width() if ds.width() > 0 else 512
                h = ds.height() if ds.height() > 0 else 512

            # Clamp oversized SVG headers safely to <= 2048px while preserving aspect ratio
            if w > 4096 or h > 4096 or (w * h) > 16_777_216:
                ratio = min(2048.0 / float(w), 2048.0 / float(h))
                w = max(1, int(round(w * ratio)))
                h = max(1, int(round(h * ratio)))

            self.orig_image = self._render_svg_to_image(renderer, w, h)
        else:
            loaded_anim = False
            if ext in (".gif", ".webp"):
                reader = QImageReader(abs_path)
                supports_anim = reader.supportsAnimation()
                frame_count = reader.imageCount()
                del reader
                if supports_anim and (frame_count > 1 or frame_count == 0):
                    # Load animation into an in-memory QBuffer so Windows 11 never locks the file on disk
                    with open(abs_path, "rb") as f:
                        raw_anim = QByteArray(f.read())
                    buf = QBuffer()
                    buf.setData(raw_anim)
                    buf.open(QIODevice.OpenModeFlag.ReadOnly)
                    movie = QMovie()
                    movie.setCacheMode(QMovie.CacheMode.CacheNone)
                    movie.setDevice(buf)
                    if movie.isValid() and movie.frameCount() != 1:
                        movie.jumpToFrame(0)
                        first = movie.currentImage()
                        if not first.isNull():
                            fw, fh = first.width(), first.height()
                            if (
                                fw > self.MAX_SOURCE_DIMENSION
                                or fh > self.MAX_SOURCE_DIMENSION
                                or (fw * fh) > self.MAX_SOURCE_PIXELS
                            ):
                                movie.setDevice(None)
                                buf.close()
                                movie.deleteLater()
                                buf.deleteLater()
                                raise ValueError("Animated image dimensions exceed safety limits.")
                            self._movie_bytes = raw_anim
                            self._movie_buffer = buf
                            self._movie = movie
                            self.is_animated = True
                            self.orig_image = first
                            movie.frameChanged.connect(self._on_movie_frame_changed)
                            movie.start()
                            loaded_anim = True
                    if not loaded_anim:
                        movie.setDevice(None)
                        buf.close()
                        movie.deleteLater()
                        buf.deleteLater()

            if not loaded_anim:
                qimg = self._decode_static_raster(abs_path)
                if qimg is None or qimg.isNull():
                    raise ValueError(f"Unsupported or corrupted image file: {abs_path}")
                self.orig_image = qimg

        if self.orig_image is not None and not self.orig_image.isNull():
            pw = self.orig_image.width()
            ph = self.orig_image.height()
            if (
                pw > self.MAX_SOURCE_DIMENSION
                or ph > self.MAX_SOURCE_DIMENSION
                or (pw * ph) > self.MAX_SOURCE_PIXELS
            ):
                self.orig_image = None
                raise ValueError(f"Decoded image dimensions ({pw}x{ph}) exceed safety limits.")

        self.working_image = self.orig_image
        self.metadata = MediaTools.inspect_media(abs_path, self.orig_image, is_animated=self.is_animated)
        if self.metadata is not None and self.orig_image is not None:
            self.metadata.width = self.orig_image.width()
            self.metadata.height = self.orig_image.height()
        self.fit_to_window = True
        self._rebuild_scaled_image()
        self.media_loaded.emit()
        return True

    def _decode_static_raster(self, abs_path: str) -> Optional[QImage]:
        """Decode raster image via QImageReader (with EXIF auto-orient) or Pillow fallback."""
        ext = os.path.splitext(abs_path)[1].lower()
        # Use Pillow first for formats Qt doesn't natively ship plugins for on Windows
        prefer_pil = ext in (".heic", ".heif", ".avif", ".tga", ".icns", ".tif", ".tiff")
        if not prefer_pil:
            reader = QImageReader(abs_path)
            reader.setAutoTransform(True)
            reader.setAllocationLimit(512)  # MB safety guard inside Qt
            img = reader.read()
            if not img.isNull():
                return img

        prev_max = Image.MAX_IMAGE_PIXELS
        try:
            Image.MAX_IMAGE_PIXELS = self.MAX_SOURCE_PIXELS
            with Image.open(abs_path) as im:
                im = ImageOps.exif_transpose(im)
                if (
                    im.width > self.MAX_SOURCE_DIMENSION
                    or im.height > self.MAX_SOURCE_DIMENSION
                    or (im.width * im.height) > self.MAX_SOURCE_PIXELS
                ):
                    raise ValueError(f"Decoded image dimensions ({im.width}x{im.height}) exceed safety limits.")
                return _pil_to_qimage(im)
        finally:
            Image.MAX_IMAGE_PIXELS = prev_max

    # --------------------------------------------------------------------------
    # QtMultimedia Video Controls & Signal Handlers
    # --------------------------------------------------------------------------
    def toggle_video_playback(self):
        if not self.is_video or self.player is None:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def stop_video(self, rewind: bool = False):
        if self.player is not None:
            if rewind and self.is_video:
                self.player.pause()
                self.player.setPosition(0)
            else:
                self.player.stop()
        self.video_playing = False
        if hasattr(self, "btn_vid_play"):
            self.btn_vid_play.setIcon(make_svg_icon("play"))
        if rewind and self.is_video:
            self.vid_slider.setValue(0)
            dur_s = self.video_duration_ms / 1000.0
            self.lbl_vid_time.setText(f"00:00 / {self._fmt_sec(dur_s)}")

    def seek_relative(self, delta_sec: float):
        if not self.is_video or self.player is None:
            return
        pos_ms = self.player.position()
        target_ms = max(0, pos_ms + int(round(delta_sec * 1000.0)))
        if self.video_duration_ms > 0:
            target_ms = min(target_ms, self.video_duration_ms)
        self.player.setPosition(target_ms)

    def cycle_playback_speed(self):
        self._speed_index = (self._speed_index + 1) % len(self.PLAYBACK_SPEEDS)
        rate = self.PLAYBACK_SPEEDS[self._speed_index]
        self.btn_vid_speed.setText(f"{rate:.2g}x")
        if self.player is not None:
            self.player.setPlaybackRate(rate)

    def toggle_mute(self):
        self.btn_mute.setChecked(not self.btn_mute.isChecked())

    def toggle_loop(self):
        self.chk_vid_loop.setChecked(not self.chk_vid_loop.isChecked())

    def _on_volume_changed(self, value: int):
        if self.audio_output is not None:
            self.audio_output.setVolume(max(0.0, min(1.0, value / 100.0)))

    def _on_mute_toggled(self, muted: bool):
        self.btn_mute.setIcon(make_svg_icon("mute" if muted else "volume"))
        if self.audio_output is not None:
            self.audio_output.setMuted(muted)

    def _on_loop_toggled(self, active: bool):
        self.video_loop = bool(active)
        if self.player is not None:
            self.player.setLoops(QMediaPlayer.Loops.Infinite if self.video_loop else 1)

    def _on_slider_pressed(self):
        self._seeking_slider = True

    def _on_slider_released(self):
        self._seeking_slider = False
        self._seek_from_slider(self.vid_slider.value())

    def _on_slider_moved(self, value: int):
        self._seek_from_slider(value)

    def _seek_from_slider(self, value: int):
        if not self.is_video or self.player is None or self.video_duration_ms <= 0:
            return
        target_ms = int(round((value / 1000.0) * self.video_duration_ms))
        self.player.setPosition(target_ms)

    def _on_video_duration_changed(self, duration_ms: int):
        self.video_duration_ms = max(0, duration_ms)
        self._refresh_video_metadata()
        pos_s = (self.player.position() / 1000.0) if self.player else 0.0
        self.lbl_vid_time.setText(f"{self._fmt_sec(pos_s)} / {self._fmt_sec(self.video_duration_ms / 1000.0)}")

    def _on_video_position_changed(self, pos_ms: int):
        if not self.is_video:
            return
        dur_ms = self.video_duration_ms
        if dur_ms > 0 and not self._seeking_slider:
            slider_val = int(round(min(1000.0, max(0.0, (pos_ms / float(dur_ms)) * 1000.0))))
            self.vid_slider.blockSignals(True)
            self.vid_slider.setValue(slider_val)
            self.vid_slider.blockSignals(False)
        self.lbl_vid_time.setText(f"{self._fmt_sec(pos_ms / 1000.0)} / {self._fmt_sec(dur_ms / 1000.0)}")

    def _on_video_state_changed(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.video_playing = playing
        self.btn_vid_play.setIcon(make_svg_icon("pause" if playing else "play"))

    def _on_video_status_changed(self, status):
        if status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            self._refresh_video_metadata()
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            if not self.video_loop:
                self.stop_video(rewind=True)

    def _on_video_metadata_changed(self):
        self._refresh_video_metadata()

    def _refresh_video_metadata(self):
        if not self.is_video or not self.file_path or self.player is None:
            return
        vw, vh = 0, 0
        try:
            meta = self.player.metaData()
            res = meta.value(QMediaMetaData.Key.Resolution)
            if isinstance(res, QSize) and res.isValid():
                vw, vh = res.width(), res.height()
        except Exception:
            pass
        dur_sec = self.video_duration_ms / 1000.0 if self.video_duration_ms > 0 else 0.0
        self.metadata = MediaTools.inspect_media(
            self.file_path,
            video_width=vw,
            video_height=vh,
            duration_sec=dur_sec,
        )
        self.media_loaded.emit()

    def _on_video_error(self, error, error_string: str):
        self.stop_video(rewind=False)
        if error_string:
            self.media_error.emit(error_string)

    @staticmethod
    def _fmt_sec(sec: float) -> str:
        s = max(0, int(round(sec)))
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"

    # --------------------------------------------------------------------------
    # Image Animation & Transforms
    # --------------------------------------------------------------------------
    def _on_movie_frame_changed(self, _frame_number: int):
        if not self.is_animated or self._movie is None:
            return
        frame = self._movie.currentImage()
        if frame.isNull():
            return
        self.orig_image = frame
        self._apply_transforms_to_working()
        self._rebuild_scaled_image()

    def _apply_transforms_to_working(self):
        if self.orig_image is None or self.orig_image.isNull():
            self.working_image = None
            return
        img = self.orig_image
        if self.rotation_angle != 0:
            img = img.transformed(QTransform().rotate(self.rotation_angle), Qt.TransformationMode.FastTransformation)
        if self.flipped_h or self.flipped_v:
            # QImage.flipped(Qt.Orientation) in Qt 6.9+, fallback to mirrored for older Qt6
            if hasattr(img, "flipped"):
                orient = Qt.Orientation(0)
                if self.flipped_h:
                    orient |= Qt.Orientation.Horizontal
                if self.flipped_v:
                    orient |= Qt.Orientation.Vertical
                img = img.flipped(orient)
            else:
                img = img.mirrored(self.flipped_h, self.flipped_v)
        self.working_image = img

    def rotate_cw(self):
        if self.orig_image is None:
            return
        self.crop_rect = None
        self.rotation_angle = (self.rotation_angle + 90) % 360
        self._apply_transforms_to_working()
        self._rebuild_scaled_image()
        self.crop_changed.emit()

    def rotate_ccw(self):
        if self.orig_image is None:
            return
        self.crop_rect = None
        self.rotation_angle = (self.rotation_angle - 90) % 360
        self._apply_transforms_to_working()
        self._rebuild_scaled_image()
        self.crop_changed.emit()

    def flip_horizontal(self):
        if self.orig_image is None:
            return
        self.crop_rect = None
        self.flipped_h = not self.flipped_h
        self._apply_transforms_to_working()
        self._rebuild_scaled_image()
        self.crop_changed.emit()

    def flip_vertical(self):
        if self.orig_image is None:
            return
        self.crop_rect = None
        self.flipped_v = not self.flipped_v
        self._apply_transforms_to_working()
        self._rebuild_scaled_image()
        self.crop_changed.emit()

    # --------------------------------------------------------------------------
    # Image Cropping Engine (Neon Overlay + Multi-Step Undo)
    # --------------------------------------------------------------------------
    def set_crop_mode(self, enabled: bool):
        if self.is_video or self.working_image is None:
            self.crop_mode = False
            self.crop_rect = None
            self._crop_selecting = False
        else:
            self.crop_mode = bool(enabled)
            if not self.crop_mode:
                self.crop_rect = None
                self._crop_selecting = False
        self._update_cursor()
        self.drawing_area.update()
        self.crop_changed.emit()

    def _update_cursor(self):
        if self.crop_mode and not self.is_video and self.working_image is not None:
            self.drawing_area.setCursor(QCursor(Qt.CursorShape.CrossCursor))
        elif self._dragging:
            self.drawing_area.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
        else:
            self.drawing_area.unsetCursor()

    def set_crop_selection(self, x: int, y: int, width: int, height: int) -> Tuple[int, int, int, int]:
        """Set or clamp a crop selection rectangle in working_image pixel coordinates."""
        if self.is_video or self.working_image is None:
            raise ValueError("Cannot set crop selection without a loaded image.")
        src_w = self.working_image.width()
        src_h = self.working_image.height()
        cx = max(0, min(int(x), src_w - 1))
        cy = max(0, min(int(y), src_h - 1))
        cw = max(1, min(int(width), src_w - cx))
        ch = max(1, min(int(height), src_h - cy))
        self.crop_rect = (cx, cy, cw, ch)
        self.drawing_area.update()
        self.crop_changed.emit()
        return self.crop_rect

    def crop_to_rect(self, x: int, y: int, width: int, height: int) -> bool:
        """Crop the current working image to (x, y, width, height) in image pixel coordinates."""
        if self.is_video or self.working_image is None:
            return False
        src_w = self.working_image.width()
        src_h = self.working_image.height()
        ix = int(x)
        iy = int(y)
        iw = int(width)
        ih = int(height)
        if iw <= 0 or ih <= 0:
            raise ValueError(f"Crop dimensions must be positive ({iw}x{ih}).")
        if ix < 0 or iy < 0 or ix >= src_w or iy >= src_h:
            raise ValueError(f"Crop origin ({ix}, {iy}) is outside image bounds ({src_w}x{src_h}).")
        cw = min(iw, src_w - ix)
        ch = min(ih, src_h - iy)
        if cw <= 0 or ch <= 0:
            raise ValueError("Empty crop region.")

        # Save undo snapshot (up to 10 steps)
        self._crop_undo_stack.append(
            (self.orig_image, self.rotation_angle, self.flipped_h, self.flipped_v, self._is_cropped)
        )
        if len(self._crop_undo_stack) > 10:
            self._crop_undo_stack.pop(0)

        if self.is_animated:
            self.stop_animation()

        cropped = self.working_image.copy(ix, iy, cw, ch)
        if cropped.isNull():
            self._crop_undo_stack.pop()
            raise RuntimeError("Failed to allocate cropped image buffer.")

        self.orig_image = cropped
        self.working_image = cropped
        self._is_cropped = True
        self.rotation_angle = 0
        self.flipped_h = False
        self.flipped_v = False
        self.crop_rect = None
        self.crop_mode = False
        self._crop_selecting = False
        if self.metadata is not None:
            self.metadata.width = cropped.width()
            self.metadata.height = cropped.height()
            self.metadata.is_animated = False
        self._update_cursor()
        self._rebuild_scaled_image()
        self.media_loaded.emit()
        self.crop_changed.emit()
        return True

    def apply_crop(self) -> bool:
        """Apply the currently active crop_rect selection."""
        if not self.crop_rect or self.working_image is None or self.is_video:
            return False
        x, y, w, h = self.crop_rect
        return self.crop_to_rect(x, y, w, h)

    def cancel_crop(self):
        """Clear any active crop selection and exit crop mode."""
        self.crop_rect = None
        self._crop_selecting = False
        if self.crop_mode:
            self.crop_mode = False
            self._update_cursor()
        self.drawing_area.update()
        self.crop_changed.emit()

    def can_undo_crop(self) -> bool:
        return len(self._crop_undo_stack) > 0

    def undo_crop(self) -> bool:
        """Restore the image state prior to the most recent crop operation."""
        if not self._crop_undo_stack:
            return False
        orig_img, rot, fh, fv, was_cropped = self._crop_undo_stack.pop()
        self.orig_image = orig_img
        self.rotation_angle = rot
        self.flipped_h = fh
        self.flipped_v = fv
        self._is_cropped = was_cropped
        self.crop_rect = None
        self.crop_mode = False
        self._crop_selecting = False
        self._apply_transforms_to_working()
        if self.metadata is not None and self.working_image is not None:
            self.metadata.width = self.working_image.width()
            self.metadata.height = self.working_image.height()
        self._update_cursor()
        self._rebuild_scaled_image()
        self.media_loaded.emit()
        self.crop_changed.emit()
        return True

    # --------------------------------------------------------------------------
    # Atomic Hardened Image Saving
    # --------------------------------------------------------------------------
    def save_image(self, target_path: Optional[str] = None) -> bool:
        if self.working_image is None or self.working_image.isNull():
            return False
        raw_target = target_path if target_path is not None else self.file_path
        if not raw_target or not isinstance(raw_target, str) or "\x00" in raw_target:
            raise ValueError("Invalid target file path for saving image.")
        if is_windows_device_or_pipe_path(raw_target):
            raise ValueError(f"Refusing to save image to Windows device or named pipe: {raw_target}")

        out_path = os.path.abspath(raw_target)
        if os.path.isdir(out_path):
            raise IsADirectoryError(f"Cannot save image over directory: {out_path}")

        ext = os.path.splitext(out_path)[1].lower().lstrip(".")
        fmt_map = {
            "jpg": "JPEG",
            "jpeg": "JPEG",
            "png": "PNG",
            "bmp": "BMP",
            "ico": "ICO",
            "tif": "TIFF",
            "tiff": "TIFF",
            "webp": "WEBP",
        }
        save_fmt = fmt_map.get(ext, "PNG")
        if save_fmt == "PNG" and ext not in fmt_map:
            out_path += ".png"

        if os.path.exists(out_path):
            st = os.stat(out_path)
            if stat.S_ISDIR(st.st_mode):
                raise IsADirectoryError(f"Cannot save image over directory: {out_path}")
            if not stat.S_ISREG(st.st_mode):
                raise ValueError(f"Refusing to overwrite non-regular file: {out_path}")
            existing_mode = stat.S_IMODE(st.st_mode) & 0o777
        else:
            existing_mode = None

        parent_dir = os.path.dirname(out_path) or "."
        fd, tmp_path = tempfile.mkstemp(
            prefix=".imagipanel_save_",
            suffix=os.path.splitext(out_path)[1] or ".png",
            dir=parent_dir,
        )
        os.close(fd)
        try:
            saved_ok = False
            if save_fmt in ("PNG", "BMP"):
                saved_ok = self.working_image.save(tmp_path, save_fmt)
            elif save_fmt == "JPEG":
                rgb_img = self.working_image.convertToFormat(QImage.Format.Format_RGB888)
                saved_ok = rgb_img.save(tmp_path, "JPEG", 95)

            if not saved_ok:
                pil_img = _qimage_to_pil(self.working_image)
                if save_fmt == "JPEG" and pil_img.mode != "RGB":
                    pil_img = pil_img.convert("RGB")
                pil_img.save(tmp_path, format=save_fmt)

            if existing_mode is not None:
                try:
                    os.chmod(tmp_path, existing_mode)
                except OSError:
                    pass
            elif os.name != "nt":
                os.chmod(tmp_path, 0o644)

            os.replace(tmp_path, out_path)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return True

    # --------------------------------------------------------------------------
    # Zoom & Fit Scaling Engine (Retina 10% – 800%)
    # --------------------------------------------------------------------------
    def get_scale_factor(self) -> float:
        if self.is_video:
            return 1.0 if self.fit_to_window else self.ZOOM_STEPS[self.zoom_index]
        if self.working_image is None or self.working_image.isNull():
            return 1.0
        if self.fit_to_window:
            vp = self.scrolled_image.viewport().size()
            avail_w = max(64, vp.width() - 24)
            avail_h = max(64, vp.height() - 24)
            img_w = max(1, self.working_image.width())
            img_h = max(1, self.working_image.height())
            scale = min(1.0, avail_w / float(img_w), avail_h / float(img_h))
            return max(0.05, scale)
        return self.ZOOM_STEPS[self.zoom_index]

    def get_zoom_percent(self) -> int:
        return int(round(self.get_scale_factor() * 100))

    def _sync_zoom_index_from_scale(self, current_scale: float):
        best_idx = 0
        best_diff = 999.0
        for idx, step in enumerate(self.ZOOM_STEPS):
            d = abs(step - current_scale)
            if d < best_diff:
                best_diff = d
                best_idx = idx
        self.zoom_index = best_idx

    def zoom_in(self):
        if self.fit_to_window:
            self._sync_zoom_index_from_scale(self.get_scale_factor())
            self.fit_to_window = False
        if self.zoom_index < len(self.ZOOM_STEPS) - 1:
            self.zoom_index += 1
        self._rebuild_scaled_image()

    def zoom_out(self):
        if self.fit_to_window:
            self._sync_zoom_index_from_scale(self.get_scale_factor())
            self.fit_to_window = False
        if self.zoom_index > 0:
            self.zoom_index -= 1
        self._rebuild_scaled_image()

    def zoom_actual_size(self):
        self.fit_to_window = False
        self.zoom_index = self.DEFAULT_ZOOM_INDEX
        self._rebuild_scaled_image()

    def set_fit_to_window(self, fit: bool = True):
        self.fit_to_window = bool(fit)
        self._rebuild_scaled_image()

    def _clamp_scaled_dimensions(self, target_w: int, target_h: int) -> Tuple[int, int]:
        if target_w > self.MAX_SCALED_DIMENSION or target_h > self.MAX_SCALED_DIMENSION:
            dim_ratio = min(
                self.MAX_SCALED_DIMENSION / float(target_w),
                self.MAX_SCALED_DIMENSION / float(target_h),
            )
            target_w = max(1, int(round(target_w * dim_ratio)))
            target_h = max(1, int(round(target_h * dim_ratio)))
        if (target_w * target_h) > self.MAX_SCALED_PIXELS:
            px_ratio = math.sqrt(self.MAX_SCALED_PIXELS / float(target_w * target_h))
            target_w = max(1, int(target_w * px_ratio))
            target_h = max(1, int(target_h * px_ratio))
        return target_w, target_h

    def _rebuild_scaled_image(self):
        if self.is_video:
            if self.video_widget is not None:
                if self.fit_to_window:
                    self.video_scrolled.setWidgetResizable(True)
                    self.video_widget.setMinimumSize(0, 0)
                    self.video_widget.setMaximumSize(16777215, 16777215)
                else:
                    scale = self.ZOOM_STEPS[self.zoom_index]
                    vw = self.metadata.width if (self.metadata and self.metadata.width > 0) else 1280
                    vh = self.metadata.height if (self.metadata and self.metadata.height > 0) else 720
                    sw, sh = self._clamp_scaled_dimensions(
                        max(64, int(round(vw * scale))),
                        max(64, int(round(vh * scale))),
                    )
                    self.video_scrolled.setWidgetResizable(False)
                    self.video_widget.setFixedSize(sw, sh)
            self.zoom_changed.emit(self.get_zoom_percent())
            return

        if self.working_image is None or self.working_image.isNull():
            self.scaled_image = None
            self._display_pixmap = None
            vp = self.scrolled_image.viewport().size()
            self.drawing_area.resize(max(400, vp.width()), max(300, vp.height()))
            self.drawing_area.update()
            return

        scale = self.get_scale_factor()
        src_w = self.working_image.width()
        src_h = self.working_image.height()
        target_w = max(1, int(round(src_w * scale)))
        target_h = max(1, int(round(src_h * scale)))
        target_w, target_h = self._clamp_scaled_dimensions(target_w, target_h)

        can_rerender_svg = (
            self._svg_renderer is not None
            and not self._is_cropped
            and self.rotation_angle == 0
            and not self.flipped_h
            and not self.flipped_v
            and abs(scale - 1.0) > 0.01
        )

        if can_rerender_svg:
            self.scaled_image = self._render_svg_to_image(self._svg_renderer, target_w, target_h)
        elif abs(scale - 1.0) < 0.005:
            self.scaled_image = self.working_image
        else:
            mode = (
                Qt.TransformationMode.FastTransformation
                if scale >= 3.0
                else Qt.TransformationMode.SmoothTransformation
            )
            self.scaled_image = self.working_image.scaled(
                target_w,
                target_h,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                mode,
            )

        # Build crisp HiDPI QPixmap for Retina displays on Windows 11
        dpr = max(1.0, float(self.devicePixelRatioF()))
        if can_rerender_svg and dpr > 1.01:
            phys_w, phys_h = self._clamp_scaled_dimensions(
                int(round(target_w * dpr)), int(round(target_h * dpr))
            )
            hi_img = self._render_svg_to_image(self._svg_renderer, phys_w, phys_h)
            pm = QPixmap.fromImage(hi_img)
            self._display_pixmap = pm
        else:
            self._display_pixmap = QPixmap.fromImage(self.scaled_image)

        vp = self.scrolled_image.viewport().size()
        surf_w = max(vp.width(), target_w + 32)
        surf_h = max(vp.height(), target_h + 32)
        self.drawing_area.resize(surf_w, surf_h)
        self.drawing_area.update()
        self.zoom_changed.emit(self.get_zoom_percent())

    # --------------------------------------------------------------------------
    # Events: Resize, Ctrl + Mouse Wheel Smooth Zoom, Panning, & Cropping
    # --------------------------------------------------------------------------
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize and obj is self.scrolled_image.viewport():
            if not self.is_video:
                if self.working_image is not None and self.fit_to_window:
                    self._rebuild_scaled_image()
                elif self.working_image is not None and self.scaled_image is not None:
                    vp = self.scrolled_image.viewport().size()
                    self.drawing_area.resize(
                        max(vp.width(), self.scaled_image.width() + 32),
                        max(vp.height(), self.scaled_image.height() + 32),
                    )
                else:
                    vp = self.scrolled_image.viewport().size()
                    self.drawing_area.resize(max(400, vp.width()), max(300, vp.height()))
            return False

        if event.type() == QEvent.Type.Wheel:
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                dy = event.angleDelta().y()
                if dy == 0:
                    dy = event.pixelDelta().y() * 2
                if dy != 0:
                    self._wheel_angle_accum += dy
                    if self._wheel_angle_accum >= 60:
                        self._wheel_angle_accum = 0
                        self.zoom_in()
                    elif self._wheel_angle_accum <= -60:
                        self._wheel_angle_accum = 0
                        self.zoom_out()
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def _widget_to_image_coords(self, wx: float, wy: float, clamp: bool = True) -> Tuple[int, int]:
        if self.scaled_image is None or self.working_image is None:
            return 0, 0
        ix, iy, img_w, img_h = self.drawing_area._image_draw_rect()
        img_w = max(1.0, img_w)
        img_h = max(1.0, img_h)
        src_w = max(1, self.working_image.width())
        src_h = max(1, self.working_image.height())
        scale_x = img_w / float(src_w)
        scale_y = img_h / float(src_h)
        px = int(round((wx - ix) / scale_x))
        py = int(round((wy - iy) / scale_y))
        if clamp:
            px = max(0, min(src_w, px))
            py = max(0, min(src_h, py))
        return px, py

    def _handle_mouse_double_click(self, event):
        if self.scaled_image is None or self.working_image is None:
            return
        if self.crop_mode and event.button() == Qt.MouseButton.LeftButton and self.crop_rect is not None:
            pos = event.position()
            px, py = self._widget_to_image_coords(pos.x(), pos.y(), clamp=False)
            cx, cy, cw, ch = self.crop_rect
            if cx <= px <= cx + cw and cy <= py <= cy + ch:
                self.apply_crop()

    def _handle_mouse_press(self, event):
        if self.scaled_image is None or self.working_image is None:
            return
        btn = event.button()
        pos = event.position()

        if self.crop_mode and btn == Qt.MouseButton.LeftButton:
            sx, sy = self._widget_to_image_coords(pos.x(), pos.y(), clamp=True)
            self._crop_selecting = True
            self._crop_start_px = (sx, sy)
            self.crop_rect = None
            self.drawing_area.update()
            self.crop_changed.emit()
            return

        if self.crop_mode and btn == Qt.MouseButton.RightButton:
            if self.crop_rect is not None:
                self.crop_rect = None
                self._crop_selecting = False
                self.drawing_area.update()
                self.crop_changed.emit()
            else:
                self.cancel_crop()
            return

        if btn in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._dragging = True
            self._drag_start_global = event.globalPosition().toPoint()
            self._hval_start = self.scrolled_image.horizontalScrollBar().value()
            self._vval_start = self.scrolled_image.verticalScrollBar().value()
            self._update_cursor()

    def _handle_mouse_release(self, event):
        btn = event.button()
        pos = event.position()

        if self._crop_selecting and btn == Qt.MouseButton.LeftButton:
            self._crop_selecting = False
            ex, ey = self._widget_to_image_coords(pos.x(), pos.y(), clamp=True)
            sx, sy = self._crop_start_px
            x0, x1 = min(sx, ex), max(sx, ex)
            y0, y1 = min(sy, ey), max(sy, ey)
            if (x1 - x0) >= 2 and (y1 - y0) >= 2:
                self.set_crop_selection(x0, y0, x1 - x0, y1 - y0)
            else:
                self.crop_rect = None
                self.drawing_area.update()
                self.crop_changed.emit()
            return

        if btn in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._dragging = False
            self._update_cursor()

    def _handle_mouse_move(self, event):
        pos = event.position()

        if self._crop_selecting and self.working_image is not None:
            ex, ey = self._widget_to_image_coords(pos.x(), pos.y(), clamp=True)
            sx, sy = self._crop_start_px
            x0, x1 = min(sx, ex), max(sx, ex)
            y0, y1 = min(sy, ey), max(sy, ey)
            if (x1 - x0) >= 1 and (y1 - y0) >= 1:
                self.set_crop_selection(x0, y0, x1 - x0, y1 - y0)
            return

        if self._dragging:
            cur = event.globalPosition().toPoint()
            dx = cur.x() - self._drag_start_global.x()
            dy = cur.y() - self._drag_start_global.y()
            hbar = self.scrolled_image.horizontalScrollBar()
            vbar = self.scrolled_image.verticalScrollBar()
            hbar.setValue(max(hbar.minimum(), min(self._hval_start - dx, hbar.maximum())))
            vbar.setValue(max(vbar.minimum(), min(self._vval_start - dy, vbar.maximum())))
            return

        if self.scaled_image is not None and self.working_image is not None:
            px, py = self._widget_to_image_coords(pos.x(), pos.y(), clamp=False)
            if 0 <= px < self.working_image.width() and 0 <= py < self.working_image.height():
                self.cursor_pixel.emit(px, py)
