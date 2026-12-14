#!/usr/bin/env python3
"""
ImagiPanel - Image, Vector, & Video Viewer Companion Application (Windows 11 Port)
With Retina Vision, Dark Neon Blue Theme, Native Windows 11 DWM Dark Title Bar,
Ctrl + Mouse Wheel Smooth Zooming, Native Qt6 Video Player (MP4, MKV, WebM, AVI,
MOV, FLV, WMV, MPEG, OGV), Animated GIF/WebP Playback, Crisp SVG Vector Scaling,
Interactive Neon Cropping with Undo, Folder Gallery Navigation, Drag-and-Drop,
and Translucent ImagiPanel Yoga-Pad Watermark.
"""

import html
import os
import sys

sys.dont_write_bytecode = True

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMimeData, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QKeySequence, QPainter, QPixmap, QShortcut, QTextOption
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabBar,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from canvas import MediaCanvas
from icons import make_svg_icon
from image_tools import MediaTools
from win11_integration import (
    APP_USER_MODEL_ID,
    apply_win11_dark_titlebar,
    open_in_pythonpanel_or_editor,
    reveal_in_explorer,
    set_app_user_model_id,
)


DARK_NEON_QSS = """
QMainWindow, QDialog, QWidget {
    background-color: #060911;
    color: #f1f5f9;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 9.5pt;
}

#headerBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #151e32, stop:1 #0f1626);
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 14px;
}

#headerTitle {
    color: #f8fafc;
    font-size: 11pt;
    font-weight: 700;
    background: transparent;
}

#headerSubtitle {
    color: #7dd3fc;
    font-size: 8.5pt;
    background: transparent;
}

QPushButton {
    background-color: rgba(255, 255, 255, 11);
    color: #e2e8f0;
    border: 1px solid rgba(255, 255, 255, 16);
    border-radius: 8px;
    padding: 5px 10px;
}

QPushButton:hover {
    background-color: rgba(56, 189, 248, 30);
    border-color: rgba(56, 189, 248, 120);
    color: #ffffff;
}

QPushButton:checked, QPushButton:pressed {
    background-color: #0284c7;
    border-color: rgba(56, 189, 248, 200);
    color: #ffffff;
}

QPushButton:disabled {
    background-color: rgba(255, 255, 255, 5);
    color: #475569;
    border-color: rgba(255, 255, 255, 8);
}

QPushButton[segment="left"] {
    border-top-right-radius: 0px;
    border-bottom-right-radius: 0px;
    border-right: 1px solid rgba(255, 255, 255, 12);
}

QPushButton[segment="mid"] {
    border-radius: 0px;
    border-right: 1px solid rgba(255, 255, 255, 12);
}

QPushButton[segment="right"] {
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
}

QPushButton#applyCropBtn {
    background-color: #0369a1;
    border-color: rgba(56, 189, 248, 180);
    color: #ffffff;
    font-weight: 600;
}

QPushButton#applyCropBtn:hover {
    background-color: #0284c7;
}

QTabWidget::pane {
    border: 1px solid rgba(255, 255, 255, 16);
    border-radius: 14px;
    background-color: #0a0e1a;
    margin-top: 6px;
}

QTabBar {
    background: transparent;
}

QTabBar::tab {
    background-color: rgba(255, 255, 255, 7);
    color: #94a3b8;
    padding: 6px 6px 6px 14px;
    margin: 0px 6px 0px 0px;
    border: 1px solid rgba(255, 255, 255, 10);
    border-radius: 9px;
    min-height: 20px;
}

QTabBar::tab:hover {
    background-color: rgba(255, 255, 255, 15);
    color: #e2e8f0;
    border-color: rgba(255, 255, 255, 24);
}

QTabBar::tab:selected {
    background-color: #162033;
    color: #f8fafc;
    border: 1px solid rgba(56, 189, 248, 95);
    font-weight: 600;
}

QToolButton#tabCloseBtn {
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 0px;
}

QToolButton#tabCloseBtn:hover {
    background-color: rgba(244, 63, 94, 55);
}

#infoSidebar {
    background-color: #101727;
    border: 1px solid rgba(255, 255, 255, 16);
    border-radius: 14px;
}

#infoSidebarTitle {
    color: #7dd3fc;
    font-weight: 700;
    letter-spacing: 0.8px;
    background: transparent;
}

#infoSidebarDetails {
    color: #e2e8f0;
    background-color: transparent;
    border: none;
    selection-background-color: #0284c7;
    selection-color: #ffffff;
}

#videoControlBar {
    background-color: rgba(16, 23, 39, 240);
    border: 1px solid rgba(255, 255, 255, 18);
    border-radius: 12px;
    margin: 8px 10px 10px 10px;
}

#statusBar {
    background-color: #0e1422;
    border: 1px solid rgba(255, 255, 255, 15);
    border-radius: 11px;
}

#statusBar QLabel {
    color: #94a3b8;
    font-size: 8.5pt;
    background: transparent;
}

QFrame[role="vsep"] {
    background-color: rgba(255, 255, 255, 22);
    max-width: 1px;
    min-width: 1px;
}

QSlider::groove:horizontal {
    background-color: #161f33;
    height: 6px;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background-color: #00f0ff;
    height: 6px;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background-color: #ffffff;
    border: 2px solid #00f0ff;
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 8px;
}

QMenu {
    background-color: #0f172a;
    color: #ffffff;
    border: 1px solid rgba(0, 240, 255, 110);
    padding: 6px 4px;
}

QMenu::item {
    padding: 6px 18px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: #0284c7;
    color: #ffffff;
}

QMenu::separator {
    height: 1px;
    background: rgba(56, 189, 248, 60);
    margin: 4px 10px;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 6px 2px 6px 0px;
}

QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 28);
    min-height: 28px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: rgba(56, 189, 248, 120);
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
    height: 0px;
}

QScrollBar:horizontal {
    background: #080b12;
    height: 10px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #1e2d4a;
    min-width: 28px;
    border-radius: 5px;
}

QScrollBar::handle:horizontal:hover {
    background: #0284c7;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
    width: 0px;
}

QToolTip {
    background-color: #0f172a;
    color: #ffffff;
    border: 1px solid #00f0ff;
    padding: 4px 6px;
}
"""


