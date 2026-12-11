"""Native per-pixel-alpha slide-to-sleep switch for Windows."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import time
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter


APP_NAME = "Sleep Slider"
CLASS_NAME = "SleepSliderAlphaWindow"
# The control is authored at 96 DPI in logical pixels (70x46).  Every metric is
# multiplied by the size option (0.5 / 1.0) *and* by the monitor DPI factor, so
# the switch keeps the same physical size next to the taskbar clock on a 100%
# 1080p panel and on a 150% / 200% 4K panel.  Interaction geometry uses the same
# numbers as the artwork, so dragging and hit testing follow the rendering.
BASE_PANEL_WIDTH = 70
BASE_PANEL_HEIGHT = 46
BASE_TRACK_LEFT = 10
BASE_TRACK_WIDTH = 50
BASE_TRACK_HEIGHT = 22
BASE_TRACK_TOP = 10
BASE_BAR_HEIGHT = 2
BASE_THUMB_INSET = 4
BASE_AURA_EXPAND = 5
BASE_AURA_TOP_GAP = 7
BASE_AURA_BOTTOM_GAP = 8
BASE_AURA_TRACK_BOTTOM = 6
BASE_AURA_BLUR = 1.9
BASE_SHADOW_BLUR = 1.1
BASE_COUNTDOWN_GAP = 4

UI_SCALE = 0.5
DPI_SCALE = 1.0
MIN_UI_SCALE = 0.3
MAX_UI_SCALE = 2.0
UI_SCALE_STEP = 0.1
PANEL_WIDTH = round(BASE_PANEL_WIDTH * UI_SCALE)
PANEL_HEIGHT = round(BASE_PANEL_HEIGHT * UI_SCALE)
TRACK_LEFT = round(BASE_TRACK_LEFT * UI_SCALE)
TRACK_WIDTH = round(BASE_TRACK_WIDTH * UI_SCALE)
TRACK_HEIGHT = round(BASE_TRACK_HEIGHT * UI_SCALE)
TRACK_TOP = round(BASE_TRACK_TOP * UI_SCALE)
BAR_HEIGHT = max(1, round(BASE_BAR_HEIGHT * UI_SCALE))
THUMB_INSET = max(1, round(BASE_THUMB_INSET * UI_SCALE))
AURA_EXPAND = max(1, round(BASE_AURA_EXPAND * UI_SCALE))
AURA_TOP_GAP = max(1, round(BASE_AURA_TOP_GAP * UI_SCALE))
AURA_BOTTOM_GAP = max(1, round(BASE_AURA_BOTTOM_GAP * UI_SCALE))
AURA_TRACK_BOTTOM = max(1, round(BASE_AURA_TRACK_BOTTOM * UI_SCALE))
AURA_BLUR = BASE_AURA_BLUR * UI_SCALE
SHADOW_BLUR = BASE_SHADOW_BLUR * UI_SCALE
COUNTDOWN_GAP = max(1, round(BASE_COUNTDOWN_GAP * UI_SCALE))
RENDER_SCALE = 8
COUNTDOWN_SECONDS = 3.0
TRIGGER_PROGRESS = 0.88
DOUBLE_CTRL_INTERVAL = 0.45
FRAME_INTERVAL_MS = 16
SPRING_DURATION_MS = 130
# A new computer may have a different resolution or taskbar placement.  When
# no settings file exists, create() falls back to the local taskbar geometry.
DEFAULT_POSITION = None
DEFAULT_LOCKED = True
DEFAULT_DOCK_TO_CLOCK = True
SETTINGS_FILE = (Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
                 / "SleepSlider" / "settings.json")


def normalize_ui_scale(value: float) -> float:
    """Clamp the size factor and snap it to the 10% grid used by the slider."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = UI_SCALE
    number = max(MIN_UI_SCALE, min(MAX_UI_SCALE, number))
    steps = round(number / UI_SCALE_STEP)
    return round(steps * UI_SCALE_STEP, 2)


def apply_metrics(ui_scale: float, dpi_scale: float) -> None:
    """Rebuild every pixel metric from the size factor and the monitor DPI."""
    global UI_SCALE, DPI_SCALE, PANEL_WIDTH, PANEL_HEIGHT
    global TRACK_LEFT, TRACK_WIDTH, TRACK_HEIGHT, TRACK_TOP, BAR_HEIGHT
    global THUMB_INSET, AURA_EXPAND, AURA_TOP_GAP, AURA_BOTTOM_GAP
    global AURA_TRACK_BOTTOM, AURA_BLUR, SHADOW_BLUR, COUNTDOWN_GAP
    UI_SCALE = normalize_ui_scale(ui_scale)
    DPI_SCALE = max(0.5, min(4.0, float(dpi_scale)))
    s = UI_SCALE * DPI_SCALE
    PANEL_WIDTH = max(6, round(BASE_PANEL_WIDTH * s))
    PANEL_HEIGHT = max(4, round(BASE_PANEL_HEIGHT * s))
    TRACK_LEFT = round(BASE_TRACK_LEFT * s)
    TRACK_WIDTH = max(3, round(BASE_TRACK_WIDTH * s))
    TRACK_HEIGHT = max(2, round(BASE_TRACK_HEIGHT * s))
    TRACK_TOP = round(BASE_TRACK_TOP * s)
    BAR_HEIGHT = max(1, round(BASE_BAR_HEIGHT * s))
    THUMB_INSET = max(1, round(BASE_THUMB_INSET * s))
    AURA_EXPAND = max(1, round(BASE_AURA_EXPAND * s))
    AURA_TOP_GAP = max(1, round(BASE_AURA_TOP_GAP * s))
    AURA_BOTTOM_GAP = max(1, round(BASE_AURA_BOTTOM_GAP * s))
    AURA_TRACK_BOTTOM = max(1, round(BASE_AURA_TRACK_BOTTOM * s))
    AURA_BLUR = BASE_AURA_BLUR * s
    SHADOW_BLUR = BASE_SHADOW_BLUR * s
    COUNTDOWN_GAP = max(1, round(BASE_COUNTDOWN_GAP * s))


