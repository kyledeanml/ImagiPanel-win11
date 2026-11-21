#!/usr/bin/env python3
"""
ImagiPanel - High-DPI Cairo Image, Vector, & GStreamer Video Canvas Component
Provides smooth Retina zooming (10% to 800%), Ctrl + Mouse Wheel zoom,
click-and-drag panning, animated GIF playback, SVG vector re-rasterization,
native GStreamer video playback (MP4, MKV, WebM, AVI, MOV, FLV, WMV, MPEG, OGV)
with timeline scrubbing, volume/mute, loop & playback speed controls,
and the translucent ImagiPanel yoga-pad watermark.
"""

import math
import os
import stat
import tempfile
import cairo
import gi

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')

from gi.repository import Gtk, Gdk, GdkPixbuf, GLib, GObject
from image_tools import MediaTools, MediaMetadata

try:
    gi.require_version('Gst', '1.0')
    from gi.repository import Gst
    Gst.init(None)
    HAS_GSTREAMER = True
except Exception:
    HAS_GSTREAMER = False


class MediaCanvas(Gtk.Box):
    """
    Retina-optimized image, vector, and video canvas widget with:
    - Translucent ImagiPanel watermark (darker-blue open human profile with wispy lines on a yoga pad)
    - Ctrl + Mouse Wheel smooth zooming (10% to 800%)
    - Fit-to-Window & 1:1 Actual Pixels modes
    - Click-and-drag panning
    - Animated GIF playback via GdkPixbufAnimationIter
    - Crisp SVG vector re-rendering at high zoom levels
    - Native GStreamer video player (`gtksink` + `playbin`) for MP4, MKV, WebM, AVI, MOV, etc.
    """

    __gsignals__ = {
        'zoom-changed': (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        'media-loaded': (GObject.SignalFlags.RUN_FIRST, None, ()),
        'cursor-pixel': (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        'crop-changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    ZOOM_STEPS = [
        0.10, 0.15, 0.20, 0.25, 0.33, 0.50, 0.67, 0.75, 0.90,
        1.00,
        1.10, 1.25, 1.50, 1.75, 2.00, 2.50, 3.00, 4.00, 5.00, 6.00, 8.00
    ]
    DEFAULT_ZOOM_INDEX = 9  # 1.00 (100%)
    MAX_IMAGE_FILE_BYTES = 250 * 1024 * 1024  # 250 MB safety limit for still/animated images
    MAX_SOURCE_DIMENSION = 16384              # Max single raster dimension (px)
    MAX_SOURCE_PIXELS = 100_000_000           # 100 MP decompression-bomb cap
    MAX_SCALED_DIMENSION = 8192               # Max zoomed pixbuf dimension (px)
    MAX_SCALED_PIXELS = 36_000_000            # Max zoomed pixbuf area (~144 MB RGBA cap)
    _watermark_pixbuf = None
    _watermark_loaded = False

    def __init__(self, file_path: str = None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        self.file_path = None
        self.orig_pixbuf = None
        self.working_pixbuf = None
        self.scaled_pixbuf = None
        self.metadata: MediaMetadata = None

        # Animated GIF state
        self.animation = None
        self.anim_iter = None
        self._anim_timeout_id = None
        self.is_animated = False

        # Video state (GStreamer)
        self.is_video = False
        self.playbin = None
        self.gtksink = None
        self.video_widget = None
        self.video_playing = False
        self.video_loop = False
        self.video_duration_ns = 0
        self._video_tick_id = None
        self._updating_slider = False
        self._bus_watch_added = False

        # View state
        self.zoom_index = self.DEFAULT_ZOOM_INDEX
        self.fit_to_window = True
        self.show_checkerboard = True
        self.rotation_angle = 0  # 0, 90, 180, 270
        self.flipped_h = False
        self.flipped_v = False
        self._last_scroll_zoom_time = 0

        # Panning state
        self._dragging = False
        self._drag_start_x = 0.0
        self._drag_start_y = 0.0
        self._hadj_start = 0.0
        self._vadj_start = 0.0

        # Cropping state
        self.crop_mode = False
        self.crop_rect = None  # Optional[Tuple[int, int, int, int]] -> (x, y, w, h) in working_pixbuf coords
        self._crop_selecting = False
        self._crop_start_px = (0, 0)
        self._crop_undo_stack = []

        # Stack switching between 'image' and 'video'
        self.mode_stack = Gtk.Stack()
        self.mode_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.mode_stack.set_transition_duration(80)
        self.pack_start(self.mode_stack, True, True, 0)

        # 1. Image & Vector Scrolled Canvas
        self.scrolled_image = Gtk.ScrolledWindow()
        self.scrolled_image.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scrolled_image.set_shadow_type(Gtk.ShadowType.NONE)

        self.drawing_area = Gtk.DrawingArea()
        self.drawing_area.set_can_focus(True)
        self.scrolled_image.add(self.drawing_area)
        self.mode_stack.add_named(self.scrolled_image, "image")

        # 2. Video Player View (GStreamer gtksink + Media Control Bar)
        self._build_video_view()

        self._setup_events()
        self.show_all()
        self.mode_stack.set_visible_child_name("image")

        if file_path and os.path.isfile(os.path.expanduser(file_path)):
            self.load_media(os.path.abspath(os.path.expanduser(file_path)))

    def _build_video_view(self):
        self.video_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        self.video_scrolled = Gtk.ScrolledWindow()
        self.video_scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.video_scrolled.set_shadow_type(Gtk.ShadowType.NONE)

        self.video_stage = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        if HAS_GSTREAMER:
            try:
                self.playbin = Gst.ElementFactory.make("playbin", "player")
                self.gtksink = Gst.ElementFactory.make("gtksink", "sink")
                if self.playbin and self.gtksink:
                    self.playbin.set_property("video-sink", self.gtksink)
                    self.video_widget = self.gtksink.get_property("widget")
                    if self.video_widget:
                        self.video_widget.set_hexpand(True)
                        self.video_widget.set_vexpand(True)
                        self.video_stage.pack_start(self.video_widget, True, True, 0)

                    bus = self.playbin.get_bus()
                    bus.add_signal_watch()
                    self._bus_watch_added = True
                    bus.connect("message::eos", self._on_gst_eos)
                    bus.connect("message::error", self._on_gst_error)
                    bus.connect("message::async-done", self._on_gst_async_done)
            except Exception:
                self.playbin = None

        if self.video_widget is None:
            lbl_fallback = Gtk.Label(label="Video playback requires GStreamer gtksink.")
            self.video_stage.pack_start(lbl_fallback, True, True, 0)

        self.video_scrolled.add(self.video_stage)
        self.video_box.pack_start(self.video_scrolled, True, True, 0)

        # Video Transport & Timeline Control Bar
        ctrl_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ctrl_bar.set_margin_start(12)
        ctrl_bar.set_margin_end(12)
        ctrl_bar.set_margin_top(6)
        ctrl_bar.set_margin_bottom(6)

        self.btn_vid_play = Gtk.Button.new_from_icon_name("media-playback-start-symbolic", Gtk.IconSize.BUTTON)
        self.btn_vid_play.set_tooltip_text("Play / Pause Video (Space)")
        self.btn_vid_play.connect("clicked", lambda b: self.toggle_video_playback())
        ctrl_bar.pack_start(self.btn_vid_play, False, False, 0)

        btn_vid_stop = Gtk.Button.new_from_icon_name("media-playback-stop-symbolic", Gtk.IconSize.BUTTON)
        btn_vid_stop.set_tooltip_text("Stop & Rewind Video")
        btn_vid_stop.connect("clicked", lambda b: self.stop_video(rewind=True))
        ctrl_bar.pack_start(btn_vid_stop, False, False, 0)

        btn_seek_back = Gtk.Button.new_from_icon_name("media-seek-backward-symbolic", Gtk.IconSize.BUTTON)
        btn_seek_back.set_tooltip_text("Seek Backward 5s")
        btn_seek_back.connect("clicked", lambda b: self.seek_relative(-5.0))
        ctrl_bar.pack_start(btn_seek_back, False, False, 0)

        btn_seek_fwd = Gtk.Button.new_from_icon_name("media-seek-forward-symbolic", Gtk.IconSize.BUTTON)
        btn_seek_fwd.set_tooltip_text("Seek Forward 5s")
        btn_seek_fwd.connect("clicked", lambda b: self.seek_relative(5.0))
        ctrl_bar.pack_start(btn_seek_fwd, False, False, 0)

        self.lbl_vid_time = Gtk.Label(label="00:00 / 00:00")
        ctrl_bar.pack_start(self.lbl_vid_time, False, False, 4)

        self.vid_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 0.5)
        self.vid_scale.set_draw_value(False)
        self.vid_scale.set_hexpand(True)
        self.vid_scale.connect("value-changed", self._on_video_slider_changed)
        ctrl_bar.pack_start(self.vid_scale, True, True, 4)

        self.chk_vid_loop = Gtk.ToggleButton(label="Loop")
        self.chk_vid_loop.set_tooltip_text("Loop Video Playback (L)")
        self.chk_vid_loop.connect("toggled", lambda b: setattr(self, "video_loop", b.get_active()))
        ctrl_bar.pack_end(self.chk_vid_loop, False, False, 0)

        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.05)
        self.vol_scale.set_draw_value(False)
        self.vol_scale.set_value(0.85)
        self.vol_scale.set_size_request(90, -1)
        self.vol_scale.set_tooltip_text("Audio Volume")
        self.vol_scale.connect("value-changed", self._on_volume_changed)
        ctrl_bar.pack_end(self.vol_scale, False, False, 0)

        self.btn_mute = Gtk.ToggleButton()
        self.btn_mute.set_image(Gtk.Image.new_from_icon_name("audio-volume-high-symbolic", Gtk.IconSize.BUTTON))
        self.btn_mute.set_tooltip_text("Mute / Unmute Audio (M)")
        self.btn_mute.connect("toggled", self._on_mute_toggled)
        ctrl_bar.pack_end(self.btn_mute, False, False, 0)

        self.video_box.pack_start(ctrl_bar, False, False, 0)
        self.mode_stack.add_named(self.video_box, "video")

    def _setup_events(self):
        mask = (
            Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.SMOOTH_SCROLL_MASK
            | Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        for w in (self, self.scrolled_image, self.drawing_area, self.video_scrolled):
            w.add_events(mask)
            w.connect("scroll-event", self._on_scroll_event)

        if self.video_widget is not None:
            self.video_widget.add_events(mask)
            self.video_widget.connect("scroll-event", self._on_scroll_event)

        self.drawing_area.connect("draw", self._on_draw)
        self.drawing_area.connect("button-press-event", self._on_button_press)
        self.drawing_area.connect("button-release-event", self._on_button_release)
        self.drawing_area.connect("motion-notify-event", self._on_motion_notify)
        self.scrolled_image.connect("size-allocate", self._on_size_allocate)

    @classmethod
    def _get_watermark_pixbuf(cls):
        """Load and cache the official ImagiPanel SVG (translucent blue frame & play lens on yoga pad)."""
        if not cls._watermark_loaded:
            cls._watermark_loaded = True
            svg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "imagipanel.svg")
            if os.path.exists(svg_path):
                try:
                    cls._watermark_pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        svg_path, 340, 340, True
                    )
                except Exception:
                    cls._watermark_pixbuf = None
        return cls._watermark_pixbuf

    # --------------------------------------------------------------------------
    # Media Loading (Images, Vectors, Animated GIFs, and Videos)
    # --------------------------------------------------------------------------
    def stop_all_media(self):
        self.stop_animation()
        self.stop_video(rewind=False)

    def cleanup(self):
        """Release animation timers, GStreamer pipeline state, and bus signal watch."""
        self.stop_all_media()
        if HAS_GSTREAMER and self.playbin is not None:
            try:
                if self._bus_watch_added:
                    bus = self.playbin.get_bus()
                    if bus is not None:
                        bus.remove_signal_watch()
                    self._bus_watch_added = False
                self.playbin.set_state(Gst.State.NULL)
            except Exception:
                pass

    def stop_animation(self):
        if self._anim_timeout_id is not None:
            GLib.source_remove(self._anim_timeout_id)
            self._anim_timeout_id = None
        self.animation = None
        self.anim_iter = None
        self.is_animated = False

    def load_media(self, path: str) -> bool:
        self.stop_all_media()
        if not path or not isinstance(path, str):
            raise ValueError("Invalid media path.")
        if "\x00" in path:
            raise ValueError("Null byte in media path.")
        abs_path = os.path.abspath(path)
        if not os.path.exists(abs_path):
            raise FileNotFoundError(f"Media file not found: {abs_path}")
        max_bytes = None if MediaTools.is_video_file(abs_path) else self.MAX_IMAGE_FILE_BYTES
        abs_path = MediaTools.verify_regular_media_file(abs_path, max_bytes=max_bytes)

        self.file_path = abs_path
        self.rotation_angle = 0
        self.flipped_h = False
        self.flipped_v = False
        self.crop_mode = False
        self.crop_rect = None
        self._crop_selecting = False
        self._crop_undo_stack.clear()

        if MediaTools.is_video_file(abs_path):
            return self._load_video_file(abs_path)
        return self._load_image_file(abs_path)

    # Alias for backwards compatibility
    load_image = load_media

    def _load_video_file(self, abs_path: str) -> bool:
        self.is_video = True
        self.orig_pixbuf = None
        self.working_pixbuf = None
        self.scaled_pixbuf = None
        self.fit_to_window = True
        self.zoom_index = self.DEFAULT_ZOOM_INDEX

        self.metadata = MediaTools.inspect_media(abs_path)
        self.mode_stack.set_visible_child_name("video")

        if HAS_GSTREAMER and self.playbin is not None:
            uri = GLib.filename_to_uri(abs_path, None)
            self.playbin.set_state(Gst.State.NULL)
            self.playbin.set_property("uri", uri)
            self.playbin.set_property("volume", self.vol_scale.get_value())
            self.playbin.set_property("mute", self.btn_mute.get_active())
            self.playbin.set_state(Gst.State.PLAYING)
            self.video_playing = True
            self.btn_vid_play.set_image(
                Gtk.Image.new_from_icon_name("media-playback-pause-symbolic", Gtk.IconSize.BUTTON)
            )
            if self._video_tick_id is None:
                self._video_tick_id = GLib.timeout_add(200, self._on_video_tick)

        self.emit("media-loaded")
        return True

    def _load_image_file(self, abs_path: str) -> bool:
        abs_path = MediaTools.verify_regular_media_file(abs_path, max_bytes=self.MAX_IMAGE_FILE_BYTES)
        self.is_video = False
        self.mode_stack.set_visible_child_name("image")

        ext = os.path.splitext(abs_path)[1].lower()
        is_vec = MediaTools.is_vector_file(abs_path)
        fmt_info, info_w, info_h = GdkPixbuf.Pixbuf.get_file_info(abs_path)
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

        if ext == ".gif":
            anim = GdkPixbuf.PixbufAnimation.new_from_file(abs_path)
            if anim and not anim.is_static_image():
                if (
                    anim.get_width() > self.MAX_SOURCE_DIMENSION
                    or anim.get_height() > self.MAX_SOURCE_DIMENSION
                    or (anim.get_width() * anim.get_height()) > self.MAX_SOURCE_PIXELS
                ):
                    raise ValueError("Animated GIF dimensions exceed safety limits.")
                self.animation = anim
                self.anim_iter = anim.get_iter(None)
                self.is_animated = True
                self.orig_pixbuf = self.anim_iter.get_pixbuf()
                self._schedule_next_frame()
            else:
                self.orig_pixbuf = GdkPixbuf.Pixbuf.new_from_file(abs_path)
        elif is_vec and (info_w > 4096 or info_h > 4096 or (info_w * info_h) > 16_777_216):
            self.orig_pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                abs_path, 2048, 2048, True
            )
        else:
            self.orig_pixbuf = GdkPixbuf.Pixbuf.new_from_file(abs_path)
            try:
                oriented = self.orig_pixbuf.apply_embedded_orientation()
                if oriented:
                    self.orig_pixbuf = oriented
            except Exception:
                pass

        if self.orig_pixbuf is not None:
            pw = self.orig_pixbuf.get_width()
            ph = self.orig_pixbuf.get_height()
            if (
                pw > self.MAX_SOURCE_DIMENSION
                or ph > self.MAX_SOURCE_DIMENSION
                or (pw * ph) > self.MAX_SOURCE_PIXELS
            ):
                self.orig_pixbuf = None
                raise ValueError(f"Decoded image dimensions ({pw}x{ph}) exceed safety limits.")

        self.working_pixbuf = self.orig_pixbuf
        self.metadata = MediaTools.inspect_media(abs_path, self.orig_pixbuf, is_animated=self.is_animated)
        self.fit_to_window = True
        self._rebuild_scaled_pixbuf()
        self.emit("media-loaded")
        return True

    # --------------------------------------------------------------------------
    # GStreamer Video Controls & Bus Callbacks
    # --------------------------------------------------------------------------
    def toggle_video_playback(self):
        if not self.is_video or not self.playbin:
            return
        if self.video_playing:
            self.playbin.set_state(Gst.State.PAUSED)
            self.video_playing = False
            self.btn_vid_play.set_image(
                Gtk.Image.new_from_icon_name("media-playback-start-symbolic", Gtk.IconSize.BUTTON)
            )
        else:
            self.playbin.set_state(Gst.State.PLAYING)
            self.video_playing = True
            self.btn_vid_play.set_image(
                Gtk.Image.new_from_icon_name("media-playback-pause-symbolic", Gtk.IconSize.BUTTON)
            )
            if self._video_tick_id is None:
                self._video_tick_id = GLib.timeout_add(200, self._on_video_tick)

    def stop_video(self, rewind: bool = False):
        if self._video_tick_id is not None:
            GLib.source_remove(self._video_tick_id)
            self._video_tick_id = None
        if self.playbin is not None:
            if rewind and self.is_video:
                self.playbin.set_state(Gst.State.PAUSED)
                self.playbin.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, 0)
            else:
                self.playbin.set_state(Gst.State.NULL)
        self.video_playing = False
        if hasattr(self, "btn_vid_play"):
            self.btn_vid_play.set_image(
                Gtk.Image.new_from_icon_name("media-playback-start-symbolic", Gtk.IconSize.BUTTON)
            )

    def seek_relative(self, delta_sec: float):
        if not self.is_video or not self.playbin:
            return
        ok, pos_ns = self.playbin.query_position(Gst.Format.TIME)
        if not ok:
            return
        target_ns = max(0, pos_ns + int(delta_sec * Gst.SECOND))
        if self.video_duration_ns > 0:
            target_ns = min(target_ns, self.video_duration_ns)
        self.playbin.seek_simple(
            Gst.Format.TIME,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
            target_ns
        )

    def toggle_mute(self):
        self.btn_mute.set_active(not self.btn_mute.get_active())

    def _on_volume_changed(self, scale):
        if self.playbin is not None:
            self.playbin.set_property("volume", scale.get_value())

    def _on_mute_toggled(self, btn):
        muted = btn.get_active()
        icon = "audio-volume-muted-symbolic" if muted else "audio-volume-high-symbolic"
        btn.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
        if self.playbin is not None:
            self.playbin.set_property("mute", muted)

    def _on_video_slider_changed(self, scale):
        if self._updating_slider or not self.is_video or not self.playbin or self.video_duration_ns <= 0:
            return
        pct = scale.get_value() / 100.0
        target_ns = int(pct * self.video_duration_ns)
        self.playbin.seek_simple(
            Gst.Format.TIME,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
            target_ns
        )

    def _on_gst_async_done(self, bus, msg):
        if not self.is_video or not self.playbin:
            return
        ok_d, dur_ns = self.playbin.query_duration(Gst.Format.TIME)
        if ok_d and dur_ns > 0:
            self.video_duration_ns = dur_ns

        # Inspect video stream dimensions if available
        vw, vh = 0, 0
        try:
            pad = self.playbin.emit("get-video-pad", 0)
            if pad:
                caps = pad.get_current_caps()
                if caps and caps.get_size() > 0:
                    st = caps.get_structure(0)
                    ok_w, w_val = st.get_int("width")
                    ok_h, h_val = st.get_int("height")
                    if ok_w and ok_h:
                        vw, vh = w_val, h_val
        except Exception:
            pass

        if self.file_path:
            self.metadata = MediaTools.inspect_media(
                self.file_path,
                video_width=vw,
                video_height=vh,
                duration_sec=(self.video_duration_ns / float(Gst.SECOND)) if self.video_duration_ns > 0 else 0.0,
            )
            self.emit("media-loaded")

    def _on_gst_eos(self, bus, msg):
        if self.video_loop and self.playbin:
            self.playbin.seek_simple(
                Gst.Format.TIME,
                Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                0
            )
        else:
            self.stop_video(rewind=True)

    def _on_gst_error(self, bus, msg):
        self.stop_video(rewind=False)

    def _on_video_tick(self):
        if not self.is_video or not self.playbin or not self.video_playing:
            self._video_tick_id = None
            return False

        ok_d, dur_ns = self.playbin.query_duration(Gst.Format.TIME)
        if ok_d and dur_ns > 0:
            self.video_duration_ns = dur_ns

        ok_p, pos_ns = self.playbin.query_position(Gst.Format.TIME)
        if ok_p and self.video_duration_ns > 0:
            pos_s = pos_ns / float(Gst.SECOND)
            dur_s = self.video_duration_ns / float(Gst.SECOND)
            self._updating_slider = True
            try:
                self.vid_scale.set_value(min(100.0, max(0.0, (pos_s / dur_s) * 100.0)))
            finally:
                self._updating_slider = False
            self.lbl_vid_time.set_text(f"{self._fmt_sec(pos_s)} / {self._fmt_sec(dur_s)}")
        return True

    @staticmethod
    def _fmt_sec(sec: float) -> str:
        s = max(0, int(round(sec)))
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"

    # --------------------------------------------------------------------------
    # Image Animation & Transforms
    # --------------------------------------------------------------------------
    def _schedule_next_frame(self):
        if not self.is_animated or not self.anim_iter:
            return
        delay_ms = self.anim_iter.get_delay_time()
        if delay_ms < 20:
            delay_ms = 80
        self._anim_timeout_id = GLib.timeout_add(delay_ms, self._advance_gif_frame)

    def _advance_gif_frame(self):
        self._anim_timeout_id = None
        if not self.is_animated or not self.anim_iter:
            return False
        self.anim_iter.advance(None)
        self.orig_pixbuf = self.anim_iter.get_pixbuf()
        self._apply_transforms_to_working()
        self._rebuild_scaled_pixbuf()
        self.drawing_area.queue_draw()
        self._schedule_next_frame()
        return False

    def _apply_transforms_to_working(self):
        if self.orig_pixbuf is None:
            self.working_pixbuf = None
            return
        pb = self.orig_pixbuf
        if self.rotation_angle == 90:
            pb = pb.rotate_simple(GdkPixbuf.PixbufRotation.CLOCKWISE)
        elif self.rotation_angle == 180:
            pb = pb.rotate_simple(GdkPixbuf.PixbufRotation.UPSIDEDOWN)
        elif self.rotation_angle == 270:
            pb = pb.rotate_simple(GdkPixbuf.PixbufRotation.COUNTERCLOCKWISE)

        if self.flipped_h:
            pb = pb.flip(True)
        if self.flipped_v:
            pb = pb.flip(False)
        self.working_pixbuf = pb

    def rotate_cw(self):
        if not self.orig_pixbuf:
            return
        self.crop_rect = None
        self.rotation_angle = (self.rotation_angle + 90) % 360
        self._apply_transforms_to_working()
        self._rebuild_scaled_pixbuf()
        self.emit("crop-changed")

    def rotate_ccw(self):
        if not self.orig_pixbuf:
            return
        self.crop_rect = None
        self.rotation_angle = (self.rotation_angle - 90) % 360
        self._apply_transforms_to_working()
        self._rebuild_scaled_pixbuf()
        self.emit("crop-changed")

    def flip_horizontal(self):
        if not self.orig_pixbuf:
            return
        self.crop_rect = None
        self.flipped_h = not self.flipped_h
        self._apply_transforms_to_working()
        self._rebuild_scaled_pixbuf()
        self.emit("crop-changed")

    def flip_vertical(self):
        if not self.orig_pixbuf:
            return
        self.crop_rect = None
        self.flipped_v = not self.flipped_v
        self._apply_transforms_to_working()
        self._rebuild_scaled_pixbuf()
        self.emit("crop-changed")

    # --------------------------------------------------------------------------
    # Image Cropping Engine
    # --------------------------------------------------------------------------
    def set_crop_mode(self, enabled: bool):
        if self.is_video or self.working_pixbuf is None:
            self.crop_mode = False
            self.crop_rect = None
            self._crop_selecting = False
        else:
            self.crop_mode = bool(enabled)
            if not self.crop_mode:
                self.crop_rect = None
                self._crop_selecting = False
        self._update_cursor()
        self.drawing_area.queue_draw()
        self.emit("crop-changed")

    def _update_cursor(self):
        win = self.drawing_area.get_window()
        if not win:
            return
        try:
            display = win.get_display()
            if self.crop_mode and not self.is_video and self.working_pixbuf is not None:
                cursor = Gdk.Cursor.new_from_name(display, "crosshair")
            else:
                cursor = None
            win.set_cursor(cursor)
        except Exception:
            pass

    def set_crop_selection(self, x: int, y: int, width: int, height: int):
        """Set or clamp a crop selection rectangle in working_pixbuf pixel coordinates."""
        if self.is_video or self.working_pixbuf is None:
            raise ValueError("Cannot set crop selection without a loaded image.")
        src_w = self.working_pixbuf.get_width()
        src_h = self.working_pixbuf.get_height()
        cx = max(0, min(int(x), src_w - 1))
        cy = max(0, min(int(y), src_h - 1))
        cw = max(1, min(int(width), src_w - cx))
        ch = max(1, min(int(height), src_h - cy))
        self.crop_rect = (cx, cy, cw, ch)
        self.drawing_area.queue_draw()
        self.emit("crop-changed")
        return self.crop_rect

    def crop_to_rect(self, x: int, y: int, width: int, height: int) -> bool:
        """Crop the current working image to (x, y, width, height) in image pixel coordinates."""
        if self.is_video or self.working_pixbuf is None:
            return False
        src_w = self.working_pixbuf.get_width()
        src_h = self.working_pixbuf.get_height()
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

        # Save state for undo
        self._crop_undo_stack.append(
            (self.orig_pixbuf, self.rotation_angle, self.flipped_h, self.flipped_v)
        )
        if len(self._crop_undo_stack) > 10:
            self._crop_undo_stack.pop(0)

        if self.is_animated:
            self.stop_animation()

        sub = self.working_pixbuf.new_subpixbuf(ix, iy, cw, ch)
        cropped = sub.copy() if sub is not None else None
        if cropped is None:
            self._crop_undo_stack.pop()
            raise RuntimeError("Failed to allocate cropped image buffer.")

        self.orig_pixbuf = cropped
        self.working_pixbuf = cropped
        self.rotation_angle = 0
        self.flipped_h = False
        self.flipped_v = False
        self.crop_rect = None
        self.crop_mode = False
        self._crop_selecting = False
        if self.metadata is not None:
            self.metadata.width = cropped.get_width()
            self.metadata.height = cropped.get_height()
            self.metadata.is_animated = False
        self._update_cursor()
        self._rebuild_scaled_pixbuf()
        self.emit("media-loaded")
        self.emit("crop-changed")
        return True

    def apply_crop(self) -> bool:
        """Apply the currently active crop_rect selection."""
        if not self.crop_rect or self.working_pixbuf is None or self.is_video:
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
        self.drawing_area.queue_draw()
        self.emit("crop-changed")

    def can_undo_crop(self) -> bool:
        return len(self._crop_undo_stack) > 0

    def undo_crop(self) -> bool:
        """Restore the image state prior to the most recent crop operation."""
        if not self._crop_undo_stack:
            return False
        orig_pb, rot, fh, fv = self._crop_undo_stack.pop()
        self.orig_pixbuf = orig_pb
        self.rotation_angle = rot
        self.flipped_h = fh
        self.flipped_v = fv
        self.crop_rect = None
        self.crop_mode = False
        self._crop_selecting = False
        self._apply_transforms_to_working()
        if self.metadata is not None and self.working_pixbuf is not None:
            self.metadata.width = self.working_pixbuf.get_width()
            self.metadata.height = self.working_pixbuf.get_height()
        self._update_cursor()
        self._rebuild_scaled_pixbuf()
        self.emit("media-loaded")
        self.emit("crop-changed")
        return True

    def save_image(self, target_path: str = None) -> bool:
        if not self.working_pixbuf:
            return False
        raw_target = target_path if target_path is not None else self.file_path
        if not raw_target or not isinstance(raw_target, str) or "\x00" in raw_target:
            raise ValueError("Invalid target file path for saving image.")
        out_path = os.path.abspath(raw_target)
        if os.path.isdir(out_path):
            raise IsADirectoryError(f"Cannot save image over directory: {out_path}")

        ext = os.path.splitext(out_path)[1].lower().lstrip(".")
        fmt_map = {
            "jpg": "jpeg",
            "jpeg": "jpeg",
            "png": "png",
            "bmp": "bmp",
            "ico": "ico",
            "tif": "tiff",
            "tiff": "tiff",
        }
        save_fmt = fmt_map.get(ext, "png")
        if save_fmt == "png" and not out_path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".ico", ".tif", ".tiff")):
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
            self.working_pixbuf.savev(tmp_path, save_fmt, [], [])
            if existing_mode is not None:
                os.chmod(tmp_path, existing_mode)
            else:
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
    # Zoom & Fit Scaling Engine
    # --------------------------------------------------------------------------
    def get_scale_factor(self) -> float:
        if self.is_video:
            return 1.0 if self.fit_to_window else self.ZOOM_STEPS[self.zoom_index]
        if self.working_pixbuf is None:
            return 1.0
        if self.fit_to_window:
            alloc = self.scrolled_image.get_allocation()
            avail_w = max(64, alloc.width - 24)
            avail_h = max(64, alloc.height - 24)
            img_w = max(1, self.working_pixbuf.get_width())
            img_h = max(1, self.working_pixbuf.get_height())
            scale = min(1.0, avail_w / img_w, avail_h / img_h)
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
        self._rebuild_scaled_pixbuf()

    def zoom_out(self):
        if self.fit_to_window:
            self._sync_zoom_index_from_scale(self.get_scale_factor())
            self.fit_to_window = False
        if self.zoom_index > 0:
            self.zoom_index -= 1
        self._rebuild_scaled_pixbuf()

    def zoom_actual_size(self):
        self.fit_to_window = False
        self.zoom_index = self.DEFAULT_ZOOM_INDEX
        self._rebuild_scaled_pixbuf()

    def set_fit_to_window(self, fit: bool = True):
        self.fit_to_window = bool(fit)
        self._rebuild_scaled_pixbuf()

    def _on_size_allocate(self, widget, allocation):
        if self.fit_to_window and self.working_pixbuf is not None:
            self._rebuild_scaled_pixbuf()

    def _rebuild_scaled_pixbuf(self):
        if self.is_video:
            if self.video_widget is not None:
                if self.fit_to_window:
                    self.video_widget.set_size_request(-1, -1)
                else:
                    scale = self.ZOOM_STEPS[self.zoom_index]
                    vw = (self.metadata.width if self.metadata and self.metadata.width > 0 else 1280)
                    vh = (self.metadata.height if self.metadata and self.metadata.height > 0 else 720)
                    self.video_widget.set_size_request(int(vw * scale), int(vh * scale))
            self.emit("zoom-changed", self.get_zoom_percent())
            return

        if self.working_pixbuf is None:
            self.scaled_pixbuf = None
            self.drawing_area.set_size_request(400, 300)
            self.drawing_area.queue_draw()
            return

        scale = self.get_scale_factor()
        src_w = self.working_pixbuf.get_width()
        src_h = self.working_pixbuf.get_height()
        target_w = max(1, int(round(src_w * scale)))
        target_h = max(1, int(round(src_h * scale)))

        # Clamp scaled dimensions proportionally to prevent OOM / X11 window limits at high zoom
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

        if (
            self.file_path
            and MediaTools.is_vector_file(self.file_path)
            and self.rotation_angle == 0
            and not self.flipped_h
            and not self.flipped_v
            and abs(scale - 1.0) > 0.01
        ):
            try:
                self.scaled_pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    self.file_path, target_w, target_h, True
                )
            except Exception:
                self.scaled_pixbuf = self.working_pixbuf.scale_simple(
                    target_w, target_h, GdkPixbuf.InterpType.BILINEAR
                )
        elif abs(scale - 1.0) < 0.005:
            self.scaled_pixbuf = self.working_pixbuf
        else:
            interp = GdkPixbuf.InterpType.NEAREST if scale >= 3.0 else GdkPixbuf.InterpType.BILINEAR
            self.scaled_pixbuf = self.working_pixbuf.scale_simple(target_w, target_h, interp)

        self.drawing_area.set_size_request(target_w + 32, target_h + 32)
        self.drawing_area.queue_draw()
        self.emit("zoom-changed", self.get_zoom_percent())

    # --------------------------------------------------------------------------
    # Cairo Rendering & Translucent Yoga-Pad Watermark
    # --------------------------------------------------------------------------
    def _on_draw(self, widget, cr):
        alloc = widget.get_allocation()
        w = alloc.width
        h = alloc.height

        # Deep dark slate background (#0a0e1a)
        cr.set_source_rgb(0.039, 0.055, 0.102)
        cr.paint()

        # Render the translucent ImagiPanel watermark in the background
        wm = self._get_watermark_pixbuf()
        if wm is not None and w >= 120 and h >= 120:
            wm_w = wm.get_width()
            wm_h = wm.get_height()
            wx = max(20, (w - wm_w) * 0.55) if self.scaled_pixbuf is not None else (w - wm_w) / 2.0
            wy = max(20, (h - wm_h) * 0.58) if self.scaled_pixbuf is not None else (h - wm_h) / 2.0
            cr.save()
            cr.set_operator(cairo.OPERATOR_OVER)
            Gdk.cairo_set_source_pixbuf(cr, wm, wx, wy)
            cr.paint_with_alpha(0.28 if self.scaled_pixbuf is not None else 0.45)
            cr.restore()

        if self.scaled_pixbuf is None:
            return False

        img_w = self.scaled_pixbuf.get_width()
        img_h = self.scaled_pixbuf.get_height()
        ix = max(16.0, (w - img_w) / 2.0)
        iy = max(16.0, (h - img_h) / 2.0)

        if self.show_checkerboard and self.scaled_pixbuf.get_has_alpha():
            self._draw_checkerboard(cr, ix, iy, img_w, img_h)

        cr.save()
        cr.set_source_rgba(0.0, 0.94, 1.0, 0.28)
        cr.set_line_width(1.0)
        cr.rectangle(ix - 0.5, iy - 0.5, img_w + 1.0, img_h + 1.0)
        cr.stroke()
        cr.restore()

        cr.save()
        Gdk.cairo_set_source_pixbuf(cr, self.scaled_pixbuf, ix, iy)
        cr.paint()
        cr.restore()

        if self.crop_mode or self.crop_rect is not None:
            self._draw_crop_overlay(cr, ix, iy, img_w, img_h)

        return False

    def _draw_crop_overlay(self, cr, ix: float, iy: float, img_w: float, img_h: float):
        if self.working_pixbuf is None:
            return
        src_w = max(1, self.working_pixbuf.get_width())
        src_h = max(1, self.working_pixbuf.get_height())
        scale_x = img_w / float(src_w)
        scale_y = img_h / float(src_h)

        if self.crop_rect is None:
            # Subtle dashed cyan frame indicating crop mode is armed
            cr.save()
            cr.set_source_rgba(0.0, 0.941, 1.0, 0.75)
            cr.set_line_width(1.5)
            cr.set_dash([6.0, 4.0])
            cr.rectangle(ix + 0.5, iy + 0.5, img_w - 1.0, img_h - 1.0)
            cr.stroke()
            cr.restore()
            return

        cx, cy, cw, ch = self.crop_rect
        sx = ix + cx * scale_x
        sy = iy + cy * scale_y
        sw = max(1.0, cw * scale_x)
        sh = max(1.0, ch * scale_y)

        # 1. Dimmed mask outside the selected crop box
        cr.save()
        cr.set_source_rgba(0.039, 0.055, 0.102, 0.65)
        # Top band
        if sy > iy:
            cr.rectangle(ix, iy, img_w, sy - iy)
        # Bottom band
        if sy + sh < iy + img_h:
            cr.rectangle(ix, sy + sh, img_w, (iy + img_h) - (sy + sh))
        # Left band
        if sx > ix:
            cr.rectangle(ix, sy, sx - ix, sh)
        # Right band
        if sx + sw < ix + img_w:
            cr.rectangle(sx + sw, sy, (ix + img_w) - (sx + sw), sh)
        cr.fill()
        cr.restore()

        # 2. Rule-of-thirds guide lines inside crop selection
        if sw >= 36 and sh >= 36:
            cr.save()
            cr.set_source_rgba(0.0, 0.941, 1.0, 0.28)
            cr.set_line_width(1.0)
            cr.set_dash([3.0, 3.0])
            for step in (1.0 / 3.0, 2.0 / 3.0):
                vx = sx + sw * step
                vy = sy + sh * step
                cr.move_to(vx, sy)
                cr.line_to(vx, sy + sh)
                cr.move_to(sx, vy)
                cr.line_to(sx + sw, vy)
            cr.stroke()
            cr.restore()

        # 3. Neon cyan crop rectangle border
        cr.save()
        cr.set_source_rgba(0.0, 0.941, 1.0, 0.95)
        cr.set_line_width(1.8)
        cr.rectangle(sx, sy, sw, sh)
        cr.stroke()

        # 4. Corner L-handles
        handle_len = min(14.0, max(6.0, min(sw, sh) * 0.25))
        cr.set_line_width(3.0)
        corners = [
            (sx, sy + handle_len, sx, sy, sx + handle_len, sy),
            (sx + sw - handle_len, sy, sx + sw, sy, sx + sw, sy + handle_len),
            (sx, sy + sh - handle_len, sx, sy + sh, sx + handle_len, sy + sh),
            (sx + sw - handle_len, sy + sh, sx + sw, sy + sh, sx + sw, sy + sh - handle_len),
        ]
        for x1, y1, x2, y2, x3, y3 in corners:
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
            cr.line_to(x3, y3)
        cr.stroke()

        # 5. Live pixel dimension badge
        label = f"{cw} × {ch} px"
        cr.select_font_face("Monospace", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.0)
        ext = cr.text_extents(label)
        bw = ext.width + 12.0
        bh = 20.0
        bx = max(ix, min(sx, ix + img_w - bw))
        by = sy - bh - 4.0 if (sy - bh - 4.0) >= 4.0 else sy + 4.0

        cr.set_source_rgba(0.043, 0.059, 0.098, 0.92)
        cr.rectangle(bx, by, bw, bh)
        cr.fill_preserve()
        cr.set_source_rgba(0.0, 0.941, 1.0, 0.85)
        cr.set_line_width(1.0)
        cr.stroke()

        cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
        cr.move_to(bx + 6.0, by + bh / 2.0 - ext.height / 2.0 - ext.y_bearing)
        cr.show_text(label)
        cr.restore()

    @staticmethod
    def _draw_checkerboard(cr, x, y, width, height):
        tile = 12
        cr.save()
        cr.rectangle(x, y, width, height)
        cr.clip()
        cr.set_source_rgb(0.08, 0.11, 0.18)
        cr.paint()
        cr.set_source_rgb(0.13, 0.18, 0.28)
        cx1, cy1, cx2, cy2 = cr.clip_extents()
        start_c = max(0, int((cx1 - x) // tile))
        end_c = min(int(width // tile) + 2, int((cx2 - x) // tile) + 2)
        start_r = max(0, int((cy1 - y) // tile))
        end_r = min(int(height // tile) + 2, int((cy2 - y) // tile) + 2)
        for r in range(start_r, end_r):
            first_c = start_c + ((r % 2) - (start_c % 2)) % 2
            for c in range(first_c, end_c, 2):
                cr.rectangle(x + c * tile, y + r * tile, tile, tile)
        cr.fill()
        cr.restore()

    # --------------------------------------------------------------------------
    # Mouse Wheel Zoom & Drag Panning
    # --------------------------------------------------------------------------
    def _on_scroll_event(self, widget, event):
        state = getattr(event, "state", 0)
        if not state and hasattr(event, "get_state"):
            ok, st = event.get_state()
            if ok:
                state = st
        if state & Gdk.ModifierType.CONTROL_MASK:
            ev_time = getattr(event, "time", 0)
            direction = getattr(event, "direction", None)
            if direction is None and hasattr(event, "get_scroll_direction"):
                ok_d, d = event.get_scroll_direction()
                if ok_d:
                    direction = d

            if direction == Gdk.ScrollDirection.UP:
                if not ev_time or ev_time != self._last_scroll_zoom_time:
                    self._last_scroll_zoom_time = ev_time
                    self.zoom_in()
                return True
            elif direction == Gdk.ScrollDirection.DOWN:
                if not ev_time or ev_time != self._last_scroll_zoom_time:
                    self._last_scroll_zoom_time = ev_time
                    self.zoom_out()
                return True
            elif direction == Gdk.ScrollDirection.SMOOTH:
                res = event.get_scroll_deltas() if hasattr(event, "get_scroll_deltas") else ()
                dy = res[-1] if res else getattr(event, "delta_y", 0.0)
                if dy < -0.01:
                    if not ev_time or ev_time != self._last_scroll_zoom_time:
                        self._last_scroll_zoom_time = ev_time
                        self.zoom_in()
                    return True
                elif dy > 0.01:
                    if not ev_time or ev_time != self._last_scroll_zoom_time:
                        self._last_scroll_zoom_time = ev_time
                        self.zoom_out()
                    return True
                return True
        return False

    def _widget_to_image_coords(self, wx: float, wy: float, clamp: bool = True):
        """Convert DrawingArea widget coordinates (wx, wy) to working_pixbuf pixel coordinates."""
        if self.scaled_pixbuf is None or self.working_pixbuf is None:
            return 0, 0
        alloc = self.drawing_area.get_allocation()
        img_w = max(1, self.scaled_pixbuf.get_width())
        img_h = max(1, self.scaled_pixbuf.get_height())
        src_w = max(1, self.working_pixbuf.get_width())
        src_h = max(1, self.working_pixbuf.get_height())
        ix = max(16.0, (alloc.width - img_w) / 2.0)
        iy = max(16.0, (alloc.height - img_h) / 2.0)
        scale_x = img_w / float(src_w)
        scale_y = img_h / float(src_h)
        px = int(round((wx - ix) / scale_x))
        py = int(round((wy - iy) / scale_y))
        if clamp:
            px = max(0, min(src_w, px))
            py = max(0, min(src_h, py))
        return px, py

    def _on_button_press(self, widget, event):
        if self.scaled_pixbuf is None or self.working_pixbuf is None:
            return False

        if self.crop_mode and event.button == 1:
            # Double-click inside an existing crop rectangle applies the crop immediately
            if event.type == Gdk.EventType._2BUTTON_PRESS and self.crop_rect is not None:
                px, py = self._widget_to_image_coords(event.x, event.y, clamp=False)
                cx, cy, cw, ch = self.crop_rect
                if cx <= px <= cx + cw and cy <= py <= cy + ch:
                    self.apply_crop()
                    return True

            if event.type == Gdk.EventType.BUTTON_PRESS:
                sx, sy = self._widget_to_image_coords(event.x, event.y, clamp=True)
                self._crop_selecting = True
                self._crop_start_px = (sx, sy)
                self.crop_rect = None
                self.drawing_area.queue_draw()
                self.emit("crop-changed")
                return True

        if self.crop_mode and event.button == 3:
            # Right-click clears current selection or exits crop mode
            if self.crop_rect is not None:
                self.crop_rect = None
                self._crop_selecting = False
                self.drawing_area.queue_draw()
                self.emit("crop-changed")
            else:
                self.cancel_crop()
            return True

        if event.button in (1, 2):
            self._dragging = True
            self._drag_start_x = event.x_root
            self._drag_start_y = event.y_root
            self._hadj_start = self.scrolled_image.get_hadjustment().get_value()
            self._vadj_start = self.scrolled_image.get_vadjustment().get_value()
            return True
        return False

    def _on_button_release(self, widget, event):
        if self._crop_selecting and event.button == 1:
            self._crop_selecting = False
            ex, ey = self._widget_to_image_coords(event.x, event.y, clamp=True)
            sx, sy = self._crop_start_px
            x0, x1 = min(sx, ex), max(sx, ex)
            y0, y1 = min(sy, ey), max(sy, ey)
            if (x1 - x0) >= 2 and (y1 - y0) >= 2:
                self.set_crop_selection(x0, y0, x1 - x0, y1 - y0)
            else:
                self.crop_rect = None
                self.drawing_area.queue_draw()
                self.emit("crop-changed")
            return True

        if event.button in (1, 2):
            self._dragging = False
            return True
        return False

    def _on_motion_notify(self, widget, event):
        if self._crop_selecting and self.working_pixbuf is not None:
            ex, ey = self._widget_to_image_coords(event.x, event.y, clamp=True)
            sx, sy = self._crop_start_px
            x0, x1 = min(sx, ex), max(sx, ex)
            y0, y1 = min(sy, ey), max(sy, ey)
            if (x1 - x0) >= 1 and (y1 - y0) >= 1:
                self.set_crop_selection(x0, y0, x1 - x0, y1 - y0)
            return True

        if self._dragging:
            dx = event.x_root - self._drag_start_x
            dy = event.y_root - self._drag_start_y
            hadj = self.scrolled_image.get_hadjustment()
            vadj = self.scrolled_image.get_vadjustment()
            hadj.set_value(max(hadj.get_lower(), min(self._hadj_start - dx, hadj.get_upper() - hadj.get_page_size())))
            vadj.set_value(max(vadj.get_lower(), min(self._vadj_start - dy, vadj.get_upper() - vadj.get_page_size())))
            return True

        if self.scaled_pixbuf is not None and self.working_pixbuf is not None:
            px, py = self._widget_to_image_coords(event.x, event.y, clamp=False)
            if 0 <= px < self.working_pixbuf.get_width() and 0 <= py < self.working_pixbuf.get_height():
                self.emit("cursor-pixel", px, py)
        return False