def _build_app_icon() -> QIcon:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    ico_path = os.path.join(base_dir, "imagipanel.ico")
    svg_path = os.path.join(base_dir, "imagipanel.svg")

    if os.path.isfile(ico_path):
        icon = QIcon(ico_path)
        if not icon.isNull():
            return icon

    icon = QIcon()
    if os.path.isfile(svg_path):
        try:
            with open(svg_path, "rb") as f:
                renderer = QSvgRenderer(QByteArray(f.read()))
            if renderer.isValid():
                for sz in (16, 24, 32, 48, 64, 128, 256):
                    img = QImage(sz, sz, QImage.Format.Format_ARGB32_Premultiplied)
                    img.fill(Qt.GlobalColor.transparent)
                    p = QPainter(img)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                    renderer.render(p, QRectF(0, 0, sz, sz))
                    p.end()
                    icon.addPixmap(QPixmap.fromImage(img))
        except Exception:
            pass
    return icon


def _make_vsep() -> QFrame:
    sep = QFrame()
    sep.setProperty("role", "vsep")
    sep.setFixedHeight(14)
    return sep


def _apply_floating_shadow(widget: QWidget, blur: int = 18, y_offset: int = 4, alpha: int = 110):
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, y_offset)
    shadow.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(shadow)


class FloatingTabBar(QTabBar):
    """Sleek pill tab bar with an explicitly padded, unclipped close button."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setElideMode(Qt.TextElideMode.ElideRight)

    def tabInserted(self, index: int):
        super().tabInserted(index)
        close_btn = QToolButton(self)
        close_btn.setObjectName("tabCloseBtn")
        close_btn.setIcon(make_svg_icon("close", "#cbd5e1", 12))
        close_btn.setIconSize(QSize(11, 11))
        close_btn.setFixedSize(18, 18)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("Close Tab (Ctrl+W)")
        close_btn.clicked.connect(lambda _=False, b=close_btn: self._emit_close_for_button(b))

        wrapper = QWidget(self)
        wrapper.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        lay = QHBoxLayout(wrapper)
        lay.setContentsMargins(4, 0, 8, 0)
        lay.setSpacing(0)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(close_btn)
        self.setTabButton(index, QTabBar.ButtonPosition.RightSide, wrapper)

    def _emit_close_for_button(self, btn: QToolButton):
        wrapper = btn.parentWidget()
        for i in range(self.count()):
            if self.tabButton(i, QTabBar.ButtonPosition.RightSide) is wrapper:
                self.tabCloseRequested.emit(i)
                return


class ImagiPanelWindow(QMainWindow):
    """Main Windows 11 application window for ImagiPanel."""

    APP_NAME = "ImagiPanel"
    APP_VERSION = "2.1 (Windows 11)"

    def __init__(self, initial_files=None):
        super().__init__()
        self.setWindowTitle(self.APP_NAME)
        self.resize(1140, 760)
        self.setAcceptDrops(True)

        self.folder_media = []
        self.folder_index = -1
        self.is_fullscreen = False
        self._dwm_applied = False
        self._syncing_crop_btn = False

        self.slideshow_timer = QTimer(self)
        self.slideshow_timer.setInterval(3000)
        self.slideshow_timer.timeout.connect(self._on_slideshow_tick)

        # Window & taskbar icon
        app_icon = _build_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)

        # Build UI
        self._build_ui()
        self._setup_shortcuts()
        self._center_on_screen()

        if initial_files:
            for f in initial_files:
                self.open_media_tab(f)
        if self.notebook_tabs.count() == 0:
            self.new_tab()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._dwm_applied:
            self._dwm_applied = apply_win11_dark_titlebar(int(self.winId()))

    def _center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            frame = self.frameGeometry()
            frame.moveCenter(geo.center())
            self.move(frame.topLeft())

    # --------------------------------------------------------------------------
    # UI Construction
    # --------------------------------------------------------------------------
    def _make_btn(
        self,
        text: str = "",
        icon_name: str = "",
        tooltip: str = "",
        checkable: bool = False,
        segment: str = "",
        fixed_width: int = 0,
    ) -> QPushButton:
        btn = QPushButton(text)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCheckable(checkable)
        btn.setFixedHeight(30)
        if fixed_width > 0:
            btn.setFixedWidth(fixed_width)
        if icon_name:
            btn.setIcon(make_svg_icon(icon_name))
            btn.setIconSize(QSize(16, 16))
        if tooltip:
            btn.setToolTip(tooltip)
        if segment:
            btn.setProperty("segment", segment)
        return btn

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        outer = QVBoxLayout(central)
        outer.setContentsMargins(14, 10, 14, 12)
        outer.setSpacing(10)

        outer.addWidget(self._build_header_bar())
        outer.addWidget(self._build_main_area(), 1)
        outer.addWidget(self._build_status_bar())

    def _build_header_bar(self) -> QWidget:
        hb = QWidget()
        hb.setObjectName("headerBar")
        hb.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        hb.setFixedHeight(52)
        _apply_floating_shadow(hb, blur=20, y_offset=4, alpha=115)
        layout = QHBoxLayout(hb)
        layout.setContentsMargins(14, 7, 14, 7)
        layout.setSpacing(8)

        # Left group: Open, Save As
        file_group = QHBoxLayout()
        file_group.setSpacing(0)
        btn_open = self._make_btn(
            icon_name="open",
            tooltip="Open Image or Video File (Ctrl+O)",
            segment="left",
            fixed_width=34,
        )
        btn_open.clicked.connect(self.on_open)
        file_group.addWidget(btn_open)

        self.btn_save_as = self._make_btn(
            icon_name="save",
            tooltip="Save / Export Image As (Ctrl+S / Ctrl+Shift+S)",
            segment="right",
            fixed_width=34,
        )
        self.btn_save_as.clicked.connect(self.on_save_as)
        file_group.addWidget(self.btn_save_as)
        layout.addLayout(file_group)

        # Folder Gallery Prev / Next
        nav_group = QHBoxLayout()
        nav_group.setSpacing(0)
        self.btn_prev_media = self._make_btn(
            icon_name="prev",
            tooltip="Previous Image / Video in Folder (PageUp)",
            segment="left",
            fixed_width=32,
        )
        self.btn_prev_media.clicked.connect(lambda: self.navigate_folder(-1))
        nav_group.addWidget(self.btn_prev_media)

        self.btn_next_media = self._make_btn(
            icon_name="next",
            tooltip="Next Image / Video in Folder (PageDown)",
            segment="right",
            fixed_width=32,
        )
        self.btn_next_media.clicked.connect(lambda: self.navigate_folder(1))
        nav_group.addWidget(self.btn_next_media)
        layout.addLayout(nav_group)

        # Transform Controls: Rotate CCW, Rotate CW, Flip H, Flip V
        self.transform_widget = QWidget()
        self.transform_widget.setStyleSheet("background: transparent;")
        t_layout = QHBoxLayout(self.transform_widget)
        t_layout.setContentsMargins(0, 0, 0, 0)
        t_layout.setSpacing(0)

        btn_rot_l = self._make_btn(
            icon_name="rotate_ccw",
            tooltip="Rotate Counter-Clockwise 90° (Ctrl+L)",
            segment="left",
            fixed_width=32,
        )
        btn_rot_l.clicked.connect(lambda: self._with_canvas(lambda c: c.rotate_ccw()))
        t_layout.addWidget(btn_rot_l)

        btn_rot_r = self._make_btn(
            icon_name="rotate_cw",
            tooltip="Rotate Clockwise 90° (Ctrl+R)",
            segment="mid",
            fixed_width=32,
        )
        btn_rot_r.clicked.connect(lambda: self._with_canvas(lambda c: c.rotate_cw()))
        t_layout.addWidget(btn_rot_r)

        btn_flip_h = self._make_btn(
            icon_name="flip_h",
            tooltip="Flip Horizontal (H)",
            segment="mid",
            fixed_width=32,
        )
        btn_flip_h.clicked.connect(lambda: self._with_canvas(lambda c: c.flip_horizontal()))
        t_layout.addWidget(btn_flip_h)

        btn_flip_v = self._make_btn(
            icon_name="flip_v",
            tooltip="Flip Vertical (V)",
            segment="right",
            fixed_width=32,
        )
        btn_flip_v.clicked.connect(lambda: self._with_canvas(lambda c: c.flip_vertical()))
        t_layout.addWidget(btn_flip_v)
        layout.addWidget(self.transform_widget)

        # Crop Controls: Crop Mode Toggle, Apply Crop, Cancel Crop, Undo Crop
        self.crop_widget = QWidget()
        self.crop_widget.setStyleSheet("background: transparent;")
        c_layout = QHBoxLayout(self.crop_widget)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(0)

        self.btn_crop = self._make_btn(
            text=" Crop",
            icon_name="crop",
            tooltip="Toggle Crop Tool — Drag on image to select region, Enter to apply, Esc to cancel (C)",
            checkable=True,
            segment="left",
        )
        self.btn_crop.toggled.connect(self._on_crop_toggle_clicked)
        c_layout.addWidget(self.btn_crop)

        self.btn_apply_crop = self._make_btn(
            text="✓ Apply",
            tooltip="Apply Selected Crop Region (Enter / Double-Click)",
            segment="mid",
        )
        self.btn_apply_crop.setObjectName("applyCropBtn")
        self.btn_apply_crop.clicked.connect(lambda: self._with_canvas(lambda c: c.apply_crop()))
        self.btn_apply_crop.setVisible(False)
        c_layout.addWidget(self.btn_apply_crop)

        self.btn_cancel_crop = self._make_btn(
            text="✕",
            tooltip="Cancel Crop Selection (Esc / Right-Click)",
            segment="mid",
            fixed_width=30,
        )
        self.btn_cancel_crop.clicked.connect(lambda: self._with_canvas(lambda c: c.cancel_crop()))
        self.btn_cancel_crop.setVisible(False)
        c_layout.addWidget(self.btn_cancel_crop)

        self.btn_undo_crop = self._make_btn(
            icon_name="undo",
            tooltip="Undo Last Crop (Ctrl+Z)",
            segment="right",
            fixed_width=32,
        )
        self.btn_undo_crop.clicked.connect(lambda: self._with_canvas(lambda c: c.undo_crop()))
        self.btn_undo_crop.setEnabled(False)
        c_layout.addWidget(self.btn_undo_crop)
        layout.addWidget(self.crop_widget)

        # Center Title & Live Subtitle
        title_col = QVBoxLayout()
        title_col.setContentsMargins(8, 0, 8, 0)
        title_col.setSpacing(0)

        self.lbl_header_title = QLabel(self.APP_NAME)
        self.lbl_header_title.setObjectName("headerTitle")
        self.lbl_header_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_col.addWidget(self.lbl_header_title)

        self.lbl_header_subtitle = QLabel("Image, Vector, & Video Viewer")
        self.lbl_header_subtitle.setObjectName("headerSubtitle")
        self.lbl_header_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_col.addWidget(self.lbl_header_subtitle)

        title_holder = QWidget()
        title_holder.setStyleSheet("background: transparent;")
        title_holder.setLayout(title_col)
        title_holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(title_holder, 1)

        # Right Retina Zoom Controls
        zoom_group = QHBoxLayout()
        zoom_group.setSpacing(0)

        btn_zoom_out = self._make_btn(
            icon_name="zoom_out",
            tooltip="Retina Zoom Out (Ctrl+- or Ctrl+Scroll Down)",
            segment="left",
            fixed_width=32,
        )
        btn_zoom_out.clicked.connect(lambda: self._with_canvas(lambda c: c.zoom_out()))
        zoom_group.addWidget(btn_zoom_out)

        self.btn_zoom_reset = self._make_btn(
            text="100%",
            tooltip="Actual Size 1:1 (Ctrl+0)",
            segment="mid",
            fixed_width=56,
        )
        self.btn_zoom_reset.clicked.connect(lambda: self._with_canvas(lambda c: c.zoom_actual_size()))
        zoom_group.addWidget(self.btn_zoom_reset)

        btn_fit = self._make_btn(
            text="Fit",
            tooltip="Fit Media to Window (F)",
            segment="mid",
            fixed_width=40,
        )
        btn_fit.clicked.connect(lambda: self._with_canvas(lambda c: c.set_fit_to_window(True)))
        zoom_group.addWidget(btn_fit)

        btn_zoom_in = self._make_btn(
            icon_name="zoom_in",
            tooltip="Retina Zoom In (Ctrl++ or Ctrl+Scroll Up)",
            segment="right",
            fixed_width=32,
        )
        btn_zoom_in.clicked.connect(lambda: self._with_canvas(lambda c: c.zoom_in()))
        zoom_group.addWidget(btn_zoom_in)
        layout.addLayout(zoom_group)

        # Info Sidebar Toggle
        self.btn_info = self._make_btn(
            text="Info",
            tooltip="Toggle Media Properties & Metadata Sidebar (I / F9)",
            checkable=True,
        )
        self.btn_info.toggled.connect(lambda checked: self.info_sidebar.setVisible(checked))
        layout.addWidget(self.btn_info)

        # Options Menu Button
        self.btn_menu = self._make_btn(
            icon_name="menu",
            tooltip="ImagiPanel Options & Tools",
            fixed_width=34,
        )
        self._options_menu = self._build_options_menu()
        self.btn_menu.clicked.connect(self._show_options_menu)
        layout.addWidget(self.btn_menu)

        return hb

    def _build_options_menu(self) -> QMenu:
        menu = QMenu(self)
        items = [
            ("Play / Pause Video (Space)", lambda: self._with_canvas(lambda c: c.toggle_video_playback())),
            ("Toggle Crop Tool (C)", self.on_toggle_crop_mode),
            ("Apply Active Crop Selection (Enter)", lambda: self._with_canvas(lambda c: c.apply_crop())),
            ("Undo Last Crop (Ctrl+Z)", lambda: self._with_canvas(lambda c: c.undo_crop())),
            None,
            ("Copy Image to Clipboard (Ctrl+C)", self.on_copy_image),
            ("Reveal in File Explorer (Ctrl+Shift+E)", self.on_reveal_in_explorer),
            ("Toggle Fullscreen Mode (F11)", self.toggle_fullscreen),
            ("Toggle Slideshow (F5)", self.toggle_slideshow),
            ("Toggle Transparency Checkerboard (B)", self.toggle_checkerboard),
            None,
            ("Inspect SVG Source in PythonPanel / Editor...", self.on_open_in_pythonpanel),
            ("About ImagiPanel", self.on_about),
        ]
        for entry in items:
            if entry is None:
                menu.addSeparator()
                continue
            label_text, callback = entry
            act = QAction(label_text, self)
            act.triggered.connect(lambda _checked=False, fn=callback: fn())
            menu.addAction(act)
        return menu

    def _show_options_menu(self):
        pos = self.btn_menu.mapToGlobal(self.btn_menu.rect().bottomRight())
        pos.setX(pos.x() - self._options_menu.sizeHint().width())
        self._options_menu.exec(pos)

    def _build_main_area(self) -> QWidget:
        container = QWidget()
        hbox = QHBoxLayout(container)
        hbox.setContentsMargins(0, 0, 0, 0)
        hbox.setSpacing(10)

        self.notebook_tabs = QTabWidget()
        self.notebook_tabs.setTabBar(FloatingTabBar(self.notebook_tabs))
        self.notebook_tabs.setTabsClosable(True)
        self.notebook_tabs.setMovable(True)
        self.notebook_tabs.setDocumentMode(False)
        self.notebook_tabs.setUsesScrollButtons(True)
        self.notebook_tabs.currentChanged.connect(self._on_tab_switched)
        self.notebook_tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        hbox.addWidget(self.notebook_tabs, 1)

        # Right Sidebar: Media Metadata & Properties
        self.info_sidebar = QWidget()
        self.info_sidebar.setObjectName("infoSidebar")
        self.info_sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.info_sidebar.setFixedWidth(275)
        side_layout = QVBoxLayout(self.info_sidebar)
        side_layout.setContentsMargins(14, 14, 14, 14)
        side_layout.setSpacing(10)

        lbl_info_title = QLabel("MEDIA METADATA")
        lbl_info_title.setObjectName("infoSidebarTitle")
        side_layout.addWidget(lbl_info_title)

        self.lbl_meta_details = QTextEdit()
        self.lbl_meta_details.setObjectName("infoSidebarDetails")
        self.lbl_meta_details.setReadOnly(True)
        self.lbl_meta_details.setFrameShape(QFrame.Shape.NoFrame)
        self.lbl_meta_details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.lbl_meta_details.setPlainText("No media loaded.")
        side_layout.addWidget(self.lbl_meta_details, 1)

        self.info_sidebar.setVisible(False)
        hbox.addWidget(self.info_sidebar)

        return container

    def _build_status_bar(self) -> QWidget:
        sb = QWidget()
        sb.setObjectName("statusBar")
        sb.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        sb.setFixedHeight(32)
        _apply_floating_shadow(sb, blur=14, y_offset=2, alpha=95)
        layout = QHBoxLayout(sb)
        layout.setContentsMargins(14, 2, 14, 2)
        layout.setSpacing(10)

        self.lbl_dimensions = QLabel("Ready")
        layout.addWidget(self.lbl_dimensions)
        layout.addWidget(_make_vsep())

        self.lbl_folder_pos = QLabel("0 / 0 in folder")
        layout.addWidget(self.lbl_folder_pos)
        layout.addWidget(_make_vsep())

        self.lbl_pixel_pos = QLabel("X: 0, Y: 0")
        layout.addWidget(self.lbl_pixel_pos)

        layout.addStretch(1)

        self.lbl_format = QLabel("SVG / PNG / JPEG / GIF / MP4 / MKV / WEBM")
        layout.addWidget(self.lbl_format)
        layout.addWidget(_make_vsep())

        self.lbl_zoom = QLabel("Retina: 100%")
        layout.addWidget(self.lbl_zoom)

        return sb

    # --------------------------------------------------------------------------
    # Drag-and-Drop from Windows File Explorer
    # --------------------------------------------------------------------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event):
        if not event.mimeData().hasUrls():
            return
        opened_any = False
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            local_path = url.toLocalFile()
            if os.path.isdir(local_path):
                media_files = MediaTools.list_directory_media(local_path)
                if media_files:
                    self.open_media_tab(media_files[0])
                    opened_any = True
            elif os.path.isfile(local_path):
                self.open_media_tab(local_path)
                opened_any = True
        if opened_any:
            event.acceptProposedAction()

    # --------------------------------------------------------------------------
    # Tab & Folder Gallery Management
    # --------------------------------------------------------------------------
    def new_tab(self, file_path=None) -> MediaCanvas:
        canvas = MediaCanvas(file_path=file_path)
        canvas.zoom_changed.connect(lambda pct, c=canvas: self._on_zoom_changed(c, pct))
        canvas.media_loaded.connect(lambda c=canvas: self._sync_ui_to_canvas(c))
        canvas.cursor_pixel.connect(lambda px, py, c=canvas: self._on_cursor_pixel(c, px, py))
        canvas.crop_changed.connect(lambda c=canvas: self._sync_crop_ui(c))
        canvas.media_error.connect(lambda err: self._show_error(f"Media playback error:\n{err}"))

        title = os.path.basename(canvas.file_path) if canvas.file_path else "Canvas"
        idx = self.notebook_tabs.addTab(canvas, title)
        self.notebook_tabs.setCurrentIndex(idx)
        self._sync_ui_to_canvas(canvas)
        return canvas

    def open_media_tab(self, file_path: str):
        abs_target = os.path.abspath(os.path.expanduser(file_path))
        for i in range(self.notebook_tabs.count()):
            existing = self.notebook_tabs.widget(i)
            if isinstance(existing, MediaCanvas) and existing.file_path:
                if os.path.normcase(os.path.abspath(existing.file_path)) == os.path.normcase(abs_target):
                    self.notebook_tabs.setCurrentIndex(i)
                    return existing

        cur = self.get_current_canvas()
        if cur and cur.file_path is None:
            try:
                cur.load_media(abs_target)
                self._sync_ui_to_canvas(cur)
                return cur
            except Exception as e:
                self._show_error(f"Could not open media file:\n{e}")
                return cur

        try:
            return self.new_tab(abs_target)
        except Exception as e:
            self._show_error(f"Could not open media file:\n{e}")
            return cur

    def _on_tab_close_requested(self, index: int):
        widget = self.notebook_tabs.widget(index)
        if isinstance(widget, MediaCanvas):
            self.close_tab(widget)

    def close_tab(self, canvas: MediaCanvas = None):
        target = canvas or self.get_current_canvas()
        if not target:
            return
        target.cleanup()
        idx = self.notebook_tabs.indexOf(target)
        if idx >= 0:
            self.notebook_tabs.removeTab(idx)
            target.deleteLater()
        if self.notebook_tabs.count() == 0:
            self.new_tab()

    def get_current_canvas(self) -> MediaCanvas:
        w = self.notebook_tabs.currentWidget()
        return w if isinstance(w, MediaCanvas) else None

    def _with_canvas(self, fn):
        c = self.get_current_canvas()
        if c:
            fn(c)
            self._sync_ui_to_canvas(c)

    def _on_tab_switched(self, _index: int):
        c = self.get_current_canvas()
        if c:
            self._sync_ui_to_canvas(c)

    def _sync_ui_to_canvas(self, canvas: MediaCanvas):
        if not canvas:
            return
        idx = self.notebook_tabs.indexOf(canvas)
        if idx >= 0:
            tab_title = os.path.basename(canvas.file_path) if canvas.file_path else "Canvas"
            self.notebook_tabs.setTabText(idx, tab_title)
            if canvas.file_path:
                self.notebook_tabs.setTabToolTip(idx, canvas.file_path)

        if canvas != self.get_current_canvas():
            return

        has_img = canvas.working_image is not None and not canvas.working_image.isNull()
        self.transform_widget.setEnabled(not canvas.is_video and has_img)
        self.crop_widget.setEnabled(not canvas.is_video and has_img)
        self.btn_save_as.setEnabled(not canvas.is_video and has_img)
        self._sync_crop_ui(canvas)

        if canvas.file_path and canvas.metadata:
            m = canvas.metadata
            self.setWindowTitle(f"{m.filename} — {self.APP_NAME}")
            if m.is_video:
                dim_part = f"{m.width} × {m.height} px  |  " if m.width > 0 and m.height > 0 else ""
                dur_part = f"{m.duration_human}  |  " if m.duration_sec > 0 else ""
                self.lbl_header_subtitle.setText(f"{m.filename}  —  Video ({m.format_name})  ({m.file_size_human})")
                self.lbl_dimensions.setText(f"Video: {dim_part}{dur_part}{m.file_size_human}")
                self.lbl_format.setText(f"{m.format_name} Video  |  {m.mime_type}")
            else:
                w = canvas.working_image.width() if has_img else m.width
                h = canvas.working_image.height() if has_img else m.height
                self.lbl_header_subtitle.setText(f"{m.filename}  —  {w} × {h} px  ({m.file_size_human})")
                self.lbl_dimensions.setText(f"{w} × {h} px  ({m.aspect_ratio_str})  |  {m.file_size_human}")
                anim_tag = " [Animated]" if m.is_animated else (" [Vector]" if m.is_vector else "")
                self.lbl_format.setText(f"{m.format_name}{anim_tag}  |  {'RGBA' if m.has_alpha else 'RGB'}")

            # Update folder list (case-insensitive path matching on Windows)
            self.folder_media = MediaTools.list_directory_media(canvas.file_path)
            target_norm = os.path.normcase(os.path.abspath(canvas.file_path))
            self.folder_index = -1
            for i, p in enumerate(self.folder_media):
                if os.path.normcase(os.path.abspath(p)) == target_norm:
                    self.folder_index = i
                    break
            if self.folder_index >= 0:
                self.lbl_folder_pos.setText(f"{self.folder_index + 1} / {len(self.folder_media)} in folder")
            else:
                self.lbl_folder_pos.setText("1 / 1 in folder")

            has_siblings = len(self.folder_media) > 1
            self.btn_prev_media.setEnabled(has_siblings)
            self.btn_next_media.setEnabled(has_siblings)

            w_disp = canvas.working_image.width() if has_img else m.width
            h_disp = canvas.working_image.height() if has_img else m.height
            extra_line = (
                f"<b>Duration:</b> {m.duration_human}<br>"
                if m.is_video
                else (
                    f"<b>Color Channels:</b> {'RGBA (Alpha)' if m.has_alpha else 'RGB'} ({m.bits_per_sample}-bit)<br>"
                    f"<b>Rotation:</b> {canvas.rotation_angle}°<br>"
                )
            )
            media_type = "Video" if m.is_video else ("Vector Image" if m.is_vector else "Raster Image")
            meta_html = (
                f"<b>File:</b> {html.escape(m.filename)}<br>"
                f"<b>Type:</b> {media_type}<br>"
                f"<b>Format:</b> {html.escape(m.format_name)} ({html.escape(m.mime_type)})<br>"
                f"<b>Dimensions:</b> {w_disp} × {h_disp} px<br>"
                f"<b>Aspect Ratio:</b> {m.aspect_ratio_str}<br>"
                f"<b>File Size:</b> {m.file_size_human} ({m.file_size_bytes:,} bytes)<br>"
                f"{extra_line}"
                f"<b>Modified:</b> {html.escape(m.modified_str)}<br><br>"
                f"<b>Path:</b><br><span style='color:#94a3b8; font-size:8.5pt;'>{html.escape(m.file_path)}</span>"
            )
            self.lbl_meta_details.setHtml(meta_html)
        else:
            self.setWindowTitle(self.APP_NAME)
            self.lbl_header_subtitle.setText("Image, Vector, & Video Viewer")
            self.lbl_dimensions.setText("No media loaded")
            self.lbl_folder_pos.setText("0 / 0 in folder")
            self.btn_prev_media.setEnabled(False)
            self.btn_next_media.setEnabled(False)
            self.lbl_meta_details.setPlainText(
                "Open or drop an image (.svg, .png, .jpg, .gif, .webp, .heic, .avif) "
                "or video (.mp4, .mkv, .webm, .avi, .mov) to inspect its metadata."
            )

        pct = canvas.get_zoom_percent()
        mode_str = " (Fit)" if canvas.fit_to_window else ""
        self.lbl_zoom.setText(f"Retina: {pct}%{mode_str}")
        self.btn_zoom_reset.setText(f"{pct}%")

    def navigate_folder(self, delta: int):
        canvas = self.get_current_canvas()
        if not canvas or not self.folder_media:
            return
        n = len(self.folder_media)
        if n <= 1:
            return
        self.folder_index = (self.folder_index + delta) % n
        target_path = self.folder_media[self.folder_index]
        try:
            canvas.load_media(target_path)
            self._sync_ui_to_canvas(canvas)
        except Exception as e:
            self._show_error(f"Could not load media:\n{e}")

    def _on_zoom_changed(self, canvas: MediaCanvas, pct: int):
        if canvas == self.get_current_canvas():
            mode_str = " (Fit)" if canvas.fit_to_window else ""
            self.lbl_zoom.setText(f"Retina: {pct}%{mode_str}")
            self.btn_zoom_reset.setText(f"{pct}%")

    def _on_cursor_pixel(self, canvas: MediaCanvas, px: int, py: int):
        if canvas == self.get_current_canvas():
            if canvas.crop_rect is not None:
                cx, cy, cw, ch = canvas.crop_rect
                self.lbl_pixel_pos.setText(f"Crop: {cw}×{ch} @ ({cx},{cy})  |  X: {px}, Y: {py}")
            elif canvas.crop_mode:
                self.lbl_pixel_pos.setText(f"Crop Mode (drag to select)  |  X: {px}, Y: {py}")
            else:
                self.lbl_pixel_pos.setText(f"X: {px}, Y: {py}")

    def _on_crop_toggle_clicked(self, checked: bool):
        if self._syncing_crop_btn:
            return
        canvas = self.get_current_canvas()
        if canvas:
            canvas.set_crop_mode(checked)

    def on_toggle_crop_mode(self):
        canvas = self.get_current_canvas()
        if canvas and not canvas.is_video and canvas.working_image is not None:
            canvas.set_crop_mode(not canvas.crop_mode)

    def _sync_crop_ui(self, canvas: MediaCanvas):
        if canvas != self.get_current_canvas():
            return
        self._syncing_crop_btn = True
        try:
            self.btn_crop.setChecked(bool(canvas.crop_mode))
        finally:
            self._syncing_crop_btn = False

        has_rect = canvas.crop_rect is not None
        self.btn_apply_crop.setVisible(has_rect)
        self.btn_cancel_crop.setVisible(bool(canvas.crop_mode) or has_rect)
        self.btn_undo_crop.setEnabled(canvas.can_undo_crop())

        if has_rect:
            cx, cy, cw, ch = canvas.crop_rect
            self.lbl_pixel_pos.setText(f"Crop: {cw}×{ch} @ ({cx},{cy}) [Enter to Apply, Esc to Cancel]")
        elif canvas.crop_mode:
            self.lbl_pixel_pos.setText("Crop Mode: Drag on image to select region [Esc to Cancel]")

    # --------------------------------------------------------------------------
    # Dialogs & Companion Actions
    # --------------------------------------------------------------------------
    def on_open(self):
        all_media_exts = " ".join(f"*{e}" for e in sorted(MediaTools.SUPPORTED_EXTENSIONS))
        img_exts = " ".join(f"*{e}" for e in sorted(MediaTools.IMAGE_EXTENSIONS))
        vid_exts = " ".join(f"*{e}" for e in sorted(MediaTools.VIDEO_EXTENSIONS))

        filters = ";;".join(
            [
                f"All Supported Images & Videos ({all_media_exts})",
                f"Images & Vectors ({img_exts})",
                f"Videos ({vid_exts})",
                "All Files (*.*)",
            ]
        )
        cur = self.get_current_canvas()
        start_dir = os.path.dirname(cur.file_path) if (cur and cur.file_path) else os.path.expanduser("~")
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Open Image or Video in ImagiPanel",
            start_dir,
            filters,
        )
        for p in paths:
            if p:
                self.open_media_tab(p)

    def on_save_as(self):
        canvas = self.get_current_canvas()
        if not canvas or canvas.working_image is None or canvas.working_image.isNull():
            return
        if canvas.file_path:
            base = os.path.splitext(os.path.basename(canvas.file_path))[0] + ".png"
            default_path = os.path.join(os.path.dirname(canvas.file_path), base)
        else:
            default_path = os.path.join(os.path.expanduser("~"), "image.png")

        filters = ";;".join(
            [
                "PNG Image (*.png)",
                "JPEG Image (*.jpg *.jpeg)",
                "WebP Image (*.webp)",
                "BMP Image (*.bmp)",
                "TIFF Image (*.tiff *.tif)",
                "Windows Icon (*.ico)",
                "All Files (*.*)",
            ]
        )
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save / Export Image As",
            default_path,
            filters,
        )
        if out_path:
            try:
                canvas.save_image(out_path)
            except Exception as e:
                self._show_error(f"Could not save image:\n{e}")

    def _build_clipboard_mime(self, img: QImage) -> QMimeData:
        mime = QMimeData()
        std_img = img.convertToFormat(QImage.Format.Format_ARGB32)
        mime.setImageData(std_img)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        if std_img.save(buf, "PNG"):
            mime.setData("image/png", ba)
        buf.close()
        return mime

    def on_copy_image(self):
        canvas = self.get_current_canvas()
        if canvas and canvas.working_image is not None and not canvas.working_image.isNull():
            mime = self._build_clipboard_mime(canvas.working_image)
            QApplication.clipboard().setMimeData(mime)

    def on_reveal_in_explorer(self):
        canvas = self.get_current_canvas()
        if not canvas or not canvas.file_path:
            return
        try:
            reveal_in_explorer(canvas.file_path)
        except Exception as e:
            self._show_error(f"Could not open File Explorer:\n{e}")

    def toggle_checkerboard(self):
        canvas = self.get_current_canvas()
        if canvas:
            canvas.show_checkerboard = not canvas.show_checkerboard
            canvas.drawing_area.update()

    def toggle_fullscreen(self):
        if self.is_fullscreen or self.isFullScreen():
            self.showNormal()
            self.is_fullscreen = False
        else:
            self.showFullScreen()
            self.is_fullscreen = True

    def toggle_slideshow(self):
        if self.slideshow_timer.isActive():
            self.slideshow_timer.stop()
        else:
            self.slideshow_timer.start()

    def _on_slideshow_tick(self):
        if not self.folder_media or len(self.folder_media) <= 1:
            self.slideshow_timer.stop()
            return
        self.navigate_folder(1)

    def on_open_in_pythonpanel(self):
        canvas = self.get_current_canvas()
        target = canvas.file_path if (canvas and canvas.file_path) else None
        try:
            open_in_pythonpanel_or_editor(target)
        except Exception as e:
            self._show_error(f"Could not launch source editor:\n{e}")

    def on_about(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"About {self.APP_NAME}")
        dlg.setFixedWidth(440)
        apply_win11_dark_titlebar(int(dlg.winId()))

        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        wm = MediaCanvas._get_watermark_pixmap()
        if wm is not None and not wm.isNull():
            lbl_logo = QLabel()
            lbl_logo.setPixmap(wm.scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(lbl_logo)

        lbl_title = QLabel(f"<b>{self.APP_NAME}</b>  v{self.APP_VERSION}")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_title.setStyleSheet("font-size: 13pt; color: #ffffff;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel(
            "Retina Image, Vector, & Video Viewer for Windows 11.<br><br>"
            "Supports SVG, SVGZ, PNG, JPEG, Animated GIF, WebP, HEIC, AVIF, BMP, TIFF, ICO, "
            "MP4, MKV, WebM, AVI, MOV, FLV, WMV, MPEG, and OGV with native Qt6 video playback, "
            "Ctrl + Scroll Wheel Retina zooming (10%–800%), interactive neon cropping with undo, "
            "and Windows 11 File Explorer integration."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_desc.setStyleSheet("color: #bae6fd;")
        layout.addWidget(lbl_desc)

        btn_ok = QPushButton("Close")
        btn_ok.setFixedWidth(100)
        btn_ok.clicked.connect(dlg.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(btn_ok)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        dlg.exec()

    def _show_error(self, msg: str):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("ImagiPanel Error")
        box.setText("ImagiPanel Error")
        box.setInformativeText(str(msg))
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        apply_win11_dark_titlebar(int(box.winId()))
        box.exec()

    # --------------------------------------------------------------------------
    # Keyboard Shortcuts
    # --------------------------------------------------------------------------
    def _setup_shortcuts(self):
        bindings = [
            ("Ctrl+O", self.on_open),
            ("Ctrl+S", self.on_save_as),
            ("Ctrl+Shift+S", self.on_save_as),
            ("Ctrl+C", self.on_copy_image),
            ("Ctrl+Shift+E", self.on_reveal_in_explorer),
            ("Ctrl+Z", lambda: self._with_canvas(lambda c: c.undo_crop())),
            ("Ctrl+T", lambda: self.new_tab()),
            ("Ctrl+W", lambda: self.close_tab()),
            ("Ctrl+Q", self.close),
            ("Ctrl+R", lambda: self._with_canvas(lambda c: c.rotate_cw())),
            ("Ctrl+L", lambda: self._with_canvas(lambda c: c.rotate_ccw())),
            ("Ctrl++", lambda: self._with_canvas(lambda c: c.zoom_in())),
            ("Ctrl+=", lambda: self._with_canvas(lambda c: c.zoom_in())),
            ("Ctrl+-", lambda: self._with_canvas(lambda c: c.zoom_out())),
            ("Ctrl+0", lambda: self._with_canvas(lambda c: c.zoom_actual_size())),
            ("F11", self.toggle_fullscreen),
            ("F5", self.toggle_slideshow),
            ("F9", lambda: self.btn_info.setChecked(not self.btn_info.isChecked())),
        ]
        self._shortcuts = []
        for seq, cb in bindings:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(cb)
            self._shortcuts.append(sc)

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        canvas = self.get_current_canvas()

        if mods == Qt.KeyboardModifier.NoModifier:
            if key == Qt.Key.Key_Space:
                if canvas and canvas.is_video:
                    canvas.toggle_video_playback()
                else:
                    self.navigate_folder(1)
                event.accept()
                return
            if key == Qt.Key.Key_PageUp:
                self.navigate_folder(-1)
                event.accept()
                return
            if key == Qt.Key.Key_PageDown:
                self.navigate_folder(1)
                event.accept()
                return
            if key == Qt.Key.Key_Left:
                if canvas and canvas.is_video:
                    canvas.seek_relative(-5.0)
                else:
                    self.navigate_folder(-1)
                event.accept()
                return
            if key == Qt.Key.Key_Right:
                if canvas and canvas.is_video:
                    canvas.seek_relative(5.0)
                else:
                    self.navigate_folder(1)
                event.accept()
                return
            if key == Qt.Key.Key_M and canvas and canvas.is_video:
                canvas.toggle_mute()
                event.accept()
                return
            if key == Qt.Key.Key_L and canvas and canvas.is_video:
                canvas.toggle_loop()
                event.accept()
                return
            if key == Qt.Key.Key_F:
                self._with_canvas(lambda c: c.set_fit_to_window(not c.fit_to_window))
                event.accept()
                return
            if key == Qt.Key.Key_C:
                self.on_toggle_crop_mode()
                event.accept()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and canvas and canvas.crop_rect is not None:
                self._with_canvas(lambda c: c.apply_crop())
                event.accept()
                return
            if key == Qt.Key.Key_Escape:
                if canvas and (canvas.crop_mode or canvas.crop_rect is not None):
                    self._with_canvas(lambda c: c.cancel_crop())
                    event.accept()
                    return
                if self.is_fullscreen or self.isFullScreen():
                    self.toggle_fullscreen()
                    event.accept()
                    return
            if key == Qt.Key.Key_H:
                self._with_canvas(lambda c: c.flip_horizontal())
                event.accept()
                return
            if key == Qt.Key.Key_V:
                self._with_canvas(lambda c: c.flip_vertical())
                event.accept()
                return
            if key == Qt.Key.Key_B:
                self.toggle_checkerboard()
                event.accept()
                return
            if key == Qt.Key.Key_I:
                self.btn_info.setChecked(not self.btn_info.isChecked())
                event.accept()
                return

        super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.slideshow_timer.isActive():
            self.slideshow_timer.stop()
        for i in range(self.notebook_tabs.count()):
            w = self.notebook_tabs.widget(i)
            if isinstance(w, MediaCanvas):
                w.cleanup()
        super().closeEvent(event)


def create_application(argv=None) -> QApplication:
    """Configure Windows 11 HiDPI & AppUserModelID and return the QApplication instance."""
    set_app_user_model_id(APP_USER_MODEL_ID)
    app = QApplication.instance()
    if app is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        app = QApplication(argv if argv is not None else sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("ImagiPanel")
    app.setApplicationDisplayName("ImagiPanel")
    app.setOrganizationName("KyleDean")
    app.setStyleSheet(DARK_NEON_QSS)
    icon = _build_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    return app


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    app = create_application(sys.argv if argv is None else ["imagipanel.py", *args])
    initial_files = [
        os.path.abspath(f) for f in args if f and not f.startswith("-")
    ]
    win = ImagiPanelWindow(initial_files=initial_files)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