def set_ui_scale(scale: float) -> float:
    """Apply one of the supported compact/full control sizes."""
    apply_metrics(scale, DPI_SCALE)
    return UI_SCALE


def set_dpi_scale(dpi_scale: float) -> float:
    """Apply the current monitor DPI factor without changing the size option."""
    apply_metrics(UI_SCALE, dpi_scale)
    return DPI_SCALE


def scale_for_dpi(dpi: int) -> float:
    return max(0.5, min(4.0, (dpi or 96) / 96.0))


def load_settings() -> dict:
    try:
        with SETTINGS_FILE.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_settings(value: dict) -> None:
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = SETTINGS_FILE.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
        temporary.replace(SETTINGS_FILE)
    except OSError:
        # Position memory is convenience state; failure must not stop the tray app.
        pass

WS_POPUP = 0x80000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
SW_SHOWNOACTIVATE = 4
SW_HIDE = 0
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
HWND_TOPMOST = -1
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0
AC_SRC_ALPHA = 1
DIB_RGB_COLORS = 0
BI_RGB = 0
VK_RCONTROL = 0xA3
VK_SPACE = 0x20
WM_DESTROY = 0x0002
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_TIMER = 0x0113
WM_ERASEBKGND = 0x0014
WM_NCHITTEST = 0x0084
HTCLIENT = 1
MK_LBUTTON = 0x0001
MF_STRING = 0x0000
MF_CHECKED = 0x00000008
MF_SEPARATOR = 0x00000800
TPM_RETURNCMD = 0x0100
TPM_RIGHTBUTTON = 0x0002
ID_LOCK = 1000
ID_CLOSE = 1001
SEPARATOR = "sep"
MONITOR_DEFAULTTONEAREST = 2
GA_ROOT = 2
GW_HWNDPREV = 3
# Only the taskbar bar itself is allowed to repaint above the control.  Its
# flyouts (quick settings, tray overflow) and other applications' tray menus are
# topmost popups too and must keep their z-order.
TASKBAR_CLASSES = (
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
)


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
                ("SourceConstantAlpha", ctypes.c_byte), ("AlphaFormat", ctypes.c_byte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 1)]


LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HANDLE), ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE), ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HANDLE),
    ]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("message", wintypes.UINT),
                ("wParam", wintypes.WPARAM), ("lParam", wintypes.LPARAM),
                ("time", wintypes.DWORD), ("pt", POINT)]


user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
WINDOWS: dict[int, "AlphaSleepSlider"] = {}


def configure_api() -> None:
    """Declare pointer-sized Win32 signatures; default ctypes integers truncate HWNDs."""
    user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = (wintypes.HWND, wintypes.HWND,
                                     wintypes.LPCWSTR, wintypes.LPCWSTR)
    user32.FindWindowExW.restype = wintypes.HWND
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(RECT))
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = ()
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.restype = ctypes.c_int
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.ShowWindow.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = (ctypes.POINTER(POINT),)
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.RegisterClassExW.argtypes = (ctypes.POINTER(WNDCLASSEX),)
    user32.RegisterClassExW.restype = ctypes.c_ushort
    user32.CreateWindowExW.argtypes = (
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
        wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    )
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT,
                                      wintypes.WPARAM, wintypes.LPARAM)
    user32.DefWindowProcW.restype = LRESULT
    user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    wintypes.UINT)
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.UpdateLayeredWindow.argtypes = (
        wintypes.HWND, wintypes.HDC, ctypes.POINTER(POINT), ctypes.POINTER(SIZE),
        wintypes.HDC, ctypes.POINTER(POINT), wintypes.DWORD,
        ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD,
    )
    user32.UpdateLayeredWindow.restype = wintypes.BOOL
    user32.GetDC.argtypes = (wintypes.HWND,)
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
    user32.ReleaseDC.restype = ctypes.c_int
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetMessageW.argtypes = (ctypes.POINTER(MSG), wintypes.HWND,
                                   wintypes.UINT, wintypes.UINT)
    user32.GetMessageW.restype = ctypes.c_int
    user32.SetTimer.argtypes = (wintypes.HWND, ctypes.c_size_t, wintypes.UINT,
                                ctypes.c_void_p)
    user32.SetTimer.restype = ctypes.c_size_t
    user32.KillTimer.argtypes = (wintypes.HWND, ctypes.c_size_t)
    user32.KillTimer.restype = wintypes.BOOL
    gdi32.CreateCompatibleDC.argtypes = (wintypes.HDC,)
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateDIBSection.argtypes = (wintypes.HDC, ctypes.POINTER(BITMAPINFO),
                                       wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       wintypes.HANDLE, wintypes.DWORD)
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = (wintypes.HDC,)
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.CreateCompatibleBitmap.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int)
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.GetDIBits.argtypes = (wintypes.HDC, wintypes.HBITMAP, wintypes.UINT,
                                wintypes.UINT, ctypes.c_void_p,
                                ctypes.POINTER(BITMAPINFO), wintypes.UINT)
    gdi32.GetDIBits.restype = ctypes.c_int
    user32.PrintWindow.argtypes = (wintypes.HWND, wintypes.HDC, wintypes.UINT)
    user32.PrintWindow.restype = wintypes.BOOL
    user32.MonitorFromPoint.argtypes = (POINT, wintypes.DWORD)
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
    user32.GetDpiForWindow.restype = wintypes.UINT
    user32.SetCapture.argtypes = (wintypes.HWND,)
    user32.SetCapture.restype = wintypes.HWND
    user32.ReleaseCapture.argtypes = ()
    user32.ReleaseCapture.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT,
                                    wintypes.WPARAM, wintypes.LPARAM)
    user32.PostMessageW.restype = wintypes.BOOL
    user32.DestroyWindow.argtypes = (wintypes.HWND,)
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = (ctypes.POINTER(MSG),)
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = (ctypes.POINTER(MSG),)
    user32.DispatchMessageW.restype = LRESULT
    user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
    user32.GetWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user32.GetAncestor.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = (POINT,)
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.LoadCursorW.argtypes = (wintypes.HINSTANCE, ctypes.c_void_p)
    user32.LoadCursorW.restype = wintypes.HANDLE


