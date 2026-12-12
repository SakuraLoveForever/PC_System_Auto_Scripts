"""Shared themed controls and native Tk geometry helpers."""
from __future__ import annotations

import customtkinter as ctk
from tkinter import Frame as TkFrame, Menu, font as tkfont

from styles import STYLES, STYLE_ALIASES, DesignStyle
from ui_motion import MotionButton


class KeyboardControl:
    """Keep keyboard focus on the outer native frame, like MotionButton."""
    def focus_set(self):
        return TkFrame.focus_set(self)

    def focus_force(self):
        return TkFrame.focus_force(self)

    def focus(self):
        return self.focus_set()

    def _setup_keyboard(self, activate):
        TkFrame.configure(self, takefocus=lambda _path: self.winfo_viewable() and self.cget("state") != "disabled",
                          highlightthickness=1)

        def invoke(_event):
            if self.cget("state") != "disabled":
                activate()
            return "break"

        TkFrame.bind(self, "<Return>", invoke)
        TkFrame.bind(self, "<space>", invoke)


class KeyboardOptionMenu(KeyboardControl, ctk.CTkOptionMenu):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._setup_keyboard(self._open_dropdown_menu)
        TkFrame.bind(self, "<Down>", lambda event: (
            self._open_dropdown_menu() if self.cget("state") != "disabled" else None, "break")[1])


class KeyboardSwitch(KeyboardControl, ctk.CTkSwitch):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._setup_keyboard(self.toggle)

_UI_FONT = ""


def _ui_font_family() -> str:
    """Pick one installed family that covers both CJK and Latin.

    Windows ships Microsoft YaHei UI with Segoe UI metrics; Segoe UI alone has
    no CJK glyphs, which is why every Chinese label fell back to a second font.
    """
    global _UI_FONT
    if _UI_FONT:
        return _UI_FONT
    try:
        available = {name.lower(): name for name in tkfont.families()}
    except Exception:
        available = {}
    for candidate in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑",
                      "Noto Sans CJK SC", "Source Han Sans SC"):
        hit = available.get(candidate.lower())
        if hit:
            _UI_FONT = hit
            return hit
    _UI_FONT = "TkDefaultFont"
    return _UI_FONT

FULL_SIZE = "580x290"
FULL_MIN_SIZE = (510, 270)
COL_KEYS = ("name", "path", "source")
COL_MIN_WIDTHS = (75, 115, 66)
AUTO_TARGET_LABEL = "自动选择"

def apply_btn_style(btn: ctk.CTkButton, s: DesignStyle):
    """Style a primary button."""
    if isinstance(btn, MotionButton):
        btn.configure(disabled_fg_color=s.surface)
    btn.configure(fg_color=s.accent, hover_color=s.accent_hover,
                  text_color=s.accent_text, text_color_disabled=s.text_secondary,
                  border_color=s.accent_hover,
                  border_width=1,
                  corner_radius=min(s.button_radius, 18))


def apply_btn_secondary(btn: ctk.CTkButton, s: DesignStyle):
    """Style a CTkButton as a secondary/surface button."""
    if isinstance(btn, MotionButton):
        btn.configure(disabled_fg_color=s.surface)
    btn.configure(fg_color=s.card_elevated, hover_color=s.border_strong,
                  text_color=s.text_primary, text_color_disabled=s.text_secondary,
                  border_color=s.border,
                  border_width=1,
                  corner_radius=min(s.button_radius, 18))


def _compact_popup(menu: Menu, labels=()):
    menu.configure(borderwidth=1, activeborderwidth=0)
    for index, label in enumerate(labels):
        if menu.entrycget(index, "label") != label:
            menu.entryconfigure(index, label=label)


def apply_dropdown(dd: ctk.CTkOptionMenu, s: DesignStyle):
    """Style a CTkOptionMenu."""
    dd.configure(fg_color=s.surface, text_color=s.text_primary,
                 button_color=s.card_elevated, button_hover_color=s.border_strong,
                 corner_radius=8,
                 dropdown_fg_color=s.card, dropdown_text_color=s.text_primary,
                 dropdown_hover_color=s.card_elevated)
    # CTk rebuilds padded labels when values change and resets borders on DPI changes.
    menu = dd._dropdown_menu
    if not menu.cget("postcommand"):
        menu.configure(font=ctk.CTkFont(family=_ui_font_family(), size=12),
                       postcommand=lambda: _compact_popup(menu, dd.cget("values")))
    if isinstance(dd, KeyboardControl):
        TkFrame.configure(dd, highlightbackground=s.card, highlightcolor=s.accent)


def apply_entry(entry: ctk.CTkEntry, s: DesignStyle):
    """Style a CTkEntry."""
    entry.configure(fg_color=s.surface, text_color=s.text_primary,
                    placeholder_text_color=s.text_muted,
                    border_color=s.border,
                    border_width=1,
                    corner_radius=min(s.input_radius, 8))


