# ImagiPanel (Windows 11)

<p align="center">
  <img src="imagipanel.svg" alt="ImagiPanel Logo" width="160" height="160">
</p>

A fast, modern **Image, Vector, & Video Viewer Companion Application** ported natively to **Windows 11** using **Python 3.12**, **PySide6 (Qt 6)**, **QtSvg**, **QtMultimedia**, **Pillow**, **pillow-heif**, and native **Win32 DWM** dark-mode window integration. Features **Retina Vision** (HiDPI Per-Monitor DPI scaling from 10% to 800%), **Ctrl + Mouse Wheel Smooth Zooming**, **Native Video Playback**, **Animated GIF & WebP Playback**, **Crisp SVG / SVGZ Vector Re-Rasterization**, **Interactive Neon Cropping with 10-Step Undo**, **Drag-and-Drop from File Explorer**, **Folder Gallery Navigation**, and the translucent darker-blue open human profile with wispy imagination lines rising from the top skull resting on an unassuming yoga pad.

---

## Key Features

### Multi-Format Image, Vector, & Video Viewing
- **Broad Media Format Support**:
  - **Images & Vectors**: `.svg`, `.svgz`, `.gif`, `.jpg`/`.jpeg`, `.png`, `.webp`, `.bmp`, `.tif`/`.tiff`, `.ico`, `.cur`, `.pnm`/`.pbm`/`.pgm`/`.ppm`, `.xpm`, `.xbm`, `.avif`, `.heic`/`.heif`, `.tga`, and `.icns`.
  - **Videos**: `.mp4`, `.m4v`, `.mkv`, `.webm`, `.avi`, `.mov`, `.qt`, `.flv`, `.wmv`, `.asf`, `.mpg`/`.mpeg`, `.ogv`, `.ts`, `.m2ts`, `.mts`, `.3gp`, and `.vob`.
- **Native Qt6 Video Player (`QtMultimedia`)**: Smooth hardware-friendly video playback inside the dark-neon viewport with Play/Pause (`Space`), Stop & Rewind, `+/- 5s` seeking (`Left` / `Right`), click-to-seek interactive timeline scrubber, playback speed cycling (`0.5x`–`2.0x`), Volume slider, Mute toggle (`M`), and Loop playback (`L`).
- **True Vector SVG / SVGZ Re-Rasterization**: Zooming into `.svg` and `.svgz` files re-renders vector paths directly at the exact HiDPI target resolution so vector artwork remains razor-sharp up to 800% zoom.
- **Native Animated GIF & WebP Playback**: Plays multi-frame animations smoothly with live zoom, rotate, flip, and transparency checkerboard support.
- **Transparency Checkerboard (`B`)**: Renders a dark-slate checkerboard behind transparent PNG, SVG, WebP, GIF, and ICO graphics, toggleable with a single key.

### Retina Zooming, Panning, Cropping, & Transforms
- **Ctrl + Mouse Wheel & Precision Touchpad Zooming**: Smoothly zoom from **10% up to 800%** using `Ctrl + Scroll Wheel` or `Ctrl + +` / `Ctrl + -`.
- **Fit-to-Window (`F`) & 1:1 Actual Size (`Ctrl + 0`)**: Switch instantaneously between fitting media to the viewport and inspecting 1:1 pixels (nearest-neighbor pixel grid at `>= 300%`).
- **Click-and-Drag Panning**: Drag with the left or middle mouse button to pan across zoomed high-resolution images.
- **Interactive Neon Cropping (`C`)**: Drag to draw a crop region with dimmed exterior mask, rule-of-thirds guides, neon cyan corner handles, and a live pixel dimension badge. Apply with `Enter` or double-click, cancel with `Esc` or right-click, and undo up to 10 crop steps with `Ctrl + Z`.
- **Instant Transforms & Atomic Export**: Rotate 90° clockwise (`Ctrl + R`), counter-clockwise (`Ctrl + L`), flip horizontally (`H`), or flip vertically (`V`), and atomically save/export as PNG, JPEG, WebP, BMP, TIFF, or ICO (`Ctrl + S`).

