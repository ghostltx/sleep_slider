"""DPI-aware popup menu for the sleep slider.

Windows keeps native menus at 96-DPI metrics for per-monitor DPI-aware
processes, so a CreatePopupMenu menu looks tiny on a 4K display.  This module
draws the menu with Pillow into a layered window and scales every metric by the
monitor DPI, which keeps it the same physical size on 100% and 200% monitors.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import sleep_slider_alpha as core

user32 = core.user32
gdi32 = core.gdi32
kernel32 = core.kernel32

MENU_CLASS_NAME = "SleepSliderMenuWindow"
MENU_WINDOWS: dict[int, "PopupMenu"] = {}

WM_ACTIVATE = 0x0006
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_TIMER = 0x0113
WM_ERASEBKGND = 0x0014
WM_NCHITTEST = 0x0084
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_CAPTURECHANGED = 0x0215
WM_DESTROY = 0x0002
WM_DPICHANGED = 0x02E0
HTCLIENT = 1
WA_INACTIVE = 0
VK_ESCAPE = 0x1B
VK_UP = 0x26
VK_DOWN = 0x28
VK_RETURN = 0x0D
VK_SPACE = 0x20

# All metrics below are logical pixels at 96 DPI; every one of them is scaled by
# the monitor DPI factor before drawing.
ITEM_HEIGHT = 32.0
TEXT_SIZE = 13.0
PAD_X = 12.0
PAD_Y = 6.0
CHECK_COLUMN = 26.0
SEPARATOR_HEIGHT = 10.0
CORNER_RADIUS = 8.0
SHADOW_BLUR = 7.0
SHADOW_OFFSET = 2.0
SHADOW_MARGIN = 14.0
MIN_PANEL_WIDTH = 168.0
SUPERSAMPLE = 3

SEPARATOR = "sep"

LIGHT_THEME = {
    "panel": (249, 249, 249, 255),
    "border": (0, 0, 0, 40),
    "text": (28, 28, 28, 255),
    "hover": (0, 0, 0, 20),
    "separator": (0, 0, 0, 30),
    "check": (0, 95, 184, 255),
    "shadow": (0, 0, 0, 46),
}

DARK_THEME = {
    "panel": (43, 43, 43, 255),
    "border": (255, 255, 255, 36),
    "text": (238, 238, 238, 255),
    "hover": (255, 255, 255, 28),
    "separator": (255, 255, 255, 34),
    "check": (96, 190, 255, 255),
    "shadow": (0, 0, 0, 110),
}

_FONT_CACHE: dict[int, ImageFont.FreeTypeFont] = {}


def load_font(size: int) -> ImageFont.FreeTypeFont:
    """Load the Windows UI font, preferring the Chinese UI face."""
    size = max(8, int(size))
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    windir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("msyh.ttc", "msyhl.ttc", "segoeui.ttf", "arial.ttf"):
        path = windir / name
        if not path.exists():
            continue
        try:
            font = ImageFont.truetype(str(path), size)
        except OSError:
            continue
        _FONT_CACHE[size] = font
        return font
    font = ImageFont.load_default()
    _FONT_CACHE[size] = font
    return font


def system_uses_dark_theme() -> bool:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return int(value) == 0
    except (OSError, ValueError, TypeError):
        return True


def theme_for_system() -> dict:
    return DARK_THEME if system_uses_dark_theme() else LIGHT_THEME


def layout(items: list[tuple], scale: float) -> dict:
    """Compute panel size and per-item rects for the given DPI scale."""
    font = load_font(round(TEXT_SIZE * scale * SUPERSAMPLE))
    scale_ss = scale * SUPERSAMPLE
    item_height = max(10, round(ITEM_HEIGHT * scale))
    separator_height = max(3, round(SEPARATOR_HEIGHT * scale))
    pad_x = max(4, round(PAD_X * scale))
    pad_y = max(2, round(PAD_Y * scale))
    check_column = max(8, round(CHECK_COLUMN * scale))
    radius = max(2, round(CORNER_RADIUS * scale))
    margin = max(4, round(SHADOW_MARGIN * scale))
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    widest = 0
    for item in items:
        if item[0] == SEPARATOR:
            continue
        bbox = probe.textbbox((0, 0), item[0], font=font)
        widest = max(widest, bbox[2] - bbox[0])
    text_width = widest / SUPERSAMPLE
    panel_width = max(round(MIN_PANEL_WIDTH * scale),
                      pad_x * 2 + check_column + round(text_width) + max(4, round(10 * scale)))
    rows = []
    y = pad_y
    for index, item in enumerate(items):
        height = separator_height if item[0] == SEPARATOR else item_height
        rows.append({"kind": item[0], "top": y, "bottom": y + height, "index": index,
                     "item": item})
        y += height
    panel_height = y + pad_y
    return {
        "scale": scale,
        "scale_ss": scale_ss,
        "font": font,
        "item_height": item_height,
        "separator_height": separator_height,
        "pad_x": pad_x,
        "pad_y": pad_y,
        "check_column": check_column,
        "radius": radius,
        "margin": margin,
        "panel_width": panel_width,
        "panel_height": panel_height,
        "rows": rows,
        "window_width": panel_width + margin * 2,
        "window_height": panel_height + margin * 2,
    }


def draw_check(draw: ImageDraw.ImageDraw, left: float, top: float, size: float,
               color: tuple) -> None:
    """Draw a crisp check mark with three round-capped segments."""
    width = max(1, round(size * 0.14))
    points = [
        (left + size * 0.10, top + size * 0.55),
        (left + size * 0.40, top + size * 0.85),
        (left + size * 0.92, top + size * 0.16),
    ]
    draw.line(points, fill=color, width=width, joint="curve")


def build_image(items: list[tuple], scale: float, theme: dict) -> tuple[Image.Image, dict]:
    """Render the menu to an RGBA image; returns the image and its layout."""
    plan = layout(items, scale)
    k = plan["scale_ss"]
    width, height = plan["window_width"], plan["window_height"]
    canvas = Image.new("RGBA", (round(width * k), round(height * k)), (0, 0, 0, 0))
    margin = plan["margin"]
    panel_w = plan["panel_width"]
    panel_h = plan["panel_height"]
    radius = plan["radius"]

    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (margin * k, (margin + SHADOW_OFFSET * scale) * k,
         (margin + panel_w) * k, (margin + panel_h + SHADOW_OFFSET * scale) * k),
        radius=radius * k, fill=theme["shadow"])
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(SHADOW_BLUR * scale * k)))

    panel = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(panel).rounded_rectangle(
        (margin * k, margin * k, (margin + panel_w) * k, (margin + panel_h) * k),
        radius=radius * k, fill=theme["panel"],
        outline=theme["border"], width=max(1, round(scale * k * 0.5)))
    canvas.alpha_composite(panel)

    text_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(text_layer)
    for row in plan["rows"]:
        if row["kind"] == SEPARATOR:
            line_y = (margin + (row["top"] + row["bottom"]) / 2) * k
            draw.line((margin * k, line_y, (margin + panel_w) * k, line_y),
                      fill=theme["separator"], width=max(1, round(scale * k * 0.5)))
            continue
        label, _command, checked = row["item"][0], row["item"][1], row["item"][2]
        center_y = margin + (row["top"] + row["bottom"]) / 2
        text_left = margin + plan["pad_x"] + plan["check_column"]
        draw.text((text_left * k, center_y * k), label, font=plan["font"],
                  fill=theme["text"], anchor="lm")
        if checked:
            size = plan["check_column"] * 0.56
            left = margin + plan["pad_x"] * 0.62 + (plan["check_column"] - size) / 2
            draw_check(draw, left * k, (center_y - size / 2) * k, size * k,
                       theme["check"])
    canvas.alpha_composite(text_layer)
    final = canvas.resize((round(width), round(height)), Image.Resampling.LANCZOS)
    plan["image"] = final
    return final, plan


def register_class() -> None:
    if getattr(register_class, "done", False):
        return
    instance = kernel32.GetModuleHandleW(None)
    window_class = core.WNDCLASSEX()
    window_class.cbSize = ctypes.sizeof(core.WNDCLASSEX)
    window_class.lpfnWndProc = MENU_WINDOW_PROC
    window_class.hInstance = instance
    window_class.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))
    window_class.lpszClassName = MENU_CLASS_NAME
    atom = user32.RegisterClassExW(ctypes.byref(window_class))
    if not atom and kernel32.GetLastError() != 1410:
        raise ctypes.WinError()
    register_class.done = True


class PopupMenu:
    """A small self-drawn menu that replaces TrackPopupMenu."""

    def __init__(self, owner: int = 0) -> None:
        self.owner = owner
        self.hwnd = 0
        self.plan: dict = {}
        self.theme = theme_for_system()
        self.hovered = -1
        self.result = 0
        self.visible = False
        self.dragging = False
        self.items: list[tuple] = []
        self.image: Image.Image | None = None

    # ---- layout helpers -------------------------------------------------
    def panel_point(self, x: int, y: int) -> tuple[float, float]:
        margin = self.plan["margin"]
        return x - margin, y - margin

    def row_at(self, x: int, y: int) -> dict | None:
        if not self.plan:
            return None
        px, py = self.panel_point(x, y)
        for row in self.plan["rows"]:
            if row["top"] <= py < row["bottom"]:
                return row if row["kind"] != SEPARATOR else None
        return None

    # ---- show / dismiss -------------------------------------------------
    def show(self, x: int, y: int, items: list[tuple]) -> int:
        """Show the menu so its panel's top-right corner sits near (x, y)."""
        register_class()
        self.items = items
        self.theme = theme_for_system()
        scale = self.dpi_scale(x, y)
        image, plan = build_image(items, scale, self.theme)
        self.plan = plan
        margin = plan["margin"]
        monitor = user32.MonitorFromPoint(core.POINT(x, y), core.MONITOR_DEFAULTTONEAREST)
        work = core.RECT()
        monitor_info = core.MONITORINFO()
        monitor_info.cbSize = ctypes.sizeof(core.MONITORINFO)
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(monitor_info)):
            work = monitor_info.rcWork
        else:
            work = core.RECT(0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
        panel_x = x - plan["panel_width"]
        panel_y = y - plan["panel_height"]
        panel_x = max(work.left + 2, min(panel_x, work.right - plan["panel_width"] - 2))
        panel_y = max(work.top + 2, min(panel_y, work.bottom - plan["panel_height"] - 2))
        window_x = panel_x - margin
        window_y = panel_y - margin
        style = core.WS_EX_TOOLWINDOW | core.WS_EX_LAYERED | core.WS_EX_TOPMOST
        self.hwnd = user32.CreateWindowExW(
            style, MENU_CLASS_NAME, "SleepSliderMenu", core.WS_POPUP,
            window_x, window_y, plan["window_width"], plan["window_height"],
            self.owner or None, None, kernel32.GetModuleHandleW(None), None)
        if not self.hwnd:
            raise ctypes.WinError()
        MENU_WINDOWS[int(self.hwnd)] = self
        self.visible = True
        self.result = 0
        self.hovered = -1
        self.image = image
        self.paint()
        user32.SetWindowPos(self.hwnd, core.HWND_TOPMOST, window_x, window_y,
                            plan["window_width"], plan["window_height"], core.SWP_NOACTIVATE)
        user32.ShowWindow(self.hwnd, core.SW_SHOWNOACTIVATE)
        user32.SetForegroundWindow(self.hwnd)
        user32.SetCapture(self.hwnd)
        user32.SetTimer(self.hwnd, 1, 30, None)
        message = core.MSG()
        while self.visible:
            got = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
            if got <= 0:
                break
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        self.cleanup()
        return self.result

    def dismiss(self, result: int = 0) -> None:
        if not self.visible:
            return
        self.visible = False
        self.result = result
        if self.hwnd:
            user32.PostMessageW(self.hwnd, 0x0000, 0, 0)

    def cleanup(self) -> None:
        if not self.hwnd:
            return
        user32.KillTimer(self.hwnd, 1)
        user32.ReleaseCapture()
        hwnd = self.hwnd
        self.hwnd = 0
        MENU_WINDOWS.pop(int(hwnd), None)
        user32.DestroyWindow(hwnd)

    # ---- painting -------------------------------------------------------
    def paint(self) -> None:
        if not self.hwnd or not self.plan or self.image is None:
            return
        image = self.image.copy()
        if self.hovered >= 0:
            plan = self.plan
            row = next((r for r in plan["rows"] if r["index"] == self.hovered), None)
            if row is not None:
                k = plan["scale_ss"]
                margin = plan["margin"]
                size = (max(1, round(image.width * k)), max(1, round(image.height * k)))
                overlay = Image.new("RGBA", size, (0, 0, 0, 0))
                ImageDraw.Draw(overlay).rounded_rectangle(
                    ((margin + 4 * plan["scale"]) * k,
                     (margin + row["top"] + 1) * k,
                     (margin + plan["panel_width"] - 4 * plan["scale"]) * k,
                     (margin + row["bottom"] - 1) * k),
                    radius=(plan["radius"] - 2 * plan["scale"]) * k,
                    fill=self.theme["hover"])
                overlay = overlay.resize(image.size, Image.Resampling.LANCZOS)
                image = Image.alpha_composite(image, overlay)
        core.update_layered_window(self.hwnd, image)

    # ---- geometry -------------------------------------------------------
    def dpi_scale(self, x: int = 0, y: int = 0) -> float:
        """DPI factor of the monitor that will host the menu."""
        try:
            monitor = user32.MonitorFromPoint(core.POINT(int(x), int(y)),
                                              core.MONITOR_DEFAULTTONEAREST)
            if monitor:
                shcore = ctypes.windll.shcore
                shcore.GetDpiForMonitor.argtypes = (wintypes.HMONITOR, ctypes.c_int,
                                                    ctypes.POINTER(wintypes.UINT),
                                                    ctypes.POINTER(wintypes.UINT))
                dpi_x = wintypes.UINT()
                dpi_y = wintypes.UINT()
                if shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x),
                                           ctypes.byref(dpi_y)) == 0 and dpi_x.value:
                    return max(0.75, min(4.0, dpi_x.value / 96.0))
        except Exception:
            pass
        return core.scale_for_dpi(core.window_dpi(self.owner))

    # ---- message handling -----------------------------------------------
    def handle(self, message: int, wparam: int, lparam: int) -> int | None:
        if message == WM_ERASEBKGND:
            return 1
        if message == WM_NCHITTEST:
            return HTCLIENT
        if message == WM_MOUSEMOVE:
            self.on_move(core.low_word_signed(lparam), core.high_word_signed(lparam))
            return 0
        if message == WM_LBUTTONDOWN:
            self.dragging = True
            return 0
        if message == WM_LBUTTONUP:
            self.dragging = False
            self.on_click(core.low_word_signed(lparam), core.high_word_signed(lparam))
            return 0
        if message in (WM_RBUTTONUP, WM_MBUTTONUP):
            self.dismiss(0)
            return 0
        if message == WM_KEYDOWN or message == WM_SYSKEYDOWN:
            self.on_key(wparam)
            return 0
        if message == WM_TIMER:
            if user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000:
                self.dismiss(0)
            return 0
        if message == WM_CAPTURECHANGED:
            self.dismiss(0)
            return 0
        if message == WM_ACTIVATE:
            if (wparam & 0xFFFF) == WA_INACTIVE:
                self.dismiss(0)
            return 0
        if message == WM_DESTROY:
            MENU_WINDOWS.pop(int(self.hwnd), None)
            return 0
        return None

    def on_move(self, x: int, y: int) -> None:
        row = self.row_at(x, y)
        index = row["index"] if row else -1
        if index != self.hovered:
            self.hovered = index
            self.paint()

    def on_click(self, x: int, y: int) -> None:
        row = self.row_at(x, y)
        if row is None:
            self.dismiss(0)
        else:
            self.dismiss(row["item"][1])

    def on_key(self, key: int) -> None:
        selectable = [row for row in self.plan["rows"] if row["kind"] != SEPARATOR]
        if not selectable:
            self.dismiss(0)
            return
        if key == VK_ESCAPE:
            self.dismiss(0)
        elif key in (VK_DOWN, VK_UP):
            indexes = [row["index"] for row in selectable]
            if self.hovered not in indexes:
                self.hovered = indexes[0] if key == VK_DOWN else indexes[-1]
            else:
                step = 1 if key == VK_DOWN else -1
                self.hovered = indexes[(indexes.index(self.hovered) + step) % len(indexes)]
            self.paint()
        elif key in (VK_RETURN, VK_SPACE) and self.hovered >= 0:
            row = next((r for r in self.plan["rows"] if r["index"] == self.hovered), None)
            if row is not None:
                self.dismiss(row["item"][1])


@core.WNDPROC
def MENU_WINDOW_PROC(hwnd: int, message: int, wparam: int, lparam: int) -> int:
    menu = MENU_WINDOWS.get(int(hwnd))
    if menu is not None:
        try:
            result = menu.handle(message, wparam, lparam)
        except Exception:
            # A drawing failure must never leave the menu loop stuck.
            menu.dismiss(0)
            result = 0
        if result is not None:
            return result
    return user32.DefWindowProcW(hwnd, message, wparam, lparam)
