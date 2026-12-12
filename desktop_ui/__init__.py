"""Desktop presentation boundary, independent of system adapters and entrypoint."""
import customtkinter as ctk

from .controls import (
    WidgetFactory, FULL_SIZE, FULL_MIN_SIZE, COL_KEYS, COL_MIN_WIDTHS,
    AUTO_TARGET_LABEL, _ui_font_family, _compact_popup, apply_dropdown, apply_switch,
)
from .shell import ShellView
from .power_page import PowerView
from .startup_page import StartupView
from .settings_page import SettingsView

__all__ = [
    "DesktopView", "FULL_SIZE", "FULL_MIN_SIZE", "COL_KEYS", "COL_MIN_WIDTHS",
    "AUTO_TARGET_LABEL", "_ui_font_family", "_compact_popup", "apply_dropdown", "apply_switch",
]


class DesktopView(ShellView, PowerView, StartupView, SettingsView, WidgetFactory, ctk.CTk):
    """Presentation mixins compose into a normal Tk root without startup side effects."""