def apply_switch(sw: ctk.CTkSwitch, s: DesignStyle):
    """Style a CTkSwitch."""
    # The transparent default border shrinks the track but leaves the thumb full height.
    sw.configure(switch_height=16, border_width=0,
                  progress_color=s.accent, button_color=s.text_primary,
                  text_color=s.text_primary)
    if isinstance(sw, KeyboardControl):
        TkFrame.configure(sw, highlightbackground=s.card, highlightcolor=s.accent)


def apply_card(card: ctk.CTkFrame, s: DesignStyle):
    """Style a card frame."""
    card.configure(fg_color=s.card, corner_radius=s.card_radius,
                   border_width=1, border_color=s.border)


def apply_surface(sf: ctk.CTkFrame, s: DesignStyle):
    """Style a surface frame."""
    sf.configure(fg_color=s.surface)


def _ellipsize(widget, message, width):
    text = message.replace("\n", " ")
    font = widget.cget("font")
    if isinstance(font, ctk.CTkFont):
        font = font.create_scaled_tuple(ctk.ScalingTracker.get_widget_scaling(widget))
    measure = tkfont.Font(root=widget, font=font).measure
    if measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if measure(text[:mid] + "…") <= width:
            low = mid
        else:
            high = mid - 1
    return text[:low] + "…"


class WidgetFactory:
    """Build consistent controls; application commands are supplied by the host."""
    def _reg(self, widget, styler):
        styler(widget, self._style)
        self._stylables.append((widget, styler))
        return widget

    def _switch_style(self, label: str):
        style = STYLES.get(STYLE_ALIASES.get(label, label))
        if style is None or style is self._style:
            return
        self._motion.finish_all()
        self._style = style
        self.cfg["style"] = self.cfg["ui_theme"] = style.name
        self._style_dropdown.set({"System": "系统深色", "Rem": "雷姆蓝调"}.get(style.name, style.name))
        self._persist_config()
        for widget, styler in self._stylables:
            styler(widget, style)
        self.configure(fg_color=style.canvas)
        self._root_frame.configure(fg_color=style.canvas)
        self._paint_page_art()
        self._update_nav_style()
        self._style_startup_table()
        self._fit_active_plan_name()
        self._fit_status_text()
        self._sync_monitor_feedback()
        self._update_tray_icon_color()
        focused = self.focus_get()
        if isinstance(focused, MotionButton):
            focused.configure(border_color=style.accent)
            focused.set_keyboard_focus(True, style.accent_text if focused._primary_action else style.accent)
        elif isinstance(getattr(focused, "master", None), ctk.CTkEntry):
            focused.master.configure(border_color=style.accent)

    def _label(self, parent, text="", *, size=13, role="text_primary", bold=False, **kwargs):
        kwargs.setdefault("anchor", "w")
        return self._reg(ctk.CTkLabel(parent, text=text,
                        font=ctk.CTkFont(family=_ui_font_family(), size=size,
                                         weight="bold" if bold else "normal"), **kwargs),
                         lambda widget, style: widget.configure(text_color=getattr(style, role)))

    def _button(self, parent, text, command, *, width=96, height=28, primary=False, transient=False, **kwargs):
        button = MotionButton(parent, motion=self._motion, text=text, command=command, width=width, height=height,
                               font=ctk.CTkFont(family=_ui_font_family(), size=12,
                                                weight="bold" if primary else "normal"), **kwargs)
        button._primary_action = primary
        styler = apply_btn_style if primary else apply_btn_secondary
        if transient:
            styler(button, self._style)
        else:
            self._reg(button, styler)
        TkFrame.configure(button, takefocus=lambda _path: button.winfo_viewable() and button.cget("state") != "disabled")

        def activate(_event):
            if button.cget("state") != "disabled":
                button.invoke()
            return "break"

        for key in ("<Return>", "<space>"):
            TkFrame.bind(button, key, activate)
        def focus_in(_event):
            button.configure(border_color=self._style.accent)
            button.set_keyboard_focus(True, self._style.accent_text if primary else self._style.accent)
        def focus_out(_event):
            button.configure(border_color=self._style.accent_hover if primary else self._style.border)
            button.set_keyboard_focus(False)
        TkFrame.bind(button, "<FocusIn>", focus_in)
        TkFrame.bind(button, "<FocusOut>", focus_out)
        return button

    def _entry(self, parent, width=120, **kwargs):
        entry = self._reg(ctk.CTkEntry(parent, width=width, height=28,
                         font=ctk.CTkFont(family=_ui_font_family(), size=12), **kwargs), apply_entry)
        entry.bind("<FocusIn>", lambda _: entry.configure(border_color=self._style.accent), add="+")
        entry.bind("<FocusOut>", lambda _: entry.configure(border_color=self._style.border), add="+")
        return entry

    def _dropdown(self, parent, values, width, command):
        return self._reg(KeyboardOptionMenu(parent, values=values, width=width, height=28,
                         dynamic_resizing=False, command=command,
                         font=ctk.CTkFont(family=_ui_font_family(), size=12)), apply_dropdown)

    def _card(self, parent):
        return self._reg(ctk.CTkFrame(parent), apply_card)
