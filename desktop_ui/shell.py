"""Navigation, shared status region and theme-aware artwork."""
from __future__ import annotations

import customtkinter as ctk
from tkinter import Frame as TkFrame

from .controls import _ellipsize, apply_surface

import rem_theme
from .icons import icon_image


class ShellView:
    def _paint_page_art(self):
        if not self._art_active():
            self._brand_icon.grid_forget()
            self._brand_icon.configure(image=None)
            # CTkLabel 5.2.2 does not clear its native Label when image=None.
            # Drop that Tcl image name before the CTkImage is released.
            self._brand_icon._label.configure(image="")
            return
        palette = self._theme_palette()
        ring = self._style.char_ring or self._style.accent
        self._brand_icon.configure(text="", image=ctk.CTkImage(
            light_image=rem_theme.rem_avatar(64, palette, ring), size=(22, 22)))
        self._brand_icon.grid(row=0, column=4, padx=(0, 8))


    PAGE_TITLES = {"power": "电源", "startup": "启动项", "settings": "设置"}

    def _build_shell(self):
        shell = self._root_frame
        shell.grid_columnconfigure(0, weight=1)
        shell.grid_rowconfigure(1, weight=1)
        tabs = self._reg(ctk.CTkFrame(shell, corner_radius=0), apply_surface)
        tabs.grid(row=0, column=0, sticky="ew")
        tabs.grid_columnconfigure(3, weight=1)
        self._nav_buttons = {}
        for column, (key, title) in enumerate(self.PAGE_TITLES.items()):
            button = self._button(tabs, title, lambda page=key: self._show_page(page),
                                  width=72, height=30, compound="left", border_spacing=5,
                                  image=icon_image(key, self._style.text_secondary, 13))
            button.grid(row=0, column=column, padx=(5, 0), pady=4)
            self._nav_buttons[key] = button
            TkFrame.bind(button, "<FocusOut>", lambda _: self._update_nav_style(), add="+")
        self._nav_indicator = self._reg(ctk.CTkFrame(tabs, width=48, height=2, corner_radius=1),
                                        lambda widget, style: widget.configure(fg_color=style.accent))
        self._nav_x = 17.0
        self._nav_indicator.place(x=self._nav_x, y=35)
        self._brand_icon = self._label(tabs, width=24, size=14, role="accent")

        host = ctk.CTkFrame(shell, fg_color="transparent", corner_radius=0)
        host.grid(row=1, column=0, padx=7, pady=6, sticky="nsew")
        host.grid_rowconfigure(0, weight=1)
        host.grid_columnconfigure(0, weight=1)
        self._page_host = host
        self._pages = {
            key: ctk.CTkFrame(host, fg_color="transparent", corner_radius=0)
            for key in self.PAGE_TITLES
        }

        feedback = ctk.CTkFrame(tabs, fg_color="transparent", height=24, corner_radius=0)
        feedback.grid(row=0, column=3, padx=(9, 7), sticky="ew")
        feedback.pack_propagate(False)
        self._status_details_btn = self._button(
            feedback, "详情", self._show_status_details, width=46, height=22)
        self._check_result_label = self._label(feedback, size=12, role="text_secondary", anchor="e")
        self._check_result_label.pack(side="left", fill="both", expand=True)
        feedback.bind("<Configure>", lambda _: self._fit_status_text())
        self.bind("<Control-f>", self._focus_startup_search, add="+")
        self.bind("<Escape>", self._escape_startup, add="+")

    def _show_page(self, key: str):
        if self._closing or key == self._page:
            return
        initial = self._page is None
        self._motion.cancel("page")
        if not initial:
            if self._page == "startup":
                self._motion.finish("form")
            self._pages[self._page].place_forget()
        self._page = key
        page = self._pages[key]
        page.place(x=0, y=0, relwidth=1, relheight=1)
        self._update_nav_style()
        if not initial:
            self._motion.animate("page", 200, lambda t: page.place(
                x=round(12 * (1 - t)), y=0, relwidth=1, relheight=1))
        target = 17 + list(self.PAGE_TITLES).index(key) * 77
        start = self._nav_x
        def move(t):
            self._nav_x = start + (target - start) * t
            self._nav_indicator.place(x=self._nav_x, y=35)
        self._motion.animate("navigation", 200, move)

    def _update_nav_style(self):
        s = self._style
        focused = self.focus_get()
        for key, button in self._nav_buttons.items():
            selected = key == self._page
            colors = dict(fg_color=s.card_elevated if selected else s.surface,
                          text_color=s.accent if selected else s.text_secondary,
                          border_color=s.accent if button is focused else (s.border_strong if selected else s.surface),
                          hover_color=s.card_elevated)
            changes = {name: color for name, color in colors.items() if button.cget(name) != color}
            icon_color = s.accent if selected else s.text_secondary
            token = (key, icon_color)
            if getattr(button, "_nav_icon_token", None) != token:
                changes.update(require_redraw=True, image=icon_image(key, icon_color, 13))
            if changes:
                button.configure(**changes)
                button._nav_icon_token = token

    def _sync_monitor_feedback(self):
        """Read actual monitor state, never infer it from the saved preference."""
        if hasattr(self, "_check_result_label"):
            self._fit_status_text()
        if hasattr(self, "_monitor_state_label"):
            self._monitor_state_label.configure(
                text="发现偏离时自动纠正" if self._monitor_running else "开启后自动检查并纠正",
                text_color=self._style.text_secondary)


    def _fit_status_text(self):
        label = self._check_result_label
        width = label.master.winfo_width()
        message = self._status_message or ("自动监控中" if self._monitor_running else "监控已暂停")
        text = _ellipsize(label, message, width)
        if self._status_message and text != message:
            self._status_details_btn.pack(side="right", padx=(5, 0))
            text = _ellipsize(label, message,
                              width - self._status_details_btn.winfo_reqwidth() - 10)
        else:
            self._status_details_btn.pack_forget()
        s = self._style
        color = ({"ok": s.success, "error": s.error, "warning": s.warning}.get(
            self._status_kind, s.text_secondary) if self._status_message else
            s.success if self._monitor_running else s.text_secondary)
        label.configure(text=text, text_color=color)