def configure_win32() -> None:
    """Opt into per-monitor v2 DPI awareness so rects are true physical pixels."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == -4
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def taskbar_rect() -> RECT | None:
    rect = RECT()
    hwnd = user32.FindWindowW("Shell_TrayWnd", None)
    return rect if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(rect)) else None


def window_dpi(hwnd: int) -> int:
    try:
        dpi = int(user32.GetDpiForWindow(hwnd))
        if dpi > 0:
            return dpi
    except Exception:
        pass
    return 96


def find_descendant_window(parent: int, class_name: str) -> int:
    """Depth-first search for a child window matching class_name."""
    child = user32.FindWindowExW(parent, None, class_name, None)
    if child:
        return int(child)
    sub = user32.FindWindowExW(parent, None, None, None)
    while sub:
        found = find_descendant_window(int(sub), class_name)
        if found:
            return found
        sub = user32.FindWindowExW(parent, sub, None, None)
    return 0


def taskbar_clock_rect(taskbar_hwnd: int) -> RECT | None:
    """Locate the taskbar clock area (TrayClockWClass or TrayNotifyWnd fallback)."""
    if not taskbar_hwnd:
        return None
    clock_hwnd = find_descendant_window(taskbar_hwnd, "TrayClockWClass")
    if clock_hwnd:
        rect = RECT()
        if user32.GetWindowRect(clock_hwnd, ctypes.byref(rect)):
            if rect.right - rect.left >= 40 and rect.bottom - rect.top >= 20:
                return rect
    tray_notify = find_descendant_window(taskbar_hwnd, "TrayNotifyWnd")
    if tray_notify:
        notify_rect = RECT()
        if user32.GetWindowRect(tray_notify, ctypes.byref(notify_rect)):
            if notify_rect.right - notify_rect.left >= 40 and notify_rect.bottom - notify_rect.top >= 20:
                # Estimate the clock column at the right side of TrayNotifyWnd.
                scale = window_dpi(taskbar_hwnd) / 96.0
                est_width = min(notify_rect.right - notify_rect.left, round(108 * scale))
                est = RECT(
                    notify_rect.right - est_width,
                    notify_rect.top,
                    notify_rect.right,
                    notify_rect.bottom,
                )
                return est
    return None


CLOCK_GEOMETRY_CACHE: dict[int, dict] = {}
# The taskbar date string changes at most once a day, so re-reading the clock
# costs a PrintWindow round trip only a few times per hour.
CLOCK_REFRESH_SECONDS = 300.0


def print_window_image(hwnd: int) -> tuple[Image.Image, RECT] | None:
    """Render a window into an RGBA image; independent of what is on screen."""
    if not hwnd:
        return None
    rect = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        return None
    screen_dc = user32.GetDC(None)
    memory_dc = gdi32.CreateCompatibleDC(screen_dc)
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    previous = gdi32.SelectObject(memory_dc, bitmap)
    try:
        # PW_RENDERFULLCONTENT: Windows 11 draws the tray clock through XAML, so a
        # plain WM_PRINT based capture comes back empty.
        user32.PrintWindow(hwnd, memory_dc, 2)
        info = BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        buffer = ctypes.create_string_buffer(max(4, width * height * 4))
        if not gdi32.GetDIBits(memory_dc, bitmap, 0, height, buffer,
                               ctypes.byref(info), 0):
            return None
        image = Image.frombuffer("RGBA", (width, height), buffer.raw,
                                 "raw", "BGRA", 0, 1)
        return image, rect
    finally:
        gdi32.SelectObject(memory_dc, previous)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(None, screen_dc)


def text_mask(image: Image.Image) -> list[list[bool]]:
    """Threshold each scan line against its own background colour."""
    width, height = image.size
    pixels = image.load()
    luminance = [[0.299 * pixels[x, y][0] + 0.587 * pixels[x, y][1]
                  + 0.114 * pixels[x, y][2] for x in range(width)]
                 for y in range(height)]
    mask = []
    for y in range(height):
        row = sorted(luminance[y])
        background = row[width // 2]
        mask.append([abs(value - background) > 32 for value in luminance[y]])
    return mask


def text_components(mask: list[list[bool]], width: int, height: int,
                    min_pixels: int = 6) -> list[tuple[int, int, int, int]]:
    """8-connected components, small enough for a taskbar sized strip."""
    seen = [[False] * width for _ in range(height)]
    found = []
    for y in range(height):
        for x in range(width):
            if not mask[y][x] or seen[y][x]:
                continue
            stack = [(x, y)]
            seen[y][x] = True
            left = right = x
            top = bottom = y
            count = 0
            while stack:
                cx, cy = stack.pop()
                count += 1
                left = min(left, cx)
                right = max(right, cx)
                top = min(top, cy)
                bottom = max(bottom, cy)
                for nx in (cx - 1, cx, cx + 1):
                    for ny in (cy - 1, cy, cy + 1):
                        if (0 <= nx < width and 0 <= ny < height
                                and mask[ny][nx] and not seen[ny][nx]):
                            seen[ny][nx] = True
                            stack.append((nx, ny))
            if count >= min_pixels:
                found.append((left, top, right, bottom))
    return found


def group_text_lines(components: list[tuple[int, int, int, int]],
                     tolerance: float) -> list[list[tuple[int, int, int, int]]]:
    """Group glyph boxes into text lines by vertical centre."""
    lines: list[dict] = []
    for component in sorted(components, key=lambda c: (c[1] + c[3]) / 2):
        centre = (component[1] + component[3]) / 2
        for line in lines:
            if abs(line["centre"] - centre) <= tolerance:
                line["components"].append(component)
                line["centre"] = sum((c[1] + c[3]) / 2
                                     for c in line["components"]) / len(line["components"])
                break
        else:
            lines.append({"centre": centre, "components": [component]})
    return [line["components"] for line in lines]


def cluster_horizontally(components: list[tuple[int, int, int, int]],
                         gap: int) -> list[dict]:
    """Split one text line into horizontal runs separated by a wide gap."""
    clusters: list[dict] = []
    for component in sorted(components):
        if clusters and component[0] - clusters[-1]["right"] <= gap:
            cluster = clusters[-1]
            cluster["right"] = max(cluster["right"], component[2])
            cluster["top"] = min(cluster["top"], component[1])
            cluster["bottom"] = max(cluster["bottom"], component[3])
        else:
            clusters.append({"left": component[0], "right": component[2],
                             "top": component[1], "bottom": component[3]})
    return clusters


def measure_clock_text(taskbar_hwnd: int) -> dict | None:
    """Locate the date line's left edge and the time line's centre, in screen px."""
    captured = print_window_image(taskbar_hwnd)
    if captured is None:
        return None
    image, rect = captured
    scale = scale_for_dpi(window_dpi(taskbar_hwnd))
    region_left = max(0, image.width - int(230 * scale))
    crop = image.crop((region_left, 0, image.width, image.height))
    width, height = crop.size
    mask = text_mask(crop)
    components = text_components(mask, width, height)
    if not components:
        return None
    clusters: list[dict] = []
    for line in group_text_lines(components, max(2.0, 5 * scale)):
        clusters.extend(cluster_horizontally(line, max(4, round(8 * scale))))
    if not clusters:
        return None
    # The date is the bottom line of the clock and the widest text run there.
    lower_half = [c for c in clusters if c["bottom"] >= height * 0.55]
    date = max(lower_half or clusters, key=lambda c: c["right"] - c["left"])
    date_width = date["right"] - date["left"]
    if date_width < round(24 * scale):
        return None
    date_centre = (date["left"] + date["right"]) / 2
    above = [c for c in clusters
             if c["bottom"] <= date["top"] + 1
             and c["left"] < date["right"] and c["right"] > date["left"]
             and (c["right"] - c["left"]) < date_width]
    if not above:
        return None
    clock_line = min(above, key=lambda c: abs((c["left"] + c["right"]) / 2 - date_centre))
    line_height = clock_line["bottom"] - clock_line["top"]
    if line_height < round(5 * scale) or line_height > round(30 * scale):
        return None
    return {
        "date_left": rect.left + region_left + date["left"],
        "date_right": rect.left + region_left + date["right"],
        "date_top": rect.top + date["top"],
        "date_bottom": rect.top + date["bottom"],
        "time_top": rect.top + clock_line["top"],
        "time_bottom": rect.top + clock_line["bottom"],
        "time_center": rect.top + (clock_line["top"] + clock_line["bottom"]) / 2,
        "taskbar": (rect.left, rect.top, rect.right, rect.bottom),
        "measured": time.monotonic(),
    }


def clock_text_geometry(taskbar_hwnd: int, force: bool = False) -> dict | None:
    """Cached clock text geometry; refreshed when the taskbar moves or time passes."""
    key = int(taskbar_hwnd or 0)
    cached = CLOCK_GEOMETRY_CACHE.get(key)
    rect = taskbar_rect()
    current = (rect.left, rect.top, rect.right, rect.bottom) if rect else None
    if cached and not force:
        fresh = time.monotonic() - cached.get("measured", 0.0) < CLOCK_REFRESH_SECONDS
        if fresh and cached.get("taskbar") == current:
            return cached
    measured = measure_clock_text(taskbar_hwnd)
    if measured is not None:
        CLOCK_GEOMETRY_CACHE[key] = measured
        return measured
    if cached and cached.get("taskbar") == current:
        return cached
    return None


def low_word_signed(value: int) -> int:
    return ctypes.c_short(value & 0xFFFF).value


def high_word_signed(value: int) -> int:
    return ctypes.c_short((value >> 16) & 0xFFFF).value


def screen_cursor() -> POINT:
    point = POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point


def register_class() -> None:
    instance = kernel32.GetModuleHandleW(None)
    window_class = WNDCLASSEX()
    window_class.cbSize = ctypes.sizeof(WNDCLASSEX)
    window_class.lpfnWndProc = WINDOW_PROC
    window_class.hInstance = instance
    window_class.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))
    window_class.lpszClassName = CLASS_NAME
    atom = user32.RegisterClassExW(ctypes.byref(window_class))
    if not atom and kernel32.GetLastError() != 1410:
        raise ctypes.WinError()


class AlphaSleepSlider:
    def __init__(self, dry_run: bool) -> None:
        settings = load_settings()
        saved_scale = settings.get("scale")
        if isinstance(saved_scale, (int, float)):
            set_ui_scale(saved_scale)
        self.dry_run = dry_run
        self.hwnd = 0
        self.progress = 0.0
        self.locked = bool(settings.get("locked", DEFAULT_LOCKED))
        self.dock_to_clock = bool(settings.get("dock_to_clock", DEFAULT_DOCK_TO_CLOCK))
        saved_x = settings.get("x")
        saved_y = settings.get("y")
        if isinstance(saved_x, int) and isinstance(saved_y, int):
            self.saved_position = (saved_x, saved_y)
        else:
            self.saved_position = DEFAULT_POSITION
        self.dragging_thumb = False
        self.dragging_window = False
        self.window_offset = (0, 0)
        self.user_positioned = False
        self.spring_from = 0.0
        self.spring_started: float | None = None
        self.countdown_started: float | None = None
        self.space_was_down = False
        self.ctrl_was_down = self.ctrl_is_down()
        self.last_ctrl_tap: float | None = None
        # Explorer's taskbar is itself topmost.  Keep a light-weight watchdog
        # because clicking it may raise it above an unrelated tool window.
        self.last_topmost_enforce = 0.0
        self.last_dock_sync = 0.0
        self.last_dpi_check = 0.0
        self.taskbar_hwnd = 0
        self.hidden_for_fullscreen = False

    def clock_dock_position(self) -> tuple[int, int] | None:
        """Left edge on the date line, vertical centre on the time line."""
        if not self.taskbar_hwnd:
            self.taskbar_hwnd = user32.FindWindowW("Shell_TrayWnd", None)
        track_center_offset = TRACK_TOP + TRACK_HEIGHT / 2
        clock = clock_text_geometry(self.taskbar_hwnd)
        if clock is not None:
            # The switch's track starts exactly where the date text starts...
            x = int(round(clock["date_left"] - TRACK_LEFT))
            # ...and sits level with the time line above the date.
            y = int(round(clock["time_center"] - track_center_offset))
            return (x, y)
        # Fallback for shells where the clock text cannot be read: keep the old
        # estimate so the switch still lands next to the clock.
        fallback = taskbar_clock_rect(self.taskbar_hwnd)
        if fallback is None:
            return None
        dpi_scale = scale_for_dpi(window_dpi(self.taskbar_hwnd))
        date_left = fallback.left + round(4 * dpi_scale)
        clock_height = fallback.bottom - fallback.top
        time_row_center_y = fallback.top + round(clock_height * 0.30)
        return (int(date_left - TRACK_LEFT), int(round(time_row_center_y - track_center_offset)))

    def sync_dock_position(self, force: bool = False) -> None:
        if not self.dock_to_clock or self.dragging_window or not self.hwnd:
            return
        now = time.monotonic()
        if not force and now - self.last_dock_sync < 0.5:
            return
        self.last_dock_sync = now
        target = self.clock_dock_position()
        if target is None:
            return
        rect = RECT()
        if user32.GetWindowRect(self.hwnd, ctypes.byref(rect)):
            if (rect.left == target[0] and rect.top == target[1]
                    and rect.right - rect.left == PANEL_WIDTH
                    and rect.bottom - rect.top == PANEL_HEIGHT):
                return
        user32.SetWindowPos(
            self.hwnd, None, target[0], target[1], PANEL_WIDTH, PANEL_HEIGHT,
            SWP_NOZORDER | SWP_NOACTIVATE,
        )

    def sync_dpi(self, force: bool = False) -> bool:
        """Rescale the artwork when the taskbar DPI or the window DPI changes."""
        now = time.monotonic()
        if not force and now - self.last_dpi_check < 1.0:
            return False
        self.last_dpi_check = now
        dpi = window_dpi(self.taskbar_hwnd or self.hwnd)
        wanted = scale_for_dpi(dpi)
        if not force and abs(wanted - DPI_SCALE) < 0.01:
            return False
        set_dpi_scale(wanted)
        if self.hwnd:
            user32.SetWindowPos(self.hwnd, None, 0, 0, PANEL_WIDTH, PANEL_HEIGHT,
                                SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
            if self.dock_to_clock:
                self.sync_dock_position(force=True)
            self.draw()
        return True

    def create(self) -> None:
        rect = taskbar_rect()
        self.taskbar_hwnd = user32.FindWindowW("Shell_TrayWnd", None)
        # Size the artwork for this monitor before measuring where to dock.
        set_dpi_scale(scale_for_dpi(window_dpi(self.taskbar_hwnd)))
        docked = self.clock_dock_position() if self.dock_to_clock else None
        if docked is not None:
            x, y = docked
        elif self.saved_position is not None:
            x, y = self.saved_position
        elif rect:
            x = rect.left + (rect.right - rect.left - PANEL_WIDTH) // 2
            # Explorer owns the taskbar surface and can paint above a layered tool window.
            # Keep the control visually attached while placing it just above the taskbar.
            y = rect.top - PANEL_HEIGHT - 6
        else:
            x, y = 100, 100
        style = WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_NOACTIVATE
        self.hwnd = user32.CreateWindowExW(
            style, CLASS_NAME, APP_NAME, WS_POPUP, x, y, PANEL_WIDTH, PANEL_HEIGHT,
            # A WS_POPUP with this argument is an owned window, rather than a
            # child.  An owned popup is always kept above its owner (the taskbar).
            # That prevents Explorer from covering the slider after a taskbar click.
            self.taskbar_hwnd or None, None, kernel32.GetModuleHandleW(None), None,
        )
        if not self.hwnd:
            raise ctypes.WinError()
        WINDOWS[int(self.hwnd)] = self
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, x, y, PANEL_WIDTH, PANEL_HEIGHT,
                            SWP_NOACTIVATE)
        self.draw()
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        user32.SetTimer(self.hwnd, 1, FRAME_INTERVAL_MS, None)
        self.save_position()

    def save_position(self) -> None:
        if not self.hwnd:
            return
        rect = RECT()
        if not user32.GetWindowRect(self.hwnd, ctypes.byref(rect)):
            return
        save_settings({
            "x": int(rect.left),
            "y": int(rect.top),
            "scale": float(UI_SCALE),
            "locked": bool(self.locked),
            "dock_to_clock": bool(self.dock_to_clock),
        })

    def _owned_by_taskbar(self, hwnd: int) -> bool:
        """True only for the taskbar bar itself, not for its flyout popups."""
        if not hwnd:
            return False
        if self.taskbar_hwnd and hwnd == self.taskbar_hwnd:
            return True
        buffer = ctypes.create_unicode_buffer(64)
        if user32.GetClassNameW(hwnd, buffer, 64):
            return buffer.value in TASKBAR_CLASSES
        return False

    def _overlaps_control(self, hwnd: int) -> bool:
        """True when that window actually covers part of the control."""
        other = RECT()
        mine = RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(other)):
            return False
        if not user32.GetWindowRect(self.hwnd, ctypes.byref(mine)):
            return False
        return (other.left < mine.right and other.right > mine.left
                and other.top < mine.bottom and other.bottom > mine.top)

    def _taskbar_is_above(self) -> bool:
        """True when only the taskbar (nothing foreign) is stacked above us.

        Open tray menus from other applications are topmost popups as well, and
        they usually reach down to the taskbar edge, so they overlap the control.
        Re-asserting HWND_TOPMOST while such a menu is open shoved the menu below
        the slider and made it look cut off.  Therefore the watchdog only fires
        when the taskbar is what is covering us.
        """
        taskbar_above = False
        previous = user32.GetWindow(self.hwnd, GW_HWNDPREV)
        while previous:
            if user32.IsWindowVisible(previous):
                if self._owned_by_taskbar(previous):
                    taskbar_above = True
                elif self._overlaps_control(previous):
                    return False
            previous = user32.GetWindow(previous, GW_HWNDPREV)
        return taskbar_above

    def ensure_above_taskbar(self) -> None:
        """Restore topmost z-order without moving the control or stealing focus.

        Explorer repaints its taskbar surface above layered tool windows, so the
        control has to re-assert the topmost band every now and then.  Doing that
        unconditionally also pushed every open tray menu of other applications
        below the control (they looked clipped), so the re-assert is skipped
        whenever anything but the taskbar is covering us.
        """
        now = time.monotonic()
        if now - self.last_topmost_enforce < 0.25:
            return
        self.last_topmost_enforce = now
        if not self._taskbar_is_above():
            return
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def set_ui_scale(self, scale: float) -> float:
        """Resize the live layered window while keeping its center fixed."""
        old_rect = RECT()
        if self.hwnd:
            user32.GetWindowRect(self.hwnd, ctypes.byref(old_rect))
        applied = set_ui_scale(scale)
        if self.hwnd:
            old_width = old_rect.right - old_rect.left
            old_height = old_rect.bottom - old_rect.top
            new_x = old_rect.left + (old_width - PANEL_WIDTH) // 2
            new_y = old_rect.top + (old_height - PANEL_HEIGHT) // 2
            user32.SetWindowPos(
                self.hwnd, None, new_x, new_y, PANEL_WIDTH, PANEL_HEIGHT,
                SWP_NOZORDER | SWP_NOACTIVATE,
            )
            if self.dock_to_clock:
                self.sync_dock_position(force=True)
            self.draw()
            self.save_position()
        return applied

    @staticmethod
    def rect_covers_monitor(window: RECT, monitor: RECT, tolerance: int = 2) -> bool:
        """Treat a borderless window covering a monitor as full screen."""
        return (window.left <= monitor.left + tolerance
                and window.top <= monitor.top + tolerance
                and window.right >= monitor.right - tolerance
                and window.bottom >= monitor.bottom - tolerance)

    @staticmethod
    def is_desktop_shell_class(class_name: str) -> bool:
        """Progman / WorkerW are Explorer's desktop canvases, not full-screen apps."""
        return class_name in {"Progman", "WorkerW"}

    @staticmethod
    def window_class_name(hwnd: int) -> str:
        name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, name, len(name))
        return name.value

    def foreground_is_fullscreen(self) -> bool:
        foreground = user32.GetForegroundWindow()
        # The slider never takes focus, but omit both of our shell-related
        # windows so restoring the taskbar cannot hide the control.
        if not foreground or foreground in (self.hwnd, self.taskbar_hwnd):
            return False
        if self.is_desktop_shell_class(self.window_class_name(foreground)):
            return False
        monitor = user32.MonitorFromWindow(self.taskbar_hwnd or foreground,
                                           MONITOR_DEFAULTTONEAREST)
        if not monitor:
            return False
        monitor_info = MONITORINFO()
        monitor_info.cbSize = ctypes.sizeof(MONITORINFO)
        window_rect = RECT()
        return bool(user32.GetMonitorInfoW(monitor, ctypes.byref(monitor_info))
                    and user32.GetWindowRect(foreground, ctypes.byref(window_rect))
                    and self.rect_covers_monitor(window_rect, monitor_info.rcMonitor))

    def sync_fullscreen_visibility(self) -> None:
        should_hide = self.foreground_is_fullscreen()
        if should_hide == self.hidden_for_fullscreen:
            return
        self.hidden_for_fullscreen = should_hide
        if should_hide:
            user32.ShowWindow(self.hwnd, SW_HIDE)
        else:
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            self.last_topmost_enforce = 0.0
            self.ensure_above_taskbar()

    @staticmethod
    def clamp(value: float) -> float:
        return max(0.0, min(1.0, value))

    @staticmethod
    def space_is_down() -> bool:
        return bool(user32.GetAsyncKeyState(VK_SPACE) & 0x8000)

    @staticmethod
    def ctrl_is_down() -> bool:
        return bool(user32.GetAsyncKeyState(VK_RCONTROL) & 0x8000)

    def check_double_ctrl(self) -> bool:
        """Detect two quick Right-Ctrl taps while idle to start the countdown."""
        ctrl_down = self.ctrl_is_down()
        triggered = False
        if ctrl_down and not self.ctrl_was_down:
            now = time.monotonic()
            if self.last_ctrl_tap is not None and (now - self.last_ctrl_tap) <= DOUBLE_CTRL_INTERVAL:
                self.last_ctrl_tap = None
                triggered = True
            else:
                self.last_ctrl_tap = now
        self.ctrl_was_down = ctrl_down
        return triggered

    def thumb_center(self) -> float:
        radius = TRACK_HEIGHT / 2
        return TRACK_LEFT + radius + (TRACK_WIDTH - 2 * radius) * self.progress

    def is_in_track(self, x: int, y: int) -> bool:
        return (TRACK_LEFT <= x <= TRACK_LEFT + TRACK_WIDTH
                and TRACK_TOP <= y <= TRACK_TOP + TRACK_HEIGHT)

    def is_on_thumb(self, x: int, y: int) -> bool:
        radius = TRACK_HEIGHT / 2 - 1
        cy = TRACK_TOP + TRACK_HEIGHT / 2
        return (x - self.thumb_center()) ** 2 + (y - cy) ** 2 <= radius ** 2

    def pointer_progress(self, x: int) -> float:
        radius = TRACK_HEIGHT / 2
        return self.clamp((x - (TRACK_LEFT + radius)) / (TRACK_WIDTH - 2 * radius))

    def handle(self, message: int, wparam: int, lparam: int) -> int | None:
        if message == WM_ERASEBKGND:
            return 1
        if message == WM_NCHITTEST:
            return HTCLIENT
        if message == WM_TIMER:
            self.tick()
            return 0
        if message == WM_LBUTTONDOWN:
            self.on_press(low_word_signed(lparam), high_word_signed(lparam))
            return 0
        if message == WM_MOUSEMOVE and (wparam & MK_LBUTTON):
            self.on_motion(low_word_signed(lparam), high_word_signed(lparam))
            return 0
        if message == WM_LBUTTONUP:
            self.on_release(low_word_signed(lparam), high_word_signed(lparam))
            return 0
        if message == WM_RBUTTONUP:
            self.show_menu()
            return 0
        if message == WM_DESTROY:
            self.save_position()
            user32.KillTimer(self.hwnd, 1)
            WINDOWS.pop(int(self.hwnd), None)
            user32.PostQuitMessage(0)
            return 0
        return None

    def on_press(self, x: int, y: int) -> None:
        if self.countdown_started is not None:
            return
        self.spring_started = None
        if self.is_on_thumb(x, y):
            self.dragging_thumb = True
            user32.SetCapture(self.hwnd)
        elif not self.locked and self.is_in_track(x, y):
            self.dragging_window = True
            rect = RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
            cursor = screen_cursor()
            self.window_offset = (cursor.x - rect.left, cursor.y - rect.top)
            user32.SetCapture(self.hwnd)

    def on_motion(self, x: int, y: int) -> None:
        if self.countdown_started is not None:
            return
        if self.dragging_thumb:
            self.progress = self.pointer_progress(x)
            self.draw()
        elif self.dragging_window:
            cursor = screen_cursor()
            new_x = cursor.x - self.window_offset[0]
            new_y = cursor.y - self.window_offset[1]
            user32.SetWindowPos(self.hwnd, None, new_x, new_y, 0, 0,
                                SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
            self.dock_to_clock = False
            self.user_positioned = True

    def on_release(self, x: int, y: int) -> None:
        if self.countdown_started is not None:
            return
        if self.dragging_window:
            self.dragging_window = False
            user32.ReleaseCapture()
            self.save_position()
            return
        if not self.dragging_thumb:
            return
        self.dragging_thumb = False
        user32.ReleaseCapture()
        self.progress = self.pointer_progress(x)
        if self.progress >= TRIGGER_PROGRESS:
            self.progress = 1.0
            self.begin_countdown()
        else:
            self.spring_from = self.progress
            self.spring_started = time.monotonic()

    def begin_countdown(self) -> None:
        self.space_was_down = self.space_is_down()
        self.countdown_started = time.monotonic()
        self.draw(countdown_frac=0.0)

    def cancel_countdown(self) -> None:
        self.countdown_started = None
        self.progress = 0.0
        self.draw()

    def tick(self) -> None:
        self.sync_fullscreen_visibility()
        if not self.hidden_for_fullscreen:
            self.sync_dpi()
            self.sync_dock_position()
            self.ensure_above_taskbar()
        if self.countdown_started is not None:
            self.last_ctrl_tap = None
            self.ctrl_was_down = self.ctrl_is_down()
            space_down = self.space_is_down()
            if space_down and not self.space_was_down:
                self.cancel_countdown()
                return
            self.space_was_down = space_down
            elapsed = time.monotonic() - self.countdown_started
            if elapsed >= COUNTDOWN_SECONDS:
                self.countdown_started = None
                self.progress = 0.0
                self.draw()
                if not self.dry_run:
                    ctypes.windll.powrprof.SetSuspendState(False, True, False)
                return
            self.draw(countdown_frac=elapsed / COUNTDOWN_SECONDS)
            return
        if not self.dragging_thumb and not self.dragging_window and self.check_double_ctrl():
            self.spring_started = None
            self.progress = 1.0
            self.begin_countdown()
            return
        if self.spring_started is None:
            return
        elapsed_ms = (time.monotonic() - self.spring_started) * 1000
        t = self.clamp(elapsed_ms / SPRING_DURATION_MS)
        self.progress = self.spring_from * (1 - t) ** 3
        self.draw()
        if t >= 1:
            self.progress = 0.0
            self.spring_started = None
            self.draw()

    def menu_items(self) -> list[tuple]:
        """Items shared by the overlay and the tray icon."""
        return [
            ("锁定位置", ID_LOCK, self.locked),
            (SEPARATOR,),
            ("关闭睡眠开关", ID_CLOSE, False),
        ]

    def show_menu(self) -> None:
        if self.countdown_started is not None:
            return
        from sleep_slider_menu import PopupMenu

        cursor = screen_cursor()
        command = PopupMenu(self.hwnd).show(cursor.x, cursor.y, self.menu_items())
        self.on_menu_command(command)

    def on_menu_command(self, command: int) -> None:
        if command == ID_LOCK:
            self.locked = not self.locked
            self.draw()
            self.save_position()
        elif command == ID_CLOSE:
            user32.DestroyWindow(self.hwnd)

    def draw(self, countdown_frac: float | None = None) -> None:
        image = self.render_switch(self.progress, countdown_frac, self.locked)
        update_layered_window(self.hwnd, image)

    @staticmethod
    def premultiplied_bgra(image: Image.Image) -> bytes:
        """UpdateLayeredWindow requires pre-multiplied colors for partial alpha."""
        rgba = image.convert("RGBA").tobytes()
        bgra = bytearray(len(rgba))
        for offset in range(0, len(rgba), 4):
            red, green, blue, alpha = rgba[offset:offset + 4]
            bgra[offset] = blue * alpha // 255
            bgra[offset + 1] = green * alpha // 255
            bgra[offset + 2] = red * alpha // 255
            bgra[offset + 3] = alpha
        return bytes(bgra)

    @staticmethod
    def render_switch(progress: float, countdown_frac: float | None = None,
                      locked: bool = False) -> Image.Image:
        """Draw the control at 8×, preserving genuine per-pixel alpha."""
        s = RENDER_SCALE
        width, height = PANEL_WIDTH * s, PANEL_HEIGHT * s
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        left, top = TRACK_LEFT * s, TRACK_TOP * s
        right, bottom = left + TRACK_WIDTH * s, top + TRACK_HEIGHT * s
        radius = TRACK_HEIGHT * s // 2
        if not locked:
            # A transparent glassy aura: subtle navy above, stronger cyan below.
            # It follows the switch outline, while the button itself remains opaque.
            aura_mask = Image.new("L", (width, height), 0)
            aura_draw = ImageDraw.Draw(aura_mask)
            expand = AURA_EXPAND * s
            aura_draw.rounded_rectangle((left - expand, top - expand,
                                        right + expand, bottom + AURA_TRACK_BOTTOM * s),
                                      radius=radius + expand, fill=255)
            aura_mask = aura_mask.filter(ImageFilter.GaussianBlur(AURA_BLUR * s))
            aura = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            aura_draw = ImageDraw.Draw(aura)
            aura_top = top - AURA_TOP_GAP * s
            aura_bottom = bottom + AURA_BOTTOM_GAP * s
            for y in range(max(0, aura_top), min(height, aura_bottom)):
                fraction = max(0.0, min(1.0, (y - aura_top) / (aura_bottom - aura_top)))
                red = int(3 * (1 - fraction))
                green = int(22 + 118 * fraction)
                blue = int(112 + 135 * fraction)
                opacity = int(76 + 64 * fraction)
                aura_draw.line((0, y, width, y), fill=(red, green, blue, opacity))
            aura.putalpha(ImageChops.multiply(aura.getchannel("A"), aura_mask))
            image.alpha_composite(aura)
            draw = ImageDraw.Draw(image)
        # Windows 11's compact switch proportions: graphite when off, accent blue when on.
        track_fill = (0, 120, 212, 255) if progress >= 0.5 else (38, 41, 50, 255)
        track_outline = (31, 151, 240, 255) if progress >= 0.5 else (171, 177, 190, 255)
        draw.rounded_rectangle((left, top, right, bottom), radius=radius,
                               fill=track_fill, outline=track_outline, width=s)
        thumb_radius = max(1, radius - THUMB_INSET * s)
        thumb_left, thumb_right = left + radius, right - radius
        thumb_x = round(thumb_left + (thumb_right - thumb_left) * progress)
        thumb_y = (top + bottom) // 2
        shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).ellipse(
            (thumb_x - thumb_radius, thumb_y - thumb_radius + s,
             thumb_x + thumb_radius, thumb_y + thumb_radius + s),
            fill=(0, 0, 0, 78),
        )
        image.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(SHADOW_BLUR * s)))
        draw = ImageDraw.Draw(image)
        draw.ellipse((thumb_x - thumb_radius, thumb_y - thumb_radius,
                      thumb_x + thumb_radius, thumb_y + thumb_radius),
                     fill=(229, 231, 235, 255), outline=(202, 207, 216, 255), width=s)
        if countdown_frac is not None:
            # Thin orange progress bar under the track, filling over the countdown.
            frac = max(0.0, min(1.0, countdown_frac))
            bar_left, bar_top = TRACK_LEFT * s, (TRACK_TOP + TRACK_HEIGHT + COUNTDOWN_GAP) * s
            bar_right, bar_bottom = (TRACK_LEFT + TRACK_WIDTH) * s, bar_top + BAR_HEIGHT * s
            draw.rounded_rectangle((bar_left, bar_top, bar_right, bar_bottom),
                                   radius=s, fill=(58, 62, 70, 170))
            fill_right = bar_left + (bar_right - bar_left) * frac
            if fill_right - bar_left >= BAR_HEIGHT * s:
                draw.rounded_rectangle((bar_left, bar_top, fill_right, bar_bottom),
                                       radius=s, fill=(255, 140, 0, 255))
        return image.resize((PANEL_WIDTH, PANEL_HEIGHT), Image.Resampling.LANCZOS)


