from __future__ import annotations

import ctypes
import sys


_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36
_DWMWA_COLOR_DEFAULT = 0xFFFFFFFF


def _colorref(red: int, green: int, blue: int) -> int:
    return red | (green << 8) | (blue << 16)


def _set_attribute(dwm, hwnd: int, attribute: int, value) -> bool:
    result = dwm.DwmSetWindowAttribute(
        ctypes.c_void_p(hwnd),
        ctypes.c_uint(attribute),
        ctypes.byref(value),
        ctypes.c_uint(ctypes.sizeof(value)),
    )
    return result == 0


def apply_windows_titlebar_theme(window, theme: str) -> bool:
    """Keep the native Windows frame, but match its caption to the app theme."""
    if sys.platform != "win32":
        return False
    try:
        hwnd = int(window.winId())
        dwm = ctypes.windll.dwmapi
        enabled = ctypes.c_int(1 if theme == "dark" else 0)
        dark_mode_set = _set_attribute(dwm, hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE, enabled)
        if not dark_mode_set:
            # Windows 10 builds that implemented the private predecessor used 19.
            dark_mode_set = _set_attribute(dwm, hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, enabled)

        # Immersive dark mode officially follows the Windows system theme. On
        # Windows 11, set the native caption colors too so an app-level dark
        # theme does not retain a white title bar under a light system theme.
        if theme == "dark":
            caption = ctypes.c_uint(_colorref(17, 21, 28))
            text = ctypes.c_uint(_colorref(230, 237, 243))
        else:
            caption = ctypes.c_uint(_DWMWA_COLOR_DEFAULT)
            text = ctypes.c_uint(_DWMWA_COLOR_DEFAULT)
        caption_set = _set_attribute(dwm, hwnd, _DWMWA_CAPTION_COLOR, caption)
        text_set = _set_attribute(dwm, hwnd, _DWMWA_TEXT_COLOR, text)
        return dark_mode_set or caption_set or text_set
    except (AttributeError, OSError, OverflowError, TypeError, ValueError, ctypes.ArgumentError):
        pass
    return False
