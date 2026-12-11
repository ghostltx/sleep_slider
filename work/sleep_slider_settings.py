"""Single settings window: every option of the switch in one place.

The window is a plain Win32 dialog-style top level window built from standard
controls (checkbox, static text, trackbar, button) so it behaves exactly like the
rest of Windows while still scaling with the monitor DPI.  All changes are
applied to the live control immediately; there is no OK/Apply step.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

import sleep_slider_alpha as core

user32 = core.user32
gdi32 = core.gdi32
kernel32 = core.kernel32

CLASS_NAME = "SleepSliderSettingsWindow"
WINDOW_TITLE = "睡眠开关设置"

# --- window styles / messages ------------------------------------------------
WIN_STYLE = 0x00C00000 | 0x00080000 | 0x10000000 | 0x04000000  # caption|sysmenu|visible|clipchildren
WIN_EX_STYLE = 0x00010000                                      # WS_EX_CONTROLPARENT
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_TABSTOP = 0x00010000
WS_GROUP = 0x00020000
BS_AUTOCHECKBOX = 0x00000003
BS_PUSHBUTTON = 0x00000000
BS_DEFPUSHBUTTON = 0x00000001
SS_LEFT = 0x00000000
SS_RIGHT = 0x00000002
TBS_HORZ = 0x0000
TBS_AUTOTICKS = 0x0001
TBS_NOTICKS = 0x0010

WM_CREATE = 0x0001
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_HSCROLL = 0x0114
WM_KEYDOWN = 0x0100
WM_SETFONT = 0x0030
WM_DPICHANGED = 0x02E0
BM_SETCHECK = 0x00F1
BM_GETCHECK = 0x00F0
BST_CHECKED = 1
BST_UNCHECKED = 0
TBM_GETPOS = 0x0400
TBM_SETPOS = 0x0405
TBM_SETRANGE = 0x0406
TBM_SETTICFREQ = 0x0414
TBM_SETPAGESIZE = 0x0415
TBM_SETLINESIZE = 0x0417
IDCANCEL = 2
SW_SHOW = 5
SW_HIDE = 0
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
VK_ESCAPE = 0x1B

# --- control ids -------------------------------------------------------------
ID_VISIBLE = 5001
ID_LOCKED = 5002
ID_DOCKED = 5003
ID_TRACKBAR = 5004
ID_VALUE = 5005
ID_HINT = 5006
ID_EXIT = 5007

# --- layout in 96 dpi logical pixels ----------------------------------------
CLIENT_WIDTH = 352
CLIENT_HEIGHT = 268
MARGIN = 18
ROW_HEIGHT = 24
CHECK_WIDTH = 300

WNDPROC = ctypes.WINFUNCTYPE(core.LRESULT, wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM)
WINDOWS: dict[int, "SettingsWindow"] = {}
CLASS_REGISTERED = False


def configure_api() -> None:
    user32.CreateWindowExW  # already typed by sleep_slider_alpha.configure_api
    user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT,
                                    wintypes.WPARAM, wintypes.LPARAM)
    user32.SendMessageW.restype = core.LRESULT
    user32.SetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
    user32.SetWindowTextW.restype = wintypes.BOOL
    user32.AdjustWindowRectEx.argtypes = (ctypes.POINTER(core.RECT), wintypes.DWORD,
                                          wintypes.BOOL, wintypes.DWORD)
    user32.AdjustWindowRectEx.restype = wintypes.BOOL
    user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
    user32.GetDpiForWindow.restype = wintypes.UINT
    user32.IsDialogMessageW.argtypes = (wintypes.HWND, ctypes.POINTER(core.MSG))
    user32.IsDialogMessageW.restype = wintypes.BOOL
    user32.SetFocus.argtypes = (wintypes.HWND,)
    user32.SetFocus.restype = wintypes.HWND
    user32.GetParent.argtypes = (wintypes.HWND,)
    user32.GetParent.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = (wintypes.HWND,)
    user32.DestroyWindow.restype = wintypes.BOOL
    gdi32.CreateFontW.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wintypes.LPCWSTR)
    gdi32.CreateFontW.restype = wintypes.HANDLE
    gdi32.DeleteObject.argtypes = (wintypes.HANDLE,)
    gdi32.DeleteObject.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def window_proc(hwnd, message, wparam, lparam):
    try:
        window = WINDOWS.get(int(hwnd))
        if window is not None:
            result = window.handle(message, wparam, lparam)
            if result is not None:
                return result
    except Exception:
        # A failing Python callback would otherwise freeze the window.
        pass
    return user32.DefWindowProcW(hwnd, message, wparam, lparam)


WNDPROC_REF = WNDPROC(window_proc)


def register_class() -> None:
    global CLASS_REGISTERED
    if CLASS_REGISTERED:
        return
    instance = kernel32.GetModuleHandleW(None)
    window_class = core.WNDCLASSEX()
    window_class.cbSize = ctypes.sizeof(core.WNDCLASSEX)
    window_class.style = 0x0003  # CS_HREDRAW | CS_VREDRAW
    window_class.lpfnWndProc = WNDPROC_REF
    window_class.hInstance = instance
    window_class.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))
    window_class.hbrBackground = ctypes.c_void_p(16)  # COLOR_WINDOW + 1
    window_class.lpszClassName = CLASS_NAME
    # RegisterClassExW fails with ERROR_CLASS_ALREADY_EXISTS when the window was
    # created earlier in this process, which is fine.
    user32.RegisterClassExW(ctypes.byref(window_class))
    CLASS_REGISTERED = True


class SettingsWindow:
    """Owns the dialog window; all state lives in the controller."""

    def __init__(self, controller) -> None:
        self.controller = controller
        self.hwnd = 0
        self.dpi = 96
        self.font = 0
        self.visible_box = 0
        self.locked_box = 0
        self.dock_box = 0
        self.caption_label = 0
        self.trackbar = 0
        self.value_label = 0
        self.hint_label = 0
        self.close_button = 0
        self.exit_button = 0

    # --- lifecycle ----------------------------------------------------------
    def show(self) -> None:
        configure_api()
        register_class()
        if self.hwnd and user32.IsWindow(self.hwnd):
            self.sync_from_state()
            user32.ShowWindow(self.hwnd, SW_SHOW)
            user32.SetForegroundWindow(self.hwnd)
            return
        self.create()

    def create(self) -> None:
        owner = self.controller.hwnd
        self.dpi = self.window_dpi(owner)
        style = WIN_STYLE
        rect = core.RECT(0, 0, self.scale(CLIENT_WIDTH), self.scale(CLIENT_HEIGHT))
        user32.AdjustWindowRectEx(ctypes.byref(rect), style, False, WIN_EX_STYLE)
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        x, y = self.initial_position(width, height, owner)
        self.hwnd = user32.CreateWindowExW(
            WIN_EX_STYLE, CLASS_NAME, WINDOW_TITLE, style,
            x, y, width, height, None, None, kernel32.GetModuleHandleW(None), None)
        if not self.hwnd:
            raise ctypes.WinError()
        WINDOWS[int(self.hwnd)] = self
        self.build_controls()
        self.sync_from_state()
        user32.ShowWindow(self.hwnd, SW_SHOW)
        user32.SetForegroundWindow(self.hwnd)

    def destroy(self) -> None:
        if self.hwnd and user32.IsWindow(self.hwnd):
            WINDOWS.pop(int(self.hwnd), None)
            user32.DestroyWindow(self.hwnd)
        self.hwnd = 0

    def hide(self) -> None:
        if self.hwnd:
            user32.ShowWindow(self.hwnd, SW_HIDE)

    # --- geometry -----------------------------------------------------------
    def scale(self, value: int) -> int:
        return max(1, int(round(value * self.dpi / 96.0)))

    @staticmethod
    def window_dpi(hwnd: int) -> int:
        dpi = core.window_dpi(hwnd) if hwnd else 0
        return dpi or 96

    def initial_position(self, width: int, height: int, owner: int) -> tuple[int, int]:
        monitor = user32.MonitorFromWindow(owner or self.hwnd, core.MONITOR_DEFAULTTONEAREST)
        info = core.MONITORINFO()
        info.cbSize = ctypes.sizeof(core.MONITORINFO)
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            work = info.rcWork
        else:
            work = core.RECT(0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
        x = work.left + ((work.right - work.left) - width) // 2
        y = work.top + ((work.bottom - work.top) - height) // 2
        return max(work.left, x), max(work.top, y)

    def build_controls(self) -> None:
        self.refresh_font()
        self.visible_box = self.add_control(
            "BUTTON", "显示桌面睡眠开关", BS_AUTOCHECKBOX | WS_TABSTOP, ID_VISIBLE)
        self.locked_box = self.add_control(
            "BUTTON", "锁定位置", BS_AUTOCHECKBOX | WS_TABSTOP, ID_LOCKED)
        self.dock_box = self.add_control(
            "BUTTON", "嵌入任务栏时间区域", BS_AUTOCHECKBOX | WS_TABSTOP, ID_DOCKED)
        self.caption_label = self.add_control("STATIC", "显示大小", SS_LEFT, 0)
        self.value_label = self.add_control("STATIC", "100%", SS_RIGHT, ID_VALUE)
        self.trackbar = self.add_control(
            "msctls_trackbar32", "", TBS_HORZ | TBS_AUTOTICKS | WS_TABSTOP, ID_TRACKBAR)
        self.hint_label = self.add_control(
            "STATIC", "每格 10%，范围 30% - 200%", SS_LEFT, ID_HINT)
        self.exit_button = self.add_control(
            "BUTTON", "退出程序", BS_PUSHBUTTON | WS_TABSTOP, ID_EXIT)
        self.close_button = self.add_control(
            "BUTTON", "关闭", BS_DEFPUSHBUTTON | WS_TABSTOP, IDCANCEL)
        self.configure_trackbar()
        self.layout_controls()

    def add_control(self, class_name: str, text: str, style: int, control_id: int,
                    font: bool = True) -> int:
        hwnd = user32.CreateWindowExW(
            0, class_name, text, WS_CHILD | WS_VISIBLE | style,
            0, 0, 10, 10, self.hwnd, control_id,
            kernel32.GetModuleHandleW(None), None)
        if hwnd and font and self.font:
            user32.SendMessageW(hwnd, WM_SETFONT, self.font, 1)
        return hwnd

    def refresh_font(self) -> None:
        height = -max(9, int(round(9 * self.dpi / 72.0)))
        new_font = gdi32.CreateFontW(height, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0,
                                     "Microsoft YaHei UI")
        if not new_font:
            new_font = gdi32.CreateFontW(height, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0,
                                         "Microsoft YaHei")
        if self.font:
            gdi32.DeleteObject(self.font)
        self.font = new_font

    def configure_trackbar(self) -> None:
        low = int(round(core.MIN_UI_SCALE * 100))
        high = int(round(core.MAX_UI_SCALE * 100))
        step = int(round(core.UI_SCALE_STEP * 100))
        user32.SendMessageW(self.trackbar, TBM_SETRANGE, 1, (high << 16) | low)
        user32.SendMessageW(self.trackbar, TBM_SETTICFREQ, step, 0)
        user32.SendMessageW(self.trackbar, TBM_SETLINESIZE, 1, step)
        user32.SendMessageW(self.trackbar, TBM_SETPAGESIZE, 0, step * 2)

    def layout_controls(self) -> None:
        width = self.scale(CLIENT_WIDTH)
        margin = self.scale(MARGIN)
        row = self.scale(ROW_HEIGHT)
        field = width - margin * 2
        self.place(self.visible_box, margin, self.scale(16), self.scale(CHECK_WIDTH), row)
        self.place(self.locked_box, margin, self.scale(16) + row + self.scale(6),
                   self.scale(CHECK_WIDTH), row)
        self.place(self.dock_box, margin, self.scale(16) + (row + self.scale(6)) * 2,
                   self.scale(CHECK_WIDTH), row)
        label_y = self.scale(16) + (row + self.scale(6)) * 3 + self.scale(8)
        self.place(self.caption_label, margin, label_y, field // 2, row)
        self.place(self.value_label, margin + field // 2, label_y, field // 2, row)
        self.place(self.trackbar, margin, label_y + row + self.scale(6), field, self.scale(46))
        self.place(self.hint_label, margin, label_y + row + self.scale(56), field, self.scale(20))
        button_y = self.scale(CLIENT_HEIGHT) - self.scale(46)
        button_w = self.scale(112)
        self.place(self.exit_button, margin, button_y, button_w, self.scale(30))
        self.place(self.close_button, width - margin - button_w, button_y, button_w,
                   self.scale(30))

    def place(self, hwnd: int, x: int, y: int, width: int, height: int) -> None:
        if hwnd:
            user32.SetWindowPos(hwnd, None, x, y, width, height, SWP_NOZORDER)

    # --- state --------------------------------------------------------------
    def sync_from_state(self) -> None:
        state = self.controller.settings_state()
        self.set_check(self.visible_box, state["visible"])
        self.set_check(self.locked_box, state["locked"])
        self.set_check(self.dock_box, state["dock_to_clock"])
        self.set_scale_value(state["scale"])

    def set_check(self, hwnd: int, checked: bool) -> None:
        if hwnd:
            user32.SendMessageW(hwnd, BM_SETCHECK,
                                BST_CHECKED if checked else BST_UNCHECKED, 0)

    def set_scale_value(self, scale: float) -> None:
        percent = int(round(scale * 100))
        if self.trackbar:
            user32.SendMessageW(self.trackbar, TBM_SETPOS, 1, percent)
        if self.value_label:
            user32.SetWindowTextW(self.value_label, f"{percent}%")

    def handle(self, message: int, wparam: int, lparam: int):
        if message == WM_COMMAND:
            control_id = int(wparam) & 0xFFFF
            notification = (int(wparam) >> 16) & 0xFFFF
            return self.on_command(control_id, notification)
        if message == WM_HSCROLL:
            self.on_scale_scroll()
            return 0
        if message == WM_DPICHANGED:
            self.on_dpi_changed(wparam, lparam)
            return 0
        if message == WM_CLOSE:
            self.hide()
            return 0
        if message == WM_KEYDOWN and int(wparam) == VK_ESCAPE:
            self.hide()
            return 0
        if message == WM_DESTROY:
            WINDOWS.pop(int(self.hwnd), None)
            if self.font:
                gdi32.DeleteObject(self.font)
                self.font = 0
            self.hwnd = 0
            return 0
        return None

    def on_command(self, control_id: int, notification: int):
        if control_id == IDCANCEL:
            self.hide()
            return 0
        if control_id == ID_EXIT:
            self.hide()
            self.controller.request_exit()
            return 0
        if notification != 0:      # BN_CLICKED
            return None
        if control_id == ID_VISIBLE:
            self.controller.apply_setting("visible", self.is_checked(self.visible_box))
        elif control_id == ID_LOCKED:
            self.controller.apply_setting("locked", self.is_checked(self.locked_box))
        elif control_id == ID_DOCKED:
            self.controller.apply_setting("dock_to_clock", self.is_checked(self.dock_box))
        else:
            return None
        # The controller may have adjusted related options (docking implies locked).
        self.sync_from_state()
        return 0

    @staticmethod
    def is_checked(hwnd: int) -> bool:
        return bool(user32.SendMessageW(hwnd, BM_GETCHECK, 0, 0) == BST_CHECKED)

    def on_scale_scroll(self) -> None:
        percent = int(user32.SendMessageW(self.trackbar, TBM_GETPOS, 0, 0))
        step = int(round(core.UI_SCALE_STEP * 100))
        snapped = int(round(percent / step)) * step
        snapped = max(int(round(core.MIN_UI_SCALE * 100)),
                      min(int(round(core.MAX_UI_SCALE * 100)), snapped))
        if snapped != percent:
            user32.SendMessageW(self.trackbar, TBM_SETPOS, 1, snapped)
        scale = core.normalize_ui_scale(snapped / 100.0)
        self.controller.apply_setting("scale", scale)
        if self.value_label:
            user32.SetWindowTextW(self.value_label, f"{int(round(scale * 100))}%")

    def on_dpi_changed(self, wparam: int, lparam: int) -> None:
        self.dpi = (int(wparam) >> 16) or 96
        pointer = ctypes.cast(ctypes.c_void_p(lparam), ctypes.POINTER(core.RECT))
        suggested = pointer.contents
        user32.SetWindowPos(self.hwnd, None, suggested.left, suggested.top,
                            suggested.right - suggested.left,
                            suggested.bottom - suggested.top,
                            SWP_NOZORDER | SWP_NOACTIVATE)
        self.refresh_font()
        for control in (self.visible_box, self.locked_box, self.dock_box,
                        self.caption_label, self.value_label, self.trackbar,
                        self.hint_label, self.exit_button, self.close_button):
            if control and self.font:
                user32.SendMessageW(control, WM_SETFONT, self.font, 1)
        self.layout_controls()