def update_layered_window(hwnd: int, image: Image.Image) -> None:
    """Blit an RGBA image onto a layered window with per-pixel alpha."""
    if not hwnd:
        return
    width, height = image.size
    raw = AlphaSleepSlider.premultiplied_bgra(image)
    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = BI_RGB
    screen_dc = user32.GetDC(None)
    memory_dc = gdi32.CreateCompatibleDC(screen_dc)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(screen_dc, ctypes.byref(info), DIB_RGB_COLORS,
                                    ctypes.byref(bits), None, 0)
    if not bitmap or not bits:
        raise ctypes.WinError()
    previous = gdi32.SelectObject(memory_dc, bitmap)
    try:
        ctypes.memmove(bits, raw, len(raw))
        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        destination = POINT(rect.left, rect.top)
        source = POINT(0, 0)
        size = SIZE(width, height)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        if not user32.UpdateLayeredWindow(hwnd, screen_dc, ctypes.byref(destination),
                                          ctypes.byref(size), memory_dc, ctypes.byref(source),
                                          0, ctypes.byref(blend), ULW_ALPHA):
            raise ctypes.WinError()
    finally:
        gdi32.SelectObject(memory_dc, previous)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(None, screen_dc)


@WNDPROC
def WINDOW_PROC(hwnd: int, message: int, wparam: int, lparam: int) -> int:
    app = WINDOWS.get(int(hwnd))
    if app is not None:
        result = app.handle(message, wparam, lparam)
        if result is not None:
            return result
    return user32.DefWindowProcW(hwnd, message, wparam, lparam)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="test without putting Windows to sleep")
    args = parser.parse_args()
    configure_api()
    configure_win32()
    register_class()
    app = AlphaSleepSlider(args.dry_run)
    app.create()
    message = MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(message))
        user32.DispatchMessageW(ctypes.byref(message))


if __name__ == "__main__":
    main()
