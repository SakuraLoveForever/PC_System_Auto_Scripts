"""Power-plan presentation; no powercfg or monitor operations."""
from __future__ import annotations

import customtkinter as ctk

from .controls import AUTO_TARGET_LABEL, _ui_font_family, _ellipsize, apply_switch, KeyboardSwitch
from .icons import icon_image
from ui_motion import mix_color


class PowerView:
    def _build_power_page(self, page):
        card = self._power_card = self._card(page)
        card.pack(fill="both", expand=True)
        summary = ctk.CTkFrame(card, fg_color="transparent")
        summary.pack(fill="both", expand=True, padx=12, pady=(10, 5))
        summary.grid_columnconfigure(1, weight=1)
        summary.grid_rowconfigure(0, weight=1)
        summary.grid_rowconfigure(1, weight=1)
        emblem = self._label(summary, width=32, height=40)
        emblem.grid(row=0, column=0, rowspan=2, padx=(0, 10))
        self._reg(emblem, lambda widget, style: widget.configure(
            image=icon_image("power", style.accent, 28)))
        self._active_plan_caption = self._label(
            summary, "当前电源方案", size=11, role="text_secondary", height=15)
        self._active_plan_caption.grid(row=0, column=1, sticky="sw")
        self._power_active_value = self._label(
            summary, self._active_plan_name, size=22, bold=True, height=29)
        self._power_active_value.grid(row=1, column=1, sticky="new")
        self._power_status_badge = self._label(
            summary, "正在读取系统状态", size=11, role="text_secondary",
            height=24, corner_radius=6, fg_color=self._style.surface, padx=8)
        self._power_status_badge.grid(row=0, column=2, rowspan=2, sticky="e", padx=(8, 0))
        summary.bind("<Configure>", lambda _: self._fit_active_plan_name())

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=12, pady=(0, 10))
        self._check_btn = self._button(actions, "立即纠正", self._check_now,
                                       width=82, primary=True)
        self._check_btn.pack(side="left", padx=(0, 6))
        self._power_switch_btn = self._button(
            actions, "切换方案", lambda: self._show_plan_menu(self._power_switch_btn), width=76)
        self._power_switch_btn.pack(side="left", padx=(0, 6))
        self._power_refresh_btn = self._button(actions, "刷新状态", self._refresh_power_status, width=70)
        self._power_refresh_btn.configure(command=lambda: self._refresh_power_status()
                                          if not self._power_refresh_running else None)
        self._power_refresh_btn.pack(side="left")
        self._create_schemes_btn = self._button(
            actions, "创建性能方案", self._create_missing_schemes, width=98)
        self._create_schemes_btn.pack(side="right")

        policy = self._card(page)
        policy.pack(fill="x", pady=(8, 0))
        row = ctk.CTkFrame(policy, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(8, 6))
        self._monitor_switch = self._reg(KeyboardSwitch(
            row, text=self._i18n.t("power.auto_monitor"), command=self._toggle_monitor,
            font=ctk.CTkFont(family=_ui_font_family(), size=12)), apply_switch)
        self._monitor_switch.pack(side="left")
        self._monitor_state_label = self._label(row, "开启后自动检查并纠正", size=11, role="text_secondary")
        self._monitor_state_label.pack(side="right")

        options = ctk.CTkFrame(policy, fg_color="transparent")
        options.pack(fill="x", padx=12, pady=(0, 10))
        options.grid_columnconfigure(1, weight=1)
        self._label(options, "目标", size=12, role="text_secondary").grid(row=0, column=0, padx=(0, 6))
        self._target_dropdown = self._dropdown(options, [AUTO_TARGET_LABEL], 170, self._on_target_changed)
        self._target_dropdown.grid(row=0, column=1, sticky="ew")
        self._set_target_selection()
        self._label(options, "间隔 / 秒", size=12, role="text_secondary").grid(row=0, column=2, padx=(9, 5))
        self._interval_entry = self._entry(options, width=52)
        self._interval_entry.grid(row=0, column=3)
        self._interval_entry.insert(0, str(self.cfg["check_interval"]))
        self._interval_entry.bind("<Return>", lambda _: self._apply_interval())
        self._apply_interval_btn = self._button(options, "应用", self._apply_interval, width=50)
        self._apply_interval_btn.grid(row=0, column=4, padx=(5, 0))

    def _set_status_badge(self, text: str, color: str):
        self._power_status_text = text
        self._power_status_role = next(
            (role for role in ("error", "success", "warning", "text_secondary")
             if getattr(self._style, role) == color), "text_secondary")
        self._fit_active_plan_name()

    def _set_active_plan_name(self, text):
        self._active_plan_name = text
        self._fit_active_plan_name()

    def _fit_active_plan_name(self):
        label = self._power_active_value
        scale = ctk.ScalingTracker.get_widget_scaling(label)
        parent_width = label.master.winfo_width()
        badge = self._power_status_badge
        badge_limit = min(round(176 * scale), max(round(100 * scale), parent_width // 2 - round(30 * scale)))
        text = getattr(self, "_power_status_text", "正在读取系统状态")
        color = getattr(self._style, getattr(self, "_power_status_role", "text_secondary"))
        badge.configure(text=_ellipsize(badge, text, badge_limit),
                        text_color=color, fg_color=mix_color(self._style.card, color, .12))
        width = parent_width - round(54 * scale) - badge.winfo_reqwidth()
        label.configure(text=_ellipsize(label, self._active_plan_name, max(24, width)))
