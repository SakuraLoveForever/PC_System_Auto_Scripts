"""Focused modal workflows; all widgets are created on the Tk thread."""
from __future__ import annotations

import logging
import threading
import customtkinter as ctk
from tkinter import Frame as TkFrame

from power_manager import get_power_snapshot
from desktop_ui import _ui_font_family, apply_dropdown, apply_switch
from desktop_ui.controls import KeyboardOptionMenu, KeyboardSwitch

log = logging.getLogger("pc_auto_scripts")


class AppDialogs:
    def _dialog_button(self, parent, text, command, *, primary=False, width=90, height=28):
        """A focusable button whose theme lifetime ends with its modal window."""
        return self._button(parent, text, command, primary=primary, width=width, height=height,
                            transient=True)

    def _focus_modal_control(self, window, control):
        """Assign initial focus after mapping, without reentering construction."""
        pending = True

        def focus():
            nonlocal pending
            if not pending or not window.winfo_exists() or not control.winfo_ismapped():
                return
            pending = False
            current = self.focus_get()
            if current is None or current is window or current.winfo_toplevel() is not window:
                control.focus_set()

        def mapped(event):
            if event.widget is control:
                self.after_idle(focus)

        # Nested-frame children can map after the Toplevel's Map notification.
        TkFrame.bind(control, "<Map>", mapped, add="+")
        self.after_idle(focus)

    def _modal(self, title: str, width: int = 460, height: int = 250):
        """Create a themed modal Toplevel centred on the main window."""
        s = self._style
        window = ctk.CTkToplevel(self)
        window.title(title)
        window.configure(fg_color=s.canvas)
        window.resizable(False, False)
        window.transient(self)
        window.protocol("WM_DELETE_WINDOW", lambda: self._close_modal(window, False))
        self.update_idletasks()
        scale = window._get_window_scaling()
        physical_width, physical_height = round(width * scale), round(height * scale)
        # CTk scales geometry width/height, but leaves its screen offsets raw.
        x = self.winfo_rootx() + (self.winfo_width() - physical_width) // 2
        y = self.winfo_rooty() + (self.winfo_height() - physical_height) // 2
        window.geometry(f"{width}x{height}{x:+d}{y:+d}")
        return window


    def _close_modal(self, window, result):
        window._result = result
        try:
            window.grab_release()
        except Exception:
            pass
        try:
            window.destroy()
        except Exception:
            pass


    def _ask_confirm(self, title: str, body: str, danger: bool = False) -> bool:
        """Modal confirmation. Returns True only on explicit confirmation."""
        s = self._style
        window = self._modal(title, width=470, height=260)
        window._result = False

        text = ctk.CTkTextbox(window, wrap="word", font=ctk.CTkFont(size=12),
                              fg_color=s.surface, text_color=s.text_primary,
                              border_width=0)
        text.insert("1.0", body)
        text.configure(state="disabled")

        buttons = ctk.CTkFrame(window, fg_color="transparent", corner_radius=0)
        buttons.pack(side="bottom", fill="x", padx=14, pady=(0, 12))

        confirm_btn = self._dialog_button(
            buttons, text=self._i18n.t("general.ok"), primary=danger,
            command=lambda: self._close_modal(window, True))
        confirm_btn.pack(side="right", padx=(6, 0))

        cancel_btn = self._dialog_button(
            buttons, text=self._i18n.t("general.cancel"),
            command=lambda: self._close_modal(window, False))
        cancel_btn.pack(side="right")
        text.pack(fill="both", expand=True, padx=14, pady=(14, 8))

        window.bind("<Escape>", lambda e: self._close_modal(window, False))
        # Return/Space belong only to the focused button. A Toplevel Return
        # binding also sees events from Cancel's internal CTk label and would
        # turn an attempted cancellation into a destructive confirmation.
        window.grab_set()
        self._focus_modal_control(window, cancel_btn)
        self.wait_window(window)
        self._flush_pending_wake()
        return bool(getattr(window, "_result", False))


    def _show_first_run_setup(self):
        """First run: show the current plan, the target policy and let the user choose.

        Uses the snapshot the UI already has; if there is none yet, the dialog is
        filled in asynchronously so a slow ``powercfg`` never freezes the window.
        """
        if self._closing or self.cfg["setup_completed"] or not self.winfo_exists():
            return
        s = self._style
        window = self._modal(self._i18n.t("setup.title"), width=520, height=265)
        window._result = None

        header = ctk.CTkLabel(window, text=self._i18n.t("setup.title"),
                              font=ctk.CTkFont(size=15, weight="bold"),
                              text_color=s.text_primary, anchor="w")
        header.pack(fill="x", padx=16, pady=(14, 2))

        body = ctk.CTkTextbox(window, wrap="word", font=ctk.CTkFont(size=12), height=120,
                              fg_color=s.surface, text_color=s.text_primary, border_width=0)
        body.pack(fill="x", padx=16, pady=(4, 8))

        state = {"plans": list(self._power_plans_cache), "error": ""}

        def _fill_body():
            active_name = self._i18n.t("power.unable_detect")
            for plan in state["plans"]:
                if plan.is_active:
                    active_name = plan.name
                    break
            lines = [self._i18n.t("setup.current", name=active_name),
                     self._i18n.t("setup.explain")]
            if state["error"]:
                lines.append(self._i18n.t("setup.read_error", reason=state["error"]))
            body.configure(state="normal")
            body.delete("1.0", "end")
            body.insert("1.0", "\n\n".join(lines))
            body.configure(state="disabled")

        def _apply_snapshot(snapshot):
            state["plans"] = list(snapshot.plans)
            state["error"] = self._power_error_text(snapshot) if snapshot.error else ""
            try:
                _fill_body()
            except Exception:
                log.debug("setup dialog closed before its plan read finished")

        if state["plans"]:
            _fill_body()
        else:
            body.insert("1.0", self._i18n.t("power.status_checking"))
            body.configure(state="disabled")

            def _query():
                try:
                    snapshot = get_power_snapshot()
                except Exception:
                    log.exception("first-run plan query failed")
                    return
                self._post_ui(lambda: _apply_snapshot(snapshot))

            threading.Thread(target=_query, name="SetupPlanQuery", daemon=True).start()

        enable_var = ctk.BooleanVar(value=False)

        def _finish(enable: bool, guid: str):
            self.cfg["monitor_enabled"] = enable
            self.cfg["target_guid"] = guid
            self.power_monitor.target_guid = guid or None
            self.cfg["setup_completed"] = True
            if enable:
                self._start_monitor(save=False)
            else:
                self.power_monitor.stop()
                self._monitor_running = False
            self._sync_monitor_switch()
            self._persist_config()
            self._refresh_power_status()

        choices = ctk.CTkFrame(window, fg_color="transparent", corner_radius=0)
        choices.pack(fill="x", padx=16, pady=(0, 4))

        enable_switch = KeyboardSwitch(
            choices, text=self._i18n.t("setup.enable_monitor"),
            variable=enable_var, font=ctk.CTkFont(size=12))
        apply_switch(enable_switch, s)
        enable_switch.pack(side="left")

        def _choose_auto():
            self._close_modal(window, "auto")

        def _choose_plan():
            if not state["plans"]:
                self._report(self._i18n.t("setup.no_performance_plan"), "warning")
                return
            self._close_modal(window, "pick")

        buttons = ctk.CTkFrame(window, fg_color="transparent", corner_radius=0)
        buttons.pack(fill="x", padx=16, pady=(4, 14))

        auto_btn = self._dialog_button(buttons, text=self._i18n.t("setup.use_auto"), width=110,
                                       command=_choose_auto)
        auto_btn.pack(side="left")

        pick_btn = self._dialog_button(buttons, text=self._i18n.t("setup.pick_plan"), width=110,
                                       command=_choose_plan)
        pick_btn.pack(side="left", padx=6)

        skip_btn = self._dialog_button(buttons, text=self._i18n.t("setup.skip"), width=110,
                                 command=lambda: self._close_modal(window, "skip"))
        skip_btn.pack(side="right")

        window.bind("<Escape>", lambda e: self._close_modal(window, "skip"))
        window.grab_set()
        self._focus_modal_control(window, skip_btn)
        self.wait_window(window)
        self._flush_pending_wake()

        result = getattr(window, "_result", None)
        if result == "auto":
            _finish(bool(enable_var.get()), "")
            self._show_check_result(self._i18n.t("setup.done"), "ok")
        elif result == "pick":
            self._pick_target_from_setup(enable_var.get())
        else:
            self.cfg["monitor_enabled"] = False
            self.cfg["setup_completed"] = True
            self._persist_config()


    def _pick_target_from_setup(self, enable: bool):
        """Second step of first-run setup: choose one explicit plan by GUID."""
        plans = list(self._power_plans_cache)
        if not plans:
            self._show_check_result(self._i18n.t("power.status_checking"), "info", persistent=True)
            return
        labels = self._build_target_labels(plans)
        window = self._modal(self._i18n.t("setup.pick_title"), width=420, height=150)
        window._result = None

        label = ctk.CTkLabel(window, text=self._i18n.t("setup.pick_title"),
                             font=ctk.CTkFont(size=14, weight="bold"),
                             text_color=self._style.text_primary)
        label.pack(padx=16, pady=(16, 6))

        dropdown = KeyboardOptionMenu(window, values=labels, font=ctk.CTkFont(size=12))
        apply_dropdown(dropdown, self._style)
        dropdown.set(labels[0])
        dropdown.pack(padx=16, pady=(0, 10))

        def _confirm():
            self._close_modal(window, dropdown.get())

        buttons = ctk.CTkFrame(window, fg_color="transparent", corner_radius=0)
        buttons.pack(pady=(0, 12))
        ok_btn = self._dialog_button(buttons, text=self._i18n.t("general.ok"),
                                     primary=True, command=_confirm)
        ok_btn.pack(side="right", padx=(6, 0))
        cancel_btn = self._dialog_button(buttons, text=self._i18n.t("general.cancel"),
                                   command=lambda: self._close_modal(window, None))
        cancel_btn.pack(side="right")

        window.bind("<Escape>", lambda _: self._close_modal(window, None))
        window.grab_set()
        self._focus_modal_control(window, cancel_btn)
        self.wait_window(window)
        self._flush_pending_wake()

        choice = getattr(window, "_result", None)
        if not choice:
            self.cfg["monitor_enabled"] = False
            self.cfg["setup_completed"] = True
            self._persist_config()
            return
        guid = self._target_guid_map.get(choice) or ""
        self.cfg["monitor_enabled"] = bool(enable)
        self.cfg["target_guid"] = guid
        self.cfg["setup_completed"] = True
        self.power_monitor.target_guid = guid or None
        if enable:
            self._start_monitor(save=False)
        self._sync_monitor_switch()
        self._persist_config()
        self._refresh_power_status()
        if guid:
            self._show_check_result(self._i18n.t("setup.done"), "ok")


    def _show_status_details(self):
        window = self._modal("操作详情", width=430, height=180)
        body = ctk.CTkTextbox(window, wrap="word", font=ctk.CTkFont(
            family=_ui_font_family(), size=13))
        body.insert("1.0", self._status_message)
        body.configure(state="disabled")

        def close():
            self._close_modal(window, None)

        close_btn = self._dialog_button(window, text="关闭", command=close, width=66)
        close_btn.pack(side="bottom", anchor="e", padx=9, pady=(0, 9))
        body.pack(fill="both", expand=True, padx=9, pady=(9, 5))
        window.bind("<Escape>", lambda _: close())
        window.grab_set()
        self._focus_modal_control(window, close_btn)
        self.wait_window(window)
        self._flush_pending_wake()
