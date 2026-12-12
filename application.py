"""Application assembly, UI-thread dispatch and window lifetime."""
from __future__ import annotations

import logging
import queue
import sys
from typing import Dict, List, Optional
import customtkinter as ctk
from tkinter import StringVar

import config_store
import rem_theme
from config_store import CONFIG_DEFAULTS as CONFIG_DEFAULTS
from config_store import load_config, save_config, _should_start_to_tray
from power_manager import PowerMonitor, unsupported_targets
from startup_manager import StartupItem
from styles import STYLES, DesignStyle
from i18n import I18n
from desktop_ui import COL_KEYS as COL_KEYS
from desktop_ui import DesktopView, FULL_SIZE, FULL_MIN_SIZE, AUTO_TARGET_LABEL
from ui_motion import MotionScheduler, mix_color, system_animations_enabled
from windows_runtime import _stop_ipc_server, _release_instance_mutex
from power_controller import PowerController
from startup_controller import StartupController
from app_dialogs import AppDialogs
from tray_controller import TrayController

log = logging.getLogger("pc_auto_scripts")


class App(PowerController, StartupController, AppDialogs, TrayController, DesktopView):
    def __init__(self):
        super().__init__()

        self.cfg = load_config()
        self._style: DesignStyle = STYLES[self.cfg["style"]]
        self._i18n = I18n()
        self._monitor_running = False
        self._window_visible = True
        self._ipc_restore_pending = False
        self._tray_icon = None
        self._tray_thread = None
        self._closing = False
        self._running = True  # for IPC server loop
        self._system_animations = (system_animations_enabled()
                                   if self.cfg["ui_motion"] == "system" else False)
        self._motion = MotionScheduler(self, self._animations_enabled)
        self.bind("<Unmap>", self._on_motion_unmap, add="+")
        self.bind("<Map>", self._on_motion_map, add="+")
        self.bind("<Destroy>", self._on_motion_destroy, add="+")

        # Worker threads never touch Tk directly: they post closures here and the
        # main thread drains the queue. Calling Tk from another thread raises
        # "main thread is not in main loop" and silently loses results.
        self._ui_queue: "queue.Queue" = queue.Queue()
        self._ui_drain_id = None

        # Sort state for startup list
        self._sort_key: str = "name"
        self._sort_ascending: bool = True
        self._startup_source_filter = "all"
        self._source_filter_label_to_key: Dict[str, str] = {}

        self._col_widths = list(self.cfg["col_widths"])
        self._stylables: List[tuple] = []
        self._page = None
        self._startup_ready = False
        self._startup_read_error = False
        self._startup_rows: Dict[str, StartupItem] = {}
        self._startup_query = StringVar(master=self, value="")
        self._startup_search_job = None
        self._check_running = False
        self._switch_running = False
        self._status_clear_job = None
        self._active_plan_name = "读取中…"
        self._status_message = ""
        self._status_kind = "info"
        self._startup_busy = False
        self._startup_backups: list[dict] = []
        self._startup_items_cache: List[StartupItem] = []
        self._startup_refresh_running = False
        self._startup_refresh_pending = False
        self._power_refresh_running = False
        self._power_refresh_pending = False
        self._power_plans_cache: List = []
        # GUID ↔ dropdown/channel labels
        self._target_guid_map: Dict[str, Optional[str]] = {AUTO_TARGET_LABEL: None}
        self._label_by_guid: Dict[str, str] = {}
        self._creating_schemes = False

        self.power_monitor = PowerMonitor(
            on_status_change=self._on_power_status_change,
            interval_seconds=self.cfg["check_interval"],
            on_monitor_state_change=self._on_monitor_state_change,
        )
        if self.cfg.get("target_guid"):
            self.power_monitor.target_guid = self.cfg["target_guid"]

        self.title(self._i18n.t("app.title"))
        self.geometry(FULL_SIZE)
        self.minsize(*FULL_MIN_SIZE)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Do NOT call set_default_color_theme — we manage colors manually
        ctk.set_appearance_mode("dark")
        self.configure(fg_color=self._style.canvas)

        self._root_frame = ctk.CTkFrame(self, fg_color=self._style.canvas, corner_radius=0)
        self._root_frame.pack(fill="both", expand=True)
        self._build_shell()
        self._build_power_page(self._pages["power"])
        self._build_startup_page(self._pages["startup"])
        self._build_settings_page(self._pages["settings"])
        self._sync_startup_controls()
        self._paint_page_art()
        self._show_page("power")
        self.after_idle(self._finish_startup)


    def _finish_startup(self) -> None:
        if self._closing:
            return
        self._refresh_ui_queue()
        first_run = not self.cfg["setup_completed"]
        if not first_run and self.cfg["monitor_enabled"]:
            self._start_monitor(save=False)
        self._sync_monitor_switch()
        self._refresh_power_status()
        self._refresh_startup_list()
        if first_run:
            self.after(400, self._show_first_run_setup)
        elif _should_start_to_tray(self.cfg, sys.argv[1:]) and self._setup_tray():
            self._window_visible = False
            self.withdraw()
        if not first_run and config_store.CONFIG_FILE_ERROR:
            self._show_check_result(config_store.CONFIG_FILE_ERROR, "warning")


    def _post_ui(self, func) -> None:
        """Queue ``func`` for the Tk main thread. Safe from any thread."""
        try:
            self._ui_queue.put(func)
        except Exception:
            log.debug("UI queue unavailable; dropping callback")


    def _refresh_ui_queue(self) -> None:
        """Main-thread drain loop for background results."""
        self._ui_drain_id = None
        while True:
            try:
                func = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                func()
            except Exception:
                log.exception("UI callback failed")
        if self._closing:
            return
        try:
            self._ui_drain_id = self.after(40, self._refresh_ui_queue)
        except Exception:
            self._ui_drain_id = None


    def _report(self, msg: str, kind: str = "info", persistent: bool = False):
        """Show a message without ever raising from a background callback."""
        try:
            self._show_check_result(msg, kind, persistent=persistent)
        except Exception:
            log.exception("could not show message: %s", msg)


    def _persist_config(self) -> bool:
        # Remember which targets Windows refuses, so a dead target is never
        # retried on every check.
        self.cfg["unsupported_targets"] = unsupported_targets()
        ok, error = save_config(self.cfg)
        if not ok:
            log.warning("config not saved: %s", error)
            self._report(error, "error", persistent=True)
        return ok


    def _art_active(self) -> bool:
        return bool(self._style.char_palette)


    def _theme_palette(self) -> Dict[str, str]:
        return rem_theme.palette_from_theme(self._style)


    def _set_setting(self, key, value):
        self.cfg[key] = value
        if key == "ui_motion":
            self._system_animations = system_animations_enabled() if value == "system" else False
            self._motion.finish_all()
        self._persist_config()


    def _show_check_result(self, msg: str, kind: str = "info", persistent: bool = False):
        self._status_message = msg
        self._status_kind = kind
        self._motion.cancel("status")
        self._fit_status_text()
        if msg and kind != "error":
            end = self._check_result_label.cget("text_color")
            start = mix_color(end, self._style.text_primary, .28)
            self._motion.animate("status", 220, lambda t: self._check_result_label.configure(
                text_color=mix_color(start, end, t)))
        if self._status_clear_job is not None:
            self.after_cancel(self._status_clear_job)
            self._status_clear_job = None
        if not persistent:
            self._status_clear_job = self.after(8000, self._clear_status_bar)


    def _clear_status_bar(self):
        self._status_clear_job = None
        if not self._closing:
            self._show_check_result("", "info", persistent=True)


    def _animations_enabled(self):
        mode = self.cfg["ui_motion"]
        return (mode == "on" or (mode == "system" and self._system_animations)) and self._window_visible and not self._closing


    def _on_motion_unmap(self, event):
        if event.widget is self:
            self._window_visible = False
            self._motion.finish_all()


    def _on_motion_map(self, event):
        if event.widget is self:
            self._window_visible = True
            if self.cfg["ui_motion"] == "system":
                self._system_animations = system_animations_enabled()
                if not self._system_animations:
                    self._motion.finish_all()


    def _on_motion_destroy(self, event):
        if event.widget is self:
            self._motion.finish_all()


    def destroy(self):
        self._motion.finish_all()
        super().destroy()


    def _on_close(self):
        if not self.cfg.get("minimize_to_tray", True):
            self._force_quit()
        elif self._setup_tray():
            self._window_visible = False
            self.withdraw()
        else:
            self.iconify()


    def _force_quit(self):
        self._running = False
        self._closing = True
        _stop_ipc_server()
        # Stop the worker for this run only — never rewrite the user preference.
        self._stop_monitor(save=False)
        if self._tray_icon is not None:
            try:
                self._tray_icon.stop()
            except Exception:
                pass
        try:
            self.destroy()
        except Exception:
            pass
        _release_instance_mutex()
        # Belt-and-suspenders: ensure the process actually exits
        sys.exit(0)


    def _restore_from_ipc(self):
        """Called when another instance tries to launch — restore the window.

        Runs on the Tk main thread. While a modal dialog is open this is queued
        by Tk, so the request is also recorded and replayed once the modal closes.
        """
        self._ipc_restore_pending = True
        self._window_visible = True
        self._show_window()


    def _flush_pending_wake(self) -> None:
        """Replay a wake-up that arrived while a modal dialog held the event queue."""
        if not self._ipc_restore_pending:
            return
        self._ipc_restore_pending = False
        self._window_visible = True
        self._show_window()


    def _show_window(self) -> None:
        if self._closing or not self.winfo_exists():
            return
        try:
            self.deiconify()
        except Exception:
            log.debug("could not raise the window")


    def deiconify(self):
        self._window_visible = True
        try:
            super().deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            log.debug("deiconify failed")
        if self._ui_drain_id is not None and not self._power_refresh_running:
            self._refresh_power_status()
