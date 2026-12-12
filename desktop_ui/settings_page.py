"""Appearance and Windows-launch preferences."""
import customtkinter as ctk

from .controls import STYLES, apply_switch, KeyboardSwitch


class SettingsView:
    def _build_settings_page(self, page):
        appearance = self._card(page)
        appearance.pack(fill="x")
        self._label(appearance, "外观与体验", size=11, bold=True, role="text_secondary", height=18).pack(
            anchor="w", padx=12, pady=(6, 2))
        row = ctk.CTkFrame(appearance, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 8))
        row.grid_columnconfigure(1, weight=1)
        row.grid_columnconfigure(3, weight=1)
        self._label(row, "主题", size=12, role="text_secondary").grid(row=0, column=0, padx=(0, 8))
        captions = {"System": "系统深色", "Rem": "雷姆蓝调"}
        choices = {captions.get(key, key): key for key in STYLES}
        self._style_dropdown = self._dropdown(
            row, list(choices), 138, lambda choice: self._switch_style(choices[choice]))
        self._style_dropdown.set(captions.get(self._style.name, self._style.name))
        self._style_dropdown.grid(row=0, column=1, sticky="ew")
        self._label(row, "动效", size=12, role="text_secondary").grid(row=0, column=2, padx=(16, 8))
        motion_choices = {"开启": "on", "关闭": "off", "跟随系统": "system"}
        self._motion_dropdown = self._dropdown(
            row, list(motion_choices), 114,
            lambda choice: self._set_setting("ui_motion", motion_choices[choice]))
        self._motion_dropdown.set({value: label for label, value in motion_choices.items()}[self.cfg["ui_motion"]])
        self._motion_dropdown.grid(row=0, column=3, sticky="ew")

        launch = self._card(page)
        launch.pack(fill="x", pady=(8, 0))
        launch.grid_columnconfigure(0, weight=1)
        self._label(launch, "启动与托盘", size=11, bold=True, role="text_secondary", height=18).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(6, 2))
        for index, (key, caption) in enumerate((
            ("minimize_to_tray", "关闭窗口时保留在托盘"),
            ("start_to_tray", "随 Windows 启动时进入托盘"),
        ), start=1):
            self._label(launch, caption, size=12).grid(
                row=index, column=0, sticky="w", padx=12, pady=2)
            switch = self._reg(KeyboardSwitch(launch, text="", width=40, height=24), apply_switch)
            switch.configure(command=lambda k=key, w=switch: self._set_setting(k, bool(w.get())))
            if self.cfg[key]:
                switch.select()
            switch.grid(row=index, column=1, sticky="e", padx=12, pady=2)
        self._label(launch, "程序随 Windows 启动", size=12).grid(
            row=3, column=0, sticky="w", padx=12, pady=(2, 8))
        self._startup_self_btn = self._button(launch, "启用自启", self._toggle_self_startup, width=82)
        self._startup_self_btn.grid(row=3, column=1, sticky="e", padx=12, pady=(2, 8))
