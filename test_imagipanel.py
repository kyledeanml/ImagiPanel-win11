#!/usr/bin/env python3
"""
Unit and Integration Tests for ImagiPanel (Windows 11 Port)
Tests image, vector (SVG/SVGZ), animated GIF, and video format detection,
metadata inspection, Retina zoom clamping, QtMultimedia availability,
Windows 11 device/pipe hardening, decompression-bomb protection, atomic image
saving, interactive cropping with undo, main window UI, and Windows 11 installer assets.
"""

import gzip
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

from PIL import Image
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from canvas import HAS_MULTIMEDIA, MediaCanvas
from image_tools import MediaTools
from imagipanel import ImagiPanelWindow, create_application
from win11_integration import is_windows_device_or_pipe_path


_APP = None


def setUpModule():
    global _APP
    _APP = create_application(["test_imagipanel.py"])


class TestMediaToolsAndCanvas(unittest.TestCase):
    """Test MediaTools metadata inspection, video/image detection, and MediaCanvas zoom steps."""

    def setUp(self):
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.svg_path = os.path.join(self.base_dir, "imagipanel.svg")

    def test_supported_image_and_video_extensions(self):
        for ext in (".svg", ".svgz", ".gif", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".ico", ".heic", ".avif"):
            self.assertTrue(MediaTools.is_supported_media(f"sample{ext}"))
            self.assertFalse(MediaTools.is_video_file(f"sample{ext}"))

        for vext in (".mp4", ".mkv", ".webm", ".avi", ".mov", ".flv", ".wmv", ".mpeg", ".ogv", ".ts", ".3gp"):
            self.assertTrue(MediaTools.is_supported_media(f"movie{vext}"))
            self.assertTrue(MediaTools.is_video_file(f"movie{vext}"))

        self.assertTrue(MediaTools.is_vector_file("logo.svg"))
        self.assertTrue(MediaTools.is_vector_file("logo.svgz"))

    def test_inspect_svg_and_video_metadata(self):
        canvas = MediaCanvas(self.svg_path)
        try:
            meta = MediaTools.inspect_media(self.svg_path, canvas.orig_image)
            self.assertEqual(meta.width, 512)
            self.assertEqual(meta.height, 512)
            self.assertEqual(meta.aspect_ratio_str, "1:1")
            self.assertTrue(meta.is_vector)
            self.assertFalse(meta.is_video)
        finally:
            canvas.cleanup()

        vmeta = MediaTools.inspect_media("demo.mp4", video_width=1920, video_height=1080, duration_sec=125.0)
        self.assertTrue(vmeta.is_video)
        self.assertEqual(vmeta.aspect_ratio_str, "16:9")
        self.assertEqual(vmeta.duration_human, "02:05")

    def test_zoom_steps_and_watermark(self):
        steps = MediaCanvas.ZOOM_STEPS
        self.assertIn(1.0, steps)
        self.assertEqual(steps[MediaCanvas.DEFAULT_ZOOM_INDEX], 1.00)
        self.assertTrue(all(steps[i] < steps[i + 1] for i in range(len(steps) - 1)))
        wm = MediaCanvas._get_watermark_image()
        self.assertIsNotNone(wm)
        self.assertFalse(wm.isNull())
        self.assertEqual(wm.width(), 340)
        self.assertTrue(HAS_MULTIMEDIA)

    def test_windows11_assets_icon_and_installer(self):
        ico_path = os.path.join(self.base_dir, "imagipanel.ico")
        install_ps1 = os.path.join(self.base_dir, "install.ps1")
        run_ps1 = os.path.join(self.base_dir, "run.ps1")
        run_bat = os.path.join(self.base_dir, "run.bat")
        entry_pyw = os.path.join(self.base_dir, "imagipanel.pyw")

        for asset in (ico_path, install_ps1, run_ps1, run_bat, entry_pyw):
            self.assertTrue(os.path.isfile(asset), f"Missing Windows 11 asset: {asset}")

        with Image.open(ico_path) as ico:
            self.assertEqual(ico.format, "ICO")
            sizes = ico.info.get("sizes", set())
            self.assertIn((256, 256), sizes)
            self.assertIn((32, 32), sizes)
            self.assertIn((16, 16), sizes)

        with open(install_ps1, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("ImagiPanel.Media", content)
        self.assertIn("RegisteredApplications", content)
        for ext in (".svg", ".gif", ".jpg", ".png", ".webp", ".heic", ".avif", ".mp4", ".mkv", ".webm", ".avi", ".mov"):
            self.assertIn(f'"{ext}"', content)


class TestSecurityAndIntegrityHardening(unittest.TestCase):
    """Security, attack-vector, format, cropping, and UI integration tests for ImagiPanel Win11."""

    def setUp(self):
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.svg_path = os.path.join(self.base_dir, "imagipanel.svg")

    def test_null_byte_and_directory_rejection(self):
        with self.assertRaises(ValueError):
            MediaTools.verify_regular_media_file("bad\x00file.png")
        with self.assertRaises(ValueError):
            MediaTools.inspect_media("bad\x00file.png")

        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(IsADirectoryError):
                MediaTools.verify_regular_media_file(tmpdir)
            with self.assertRaises(IsADirectoryError):
                MediaTools.inspect_media(tmpdir)

            canvas = MediaCanvas()
            try:
                with self.assertRaises(ValueError):
                    canvas.load_media("evil\x00.png")
                with self.assertRaises(IsADirectoryError):
                    canvas.load_media(tmpdir)
            finally:
                canvas.cleanup()

    def test_windows_device_and_named_pipe_rejection_without_blocking(self):
        bad_paths = [
            "CON",
            "NUL",
            "NUL.png",
            "COM1",
            "LPT1.jpg",
            r"C:\temp\AUX.png",
            r"\\.\pipe\imagipanel_trap",
            r"\\?\PIPE\evil.png",
            r"\\.\PhysicalDrive0",
        ]
        canvas = MediaCanvas(self.svg_path)
        try:
            for bp in bad_paths:
                self.assertTrue(is_windows_device_or_pipe_path(bp), f"Should detect {bp}")
                with self.assertRaises(ValueError):
                    MediaTools.verify_regular_media_file(bp)
                with self.assertRaises(ValueError):
                    MediaTools.inspect_media(bp)
                with self.assertRaises(ValueError):
                    canvas.load_media(bp)
                with self.assertRaises(ValueError):
                    canvas.save_image(bp)
        finally:
            canvas.cleanup()

    def test_file_size_cap_enforcement(self):
        with self.assertRaises(ValueError):
            MediaTools.verify_regular_media_file(self.svg_path, max_bytes=16)

    def test_decompression_bomb_dimension_and_pixel_rejection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = os.path.join(tmpdir, "test.png")
            qimg = QImage(64, 64, QImage.Format.Format_RGBA8888)
            qimg.fill(QColor(0, 240, 255, 255))
            self.assertTrue(qimg.save(img_path, "PNG"))

            canvas = MediaCanvas()
            orig_max_dim = canvas.MAX_SOURCE_DIMENSION
            try:
                canvas.MAX_SOURCE_DIMENSION = 32
                with self.assertRaises(ValueError):
                    canvas.load_media(img_path)
            finally:
                canvas.MAX_SOURCE_DIMENSION = orig_max_dim
                canvas.cleanup()

    def test_oversized_svg_header_clamped_safely(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            huge_svg = os.path.join(tmpdir, "huge.svg")
            with open(huge_svg, "w", encoding="utf-8") as f:
                f.write(
                    '<svg xmlns="http://www.w3.org/2000/svg" width="20000" height="20000" viewBox="0 0 100 100">'
                    '<rect width="100" height="100" fill="#00f0ff"/></svg>'
                )
            canvas = MediaCanvas()
            try:
                self.assertTrue(canvas.load_media(huge_svg))
                self.assertIsNotNone(canvas.orig_image)
                self.assertLessEqual(canvas.orig_image.width(), 2048)
                self.assertLessEqual(canvas.orig_image.height(), 2048)
            finally:
                canvas.cleanup()

    def test_svgz_compressed_vector_loading(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            svgz_path = os.path.join(tmpdir, "icon.svgz")
            with open(self.svg_path, "rb") as src, gzip.open(svgz_path, "wb") as dst:
                dst.write(src.read())

            canvas = MediaCanvas(svgz_path)
            try:
                self.assertIsNotNone(canvas.orig_image)
                self.assertEqual(canvas.orig_image.width(), 512)
                self.assertEqual(canvas.orig_image.height(), 512)
                self.assertTrue(canvas.metadata.is_vector)
            finally:
                canvas.cleanup()

    def test_high_zoom_scaled_image_clamping(self):
        canvas = MediaCanvas()
        try:
            qimg = QImage(2000, 1500, QImage.Format.Format_RGBA8888)
            qimg.fill(QColor(17, 34, 51, 255))
            canvas.orig_image = qimg
            canvas.working_image = qimg
            canvas.fit_to_window = False
            canvas.zoom_index = len(canvas.ZOOM_STEPS) - 1  # 8.0x (16000x12000 = 192 MP raw)
            canvas._rebuild_scaled_image()
            self.assertIsNotNone(canvas.scaled_image)
            sw = canvas.scaled_image.width()
            sh = canvas.scaled_image.height()
            self.assertLessEqual(sw, canvas.MAX_SCALED_DIMENSION)
            self.assertLessEqual(sh, canvas.MAX_SCALED_DIMENSION)
            self.assertLessEqual(sw * sh, canvas.MAX_SCALED_PIXELS)
        finally:
            canvas.cleanup()

    def test_atomic_save_image_formats_and_rejects_bad_targets(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            canvas = MediaCanvas(self.svg_path)
            try:
                for name in ("saved.png", "saved.jpg", "saved.webp", "saved.bmp", "saved.ico"):
                    out_file = os.path.join(tmpdir, name)
                    self.assertTrue(canvas.save_image(out_file))
                    self.assertTrue(os.path.isfile(out_file))
                    self.assertGreater(os.path.getsize(out_file), 0)

                # Overwrite existing PNG cleanly
                out_png = os.path.join(tmpdir, "saved.png")
                self.assertTrue(canvas.save_image(out_png))

                # Ensure no stray temp files left behind
                leftovers = [f for f in os.listdir(tmpdir) if f.startswith(".imagipanel_save_")]
                self.assertEqual(leftovers, [])

                # Reject null byte and directory overwrite targets
                with self.assertRaises(ValueError):
                    canvas.save_image(os.path.join(tmpdir, "bad\x00.png"))
                with self.assertRaises(IsADirectoryError):
                    canvas.save_image(tmpdir)
            finally:
                canvas.cleanup()

    def test_list_directory_media_filters_and_sorts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            valid_b = os.path.join(tmpdir, "b_image.png")
            valid_a = os.path.join(tmpdir, "A_clip.mp4")
            ignored_txt = os.path.join(tmpdir, "notes.txt")
            sub_dir = os.path.join(tmpdir, "folder.png")

            qimg = QImage(8, 8, QImage.Format.Format_RGBA8888)
            qimg.fill(QColor(0, 240, 255, 255))
            qimg.save(valid_b, "PNG")
            with open(valid_a, "wb") as f:
                f.write(b"\x00\x00\x00\x18ftypmp42")
            with open(ignored_txt, "w", encoding="utf-8") as f:
                f.write("hello")
            os.mkdir(sub_dir)

            items = MediaTools.list_directory_media(valid_b)
            self.assertEqual(items, [os.path.abspath(valid_a), os.path.abspath(valid_b)])

    def test_animated_gif_loading_and_transforms(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            gif_path = os.path.join(tmpdir, "anim.gif")
            f1 = Image.new("RGB", (48, 32), (10, 20, 40))
            f2 = Image.new("RGB", (48, 32), (0, 240, 255))
            f1.save(gif_path, save_all=True, append_images=[f2], duration=60, loop=0)

            canvas = MediaCanvas(gif_path)
            try:
                self.assertTrue(canvas.is_animated)
                self.assertEqual(canvas.working_image.width(), 48)
                self.assertEqual(canvas.working_image.height(), 32)

                canvas.rotate_cw()
                self.assertEqual(canvas.rotation_angle, 90)
                self.assertEqual(canvas.working_image.width(), 32)
                self.assertEqual(canvas.working_image.height(), 48)

                canvas.rotate_ccw()
                self.assertEqual(canvas.rotation_angle, 0)
                canvas.flip_horizontal()
                self.assertTrue(canvas.flipped_h)
                canvas.flip_vertical()
                self.assertTrue(canvas.flipped_v)
            finally:
                canvas.cleanup()

    def test_image_cropping_selection_apply_undo_and_bounds(self):
        canvas = MediaCanvas(self.svg_path)
        try:
            self.assertEqual(canvas.working_image.width(), 512)
            self.assertEqual(canvas.working_image.height(), 512)
            self.assertFalse(canvas.crop_mode)
            self.assertFalse(canvas.can_undo_crop())

            # Enable crop mode & set selection
            canvas.set_crop_mode(True)
            self.assertTrue(canvas.crop_mode)
            rect = canvas.set_crop_selection(60, 80, 200, 150)
            self.assertEqual(rect, (60, 80, 200, 150))

            # Apply crop
            self.assertTrue(canvas.apply_crop())
            self.assertFalse(canvas.crop_mode)
            self.assertIsNone(canvas.crop_rect)
            self.assertEqual(canvas.working_image.width(), 200)
            self.assertEqual(canvas.working_image.height(), 150)
            self.assertEqual(canvas.metadata.width, 200)
            self.assertEqual(canvas.metadata.height, 150)
            self.assertTrue(canvas.can_undo_crop())

            # Second crop (clamped to current 200x150 bounds)
            canvas.set_crop_selection(100, 100, 500, 500)
            self.assertEqual(canvas.crop_rect, (100, 100, 100, 50))
            self.assertTrue(canvas.apply_crop())
            self.assertEqual(canvas.working_image.width(), 100)
            self.assertEqual(canvas.working_image.height(), 50)

            # Undo second crop -> back to 200x150
            self.assertTrue(canvas.undo_crop())
            self.assertEqual(canvas.working_image.width(), 200)
            self.assertEqual(canvas.working_image.height(), 150)

            # Undo first crop -> back to 512x512
            self.assertTrue(canvas.undo_crop())
            self.assertEqual(canvas.working_image.width(), 512)
            self.assertEqual(canvas.working_image.height(), 512)
            self.assertFalse(canvas.can_undo_crop())

            # Out-of-bounds or zero/negative crop dimensions must raise ValueError
            with self.assertRaises(ValueError):
                canvas.crop_to_rect(0, 0, 0, 100)
            with self.assertRaises(ValueError):
                canvas.crop_to_rect(-10, 0, 50, 50)
            with self.assertRaises(ValueError):
                canvas.crop_to_rect(600, 600, 50, 50)
        finally:
            canvas.cleanup()

    def test_main_window_lifecycle_tabs_and_controls(self):
        win = ImagiPanelWindow(initial_files=[self.svg_path])
        try:
            QApplication.processEvents()
            self.assertEqual(win.notebook_tabs.count(), 1)
            self.assertIn("imagipanel.svg", win.windowTitle())
            self.assertIn("512", win.lbl_dimensions.text())

            # Re-opening same path reuses existing tab instead of duplicating
            win.open_media_tab(self.svg_path)
            self.assertEqual(win.notebook_tabs.count(), 1)

            # Toggle metadata sidebar & crop mode
            win.btn_info.setChecked(True)
            self.assertTrue(win.info_sidebar.isVisibleTo(win))
            win.on_toggle_crop_mode()
            self.assertTrue(win.get_current_canvas().crop_mode)
            win.get_current_canvas().cancel_crop()
            self.assertFalse(win.get_current_canvas().crop_mode)

            # Zoom controls
            c = win.get_current_canvas()
            c.zoom_actual_size()
            self.assertEqual(c.get_zoom_percent(), 100)
            c.zoom_in()
            self.assertGreater(c.get_zoom_percent(), 100)
            c.zoom_out()
            self.assertEqual(c.get_zoom_percent(), 100)

            # Verify Windows 11 clipboard payload contains both PNG and QImage data
            mime = win._build_clipboard_mime(c.working_image)
            self.assertTrue(mime.hasImage())
            self.assertTrue(mime.hasFormat("image/png"))
            self.assertGreater(len(bytes(mime.data("image/png"))), 0)
            win.on_copy_image()
        finally:
            win.close()
            QApplication.processEvents()


if __name__ == "__main__":
    unittest.main()