### Native Windows 11 Experience & Security Hardening
- **Native Win32 DWM Dark Titlebar**: Custom `#0b0f19` dark-slate title bar, rounded Windows 11 corners, subtle cyan border accent, and dedicated Taskbar `AppUserModelID` grouping (`KyleDean.ImagiPanel.Win11`).
- **File Explorer Drag-and-Drop & Reveal**: Drag images, videos, or folders straight from File Explorer onto ImagiPanel; press `Ctrl + Shift + E` to reveal the current file in File Explorer.
- **Hardened Media Pipeline**: Blocks decompression bombs (dimension & 100 MP caps), clamps oversized SVG headers, prevents high-zoom OOM allocations, rejects null bytes, directories, and Windows reserved device / named-pipe paths (`CON`, `NUL`, `COM1`, `\\.\pipe\...`), and performs atomic image writes.
- **Folder Gallery Navigation & Metadata Inspector**: Step seamlessly through images and videos in the current directory (`PageUp` / `PageDown`), view fullscreen (`F11`) or run a 3-second slideshow (`F5`), and inspect detailed metadata (`I` / `F9`).

---

## Installation (Windows 11)

**Prerequisite**: Python 3.10+ (tested on Python 3.12 on Windows 11).

```powershell
git clone https://github.com/kyledeanml/ImagiPanel-win11.git
cd ImagiPanel-win11
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The per-user installer (no administrator privileges required) automatically:
- Creates `.venv` and installs `PySide6`, `Pillow`, and `pillow-heif`.
- Generates the multi-resolution Windows icon (`imagipanel.ico`) from `imagipanel.svg`.
- Creates a Start Menu shortcut (`ImagiPanel`) — pass `-CreateDesktopShortcut` to also add a Desktop shortcut.
- Installs the `imagipanel` CLI shim into `%LOCALAPPDATA%\ImagiPanel\bin` and adds it to your user `PATH`.
- Registers ImagiPanel in Windows 11 **Open With** and **Settings → Apps → Default apps → ImagiPanel** for all supported image, vector, and video formats.

To uninstall shortcuts, CLI shim, and registry entries:
```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Uninstall
```

### Quick Launch Without Installing
```powershell
# Double-click run.bat, or run from PowerShell:
.\run.ps1 path\to\image.png
```

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m unittest test_imagipanel.py -v
```

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Scroll Wheel` | **Smooth Real-Time Retina Zoom In / Out** |
| `Ctrl + +` / `Ctrl + -` | **Retina Zoom In / Out** |
| `Ctrl + 0` | **Actual Size (100% 1:1)** |
| `F` | **Toggle Fit Media to Window** |
| `Space` | **Play / Pause Video (or Next Image)** |
| `Left` / `Right` | **Seek Video -5s / +5s (or Prev / Next Image)** |
| `PageUp` / `PageDown` | **Previous / Next Media File in Folder** |
| `M` / `L` | **Mute Audio / Toggle Video Loop** |
| `Ctrl + R` / `Ctrl + L` | **Rotate Image Clockwise / Counter-Clockwise 90°** |
| `H` / `V` | **Flip Image Horizontal / Vertical** |
| `C` | **Toggle Interactive Crop Tool** |
| `Enter` / `Double-Click` | **Apply Active Crop Selection** |
| `Esc` / `Right-Click` | **Cancel Crop Selection (or Exit Fullscreen)** |
| `Ctrl + Z` | **Undo Last Crop (10-Step Stack)** |
| `B` | **Toggle Transparency Checkerboard** |
| `I` / `F9` | **Toggle Media Metadata Sidebar** |
| `F11` | **Toggle Fullscreen** |
| `F5` | **Toggle Folder Slideshow (3s)** |
| `Ctrl + C` | **Copy Image to Clipboard** |
| `Ctrl + Shift + E` | **Reveal Current File in File Explorer** |
| `Ctrl + O` | **Open Image(s) or Video(s)** |
| `Ctrl + S` / `Ctrl + Shift + S` | **Save / Export Image As** |
| `Ctrl + T` / `Ctrl + W` / `Ctrl + Q` | **New Tab / Close Tab / Quit Application** |
