#!/usr/bin/env python3
"""
Unit and Integration Tests for ImagiPanel
Tests image, vector, and video format detection, metadata inspection, zoom steps,
GStreamer video integration, and SVG / desktop asset integrity.
"""

import os
import stat
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
import gi

gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf

from image_tools import MediaTools
from canvas import MediaCanvas, HAS_GSTREAMER


class TestMediaToolsAndCanvas(unittest.TestCase):
    """Test MediaTools metadata inspection, video/image detection, and MediaCanvas zoom steps."""

    def setUp(self):
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.svg_path = os.path.join(self.base_dir, "imagipanel.svg")

    def test_supported_image_and_video_extensions(self):
        for ext in (".svg", ".gif", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".ico"):
            self.assertTrue(MediaTools.is_supported_media(f"sample{ext}"))
            self.assertFalse(MediaTools.is_video_file(f"sample{ext}"))

        for vext in (".mp4", ".mkv", ".webm", ".avi", ".mov", ".flv", ".wmv", ".mpeg", ".ogv", ".ts", ".3gp"):
            self.assertTrue(MediaTools.is_supported_media(f"movie{vext}"))
            self.assertTrue(MediaTools.is_video_file(f"movie{vext}"))

        self.assertTrue(MediaTools.is_vector_file("logo.svg"))

    def test_inspect_svg_and_video_metadata(self):
        pb = GdkPixbuf.Pixbuf.new_from_file(self.svg_path)
        meta = MediaTools.inspect_media(self.svg_path, pb)
        self.assertEqual(meta.width, 512)
        self.assertEqual(meta.height, 512)
        self.assertEqual(meta.aspect_ratio_str, "1:1")
        self.assertTrue(meta.is_vector)
        self.assertFalse(meta.is_video)

        vmeta = MediaTools.inspect_media("demo.mp4", video_width=1920, video_height=1080, duration_sec=125.0)
        self.assertTrue(vmeta.is_video)
        self.assertEqual(vmeta.aspect_ratio_str, "16:9")
        self.assertEqual(vmeta.duration_human, "02:05")

    def test_zoom_steps_and_watermark(self):
        steps = MediaCanvas.ZOOM_STEPS
        self.assertIn(1.0, steps)
        self.assertEqual(steps[MediaCanvas.DEFAULT_ZOOM_INDEX], 1.00)
        self.assertTrue(all(steps[i] < steps[i + 1] for i in range(len(steps) - 1)))
        self.assertIsNotNone(MediaCanvas._get_watermark_pixbuf())
        self.assertTrue(HAS_GSTREAMER)

    def test_desktop_and_mime_associations(self):
        desktop_path = os.path.join(self.base_dir, "imagipanel.desktop")
        self.assertTrue(os.path.exists(desktop_path))
        with open(desktop_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("Name=ImagiPanel", content)
        self.assertIn("StartupWMClass=imagipanel", content)
        for mime in ("image/svg+xml", "image/gif", "image/jpeg", "image/png", "video/mp4", "video/x-matroska", "video/webm", "video/x-msvideo", "video/quicktime"):
            self.assertIn(mime, content)


class TestSecurityAndIntegrityHardening(unittest.TestCase):
    """Penetration, attack-vector, and integrity tests for ImagiPanel."""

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

    def test_fifo_named_pipe_rejection_without_blocking(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fifo_path = os.path.join(tmpdir, "trap.png")
            os.mkfifo(fifo_path)

            with self.assertRaises(ValueError):
                MediaTools.verify_regular_media_file(fifo_path)
            with self.assertRaises(ValueError):
                MediaTools.inspect_media(fifo_path)

            canvas = MediaCanvas()
            try:
                with self.assertRaises(ValueError):
                    canvas.load_media(fifo_path)
            finally:
                canvas.cleanup()

    def test_file_size_cap_enforcement(self):
        with self.assertRaises(ValueError):
            MediaTools.verify_regular_media_file(self.svg_path, max_bytes=16)

    def test_decompression_bomb_dimension_and_pixel_rejection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = os.path.join(tmpdir, "test.png")
            pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 64, 64)
            pb.fill(0x00F0FFFF)
            pb.savev(img_path, "png", [], [])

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
                self.assertIsNotNone(canvas.orig_pixbuf)
                self.assertLessEqual(canvas.orig_pixbuf.get_width(), 2048)
                self.assertLessEqual(canvas.orig_pixbuf.get_height(), 2048)
            finally:
                canvas.cleanup()

    def test_high_zoom_scaled_pixbuf_clamping(self):
        canvas = MediaCanvas()
        try:
            pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 2000, 1500)
            pb.fill(0x112233FF)
            canvas.orig_pixbuf = pb
            canvas.working_pixbuf = pb
            canvas.fit_to_window = False
            canvas.zoom_index = len(canvas.ZOOM_STEPS) - 1  # 8.0x (800% -> 16000x12000 = 192 MP raw)
            canvas._rebuild_scaled_pixbuf()
            self.assertIsNotNone(canvas.scaled_pixbuf)
            sw = canvas.scaled_pixbuf.get_width()
            sh = canvas.scaled_pixbuf.get_height()
            self.assertLessEqual(sw, canvas.MAX_SCALED_DIMENSION)
            self.assertLessEqual(sh, canvas.MAX_SCALED_DIMENSION)
            self.assertLessEqual(sw * sh, canvas.MAX_SCALED_PIXELS)
        finally:
            canvas.cleanup()

    def test_atomic_save_image_preserves_permissions_and_rejects_bad_targets(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            canvas = MediaCanvas(self.svg_path)
            try:
                out_png = os.path.join(tmpdir, "saved.png")
                self.assertTrue(canvas.save_image(out_png))
                self.assertTrue(os.path.isfile(out_png))
                mode = stat.S_IMODE(os.stat(out_png).st_mode)
                self.assertEqual(mode, 0o644)

                # Custom permission should be preserved on overwrite
                os.chmod(out_png, 0o600)
                self.assertTrue(canvas.save_image(out_png))
                self.assertEqual(stat.S_IMODE(os.stat(out_png).st_mode), 0o600)

                # Reject null byte, directory, and FIFO overwrite targets
                with self.assertRaises(ValueError):
                    canvas.save_image(os.path.join(tmpdir, "bad\x00.png"))
                with self.assertRaises(IsADirectoryError):
                    canvas.save_image(tmpdir)
                fifo_target = os.path.join(tmpdir, "fifo_out.png")
                os.mkfifo(fifo_target)
                with self.assertRaises(ValueError):
                    canvas.save_image(fifo_target)
            finally:
                canvas.cleanup()

    def test_list_directory_media_ignores_fifos_and_broken_symlinks(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            valid_png = os.path.join(tmpdir, "a_valid.png")
            pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 8, 8)
            pb.savev(valid_png, "png", [], [])

            broken_link = os.path.join(tmpdir, "b_broken.png")
            os.symlink(os.path.join(tmpdir, "nonexistent_target.png"), broken_link)

            fifo_img = os.path.join(tmpdir, "c_pipe.png")
            os.mkfifo(fifo_img)

            items = MediaTools.list_directory_media(valid_png)
            self.assertEqual(items, [os.path.abspath(valid_png)])

    def test_image_cropping_selection_apply_undo_and_bounds(self):
        canvas = MediaCanvas(self.svg_path)
        try:
            self.assertEqual(canvas.working_pixbuf.get_width(), 512)
            self.assertEqual(canvas.working_pixbuf.get_height(), 512)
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
            self.assertEqual(canvas.working_pixbuf.get_width(), 200)
            self.assertEqual(canvas.working_pixbuf.get_height(), 150)
            self.assertEqual(canvas.metadata.width, 200)
            self.assertEqual(canvas.metadata.height, 150)
            self.assertTrue(canvas.can_undo_crop())

            # Second crop (clamped to current 200x150 bounds)
            canvas.set_crop_selection(100, 100, 500, 500)
            self.assertEqual(canvas.crop_rect, (100, 100, 100, 50))
            self.assertTrue(canvas.apply_crop())
            self.assertEqual(canvas.working_pixbuf.get_width(), 100)
            self.assertEqual(canvas.working_pixbuf.get_height(), 50)

            # Undo second crop -> back to 200x150
            self.assertTrue(canvas.undo_crop())
            self.assertEqual(canvas.working_pixbuf.get_width(), 200)
            self.assertEqual(canvas.working_pixbuf.get_height(), 150)

            # Undo first crop -> back to 512x512
            self.assertTrue(canvas.undo_crop())
            self.assertEqual(canvas.working_pixbuf.get_width(), 512)
            self.assertEqual(canvas.working_pixbuf.get_height(), 512)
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


if __name__ == "__main__":
    unittest.main()
