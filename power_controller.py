"""Power policy controller; coordinates queries and user-approved operations."""
from __future__ import annotations

import logging
import threading
import time
from typing import List
import customtkinter as ctk
from tkinter import Menu

from power_manager import (create_missing_builtin_schemes, find_auto_target,
    find_plan_by_guid, get_power_snapshot, is_plan_matching_target)
from desktop_ui import AUTO_TARGET_LABEL, _ui_font_family, _compact_popup
from view_models import build_target_options, unique_plan_labels

log = logging.getLogger("pc_auto_scripts")


class PowerController:
    def _build_target_labels(self, plans) -> List[str]:
        """Labels that carry the GUID, with a short GUID suffix on name clashes.

        Plans Windows refuses to activate (built-in templates shadowed by a real
        duplicate) are not offered at all, so picking a target always works.
        """
        auto_target = find_auto_target(plans)
        target_guid = self.power_monitor.target_guid or ""
        reserved = [self._missing_target_label(target_guid)] if target_guid else []
        options = build_target_options(
            plans, auto_target.guid if auto_target is not None else None, AUTO_TARGET_LABEL,
            reserved=reserved)
        self._target_guid_map = options.guid_by_label
        self._label_by_guid = options.label_by_guid
        return options.values


    def _missing_target_label(self, target_guid: str) -> str:
        return self._i18n.t("power.target_missing_option", guid=target_guid[:8].upper())


    def _set_target_selection(self) -> None:
        """Reflect the monitor's target GUID in the dropdown, without callbacks."""
        target_guid = self.power_monitor.target_guid or ""
        if not target_guid:
            self._target_dropdown.set(AUTO_TARGET_LABEL)
            return
        label = self._label_by_guid.get(target_guid)
        if label is not None:
            self._target_dropdown.set(label)
            return
        # The configured target no longer exists: never silently fall back.
        placeholder = self._missing_target_label(target_guid)
        if placeholder in self._target_dropdown.cget("values"):
            self._target_dropdown.set(placeholder)
        else:
            self._target_dropdown.set(AUTO_TARGET_LABEL)


    def _on_target_changed(self, choice: str):
        if getattr(self, "_syncing_target_dropdown", False):
            return
        if choice == AUTO_TARGET_LABEL:
            guid = ""
        elif choice not in self._target_guid_map:
            self._show_check_result(self._i18n.t("power.target_missing_option",
                                                 guid=choice[:8].upper()), "error",
                                    persistent=True)
            self._set_target_selection()
            return
        else:
            guid = self._target_guid_map[choice] or ""
        self.power_monitor.target_guid = guid or None
        self.cfg["target_guid"] = guid
        if self._power_plans_cache:
            self._update_power_ui(
                next((plan for plan in self._power_plans_cache if plan.is_active), None),
                self._power_plans_cache)
        if self._persist_config():
            self._show_check_result("已保存监控目标", "ok")


    def _create_missing_schemes(self):
        if self._closing or self._creating_schemes or self._check_running or self._switch_running:
            return
        self._creating_schemes = True
        self._sync_power_actions()
        self._show_check_result(self._i18n.t("power.create_running"), "info", persistent=True)

        def _work():
            results = []
            error = ""
            try:
                results = create_missing_builtin_schemes(self._power_plans_cache or None)
            except Exception as exc:
                log.exception("power scheme creation failed")
                error = str(exc)
            if self._closing:
                return
            self._post_ui(lambda: self._finish_create_schemes(results, error))

        threading.Thread(target=_work, name="CreateSchemes", daemon=True).start()


    def _finish_create_schemes(self, results, error: str = ""):
        self._creating_schemes = False
        if not self._closing:
            self._sync_power_actions()
        if self._closing or not self.winfo_exists():
            return
        if error:
            self._show_check_result(self._i18n.t("power.create_failed", reason=error),
                                    "error", persistent=True)
            self._refresh_power_status()
            return

        created, failed, existing = [], [], []
        for result in results:
            if result.error == "already_present":
                existing.append(result.name)
            elif result.ok:
                created.append(result.name + (f" ({result.guid[:8].upper()})" if result.guid else ""))
            else:
                failed.append(f"{result.name}: {result.error or 'error'}")

        lines = []
        if created:
            lines.append(self._i18n.t("power.create_created", names=", ".join(created)))
        if existing:
            lines.append(self._i18n.t("power.create_existing", names=", ".join(existing)))
        if failed:
            lines.append(self._i18n.t("power.create_failed_items", names="; ".join(failed)))
        message = " | ".join(lines) if lines else self._i18n.t("power.create_nothing")
        self._show_check_result(message, "error" if failed else "ok", persistent=bool(failed))
        self._refresh_power_status()


    def _refresh_power_status(self):
        """Kick off one background power plan query. Never touches the system."""
        if self._closing:
            return
        if self._power_refresh_running:
            self._power_refresh_pending = True
            return
        self._power_refresh_running = True
        self._sync_power_actions()

        def _check():
            try:
                snapshot = get_power_snapshot()
            except Exception:
                log.exception("power plan query failed")
                snapshot = None
            try:
                self._post_ui(lambda: self._finish_power_refresh(snapshot))
            except Exception:
                # Window already torn down — drop the result silently.
                self._power_refresh_running = False
        threading.Thread(target=_check, name="PowerQuery", daemon=True).start()


    def _finish_power_refresh(self, snapshot):
        self._power_refresh_running = False
        if self._closing or not self.winfo_exists():
            return
        plans = list(snapshot.plans) if snapshot is not None else []
        active = snapshot.active if snapshot is not None else None
        self._power_plans_cache = plans
        self._sync_power_actions()
        self._update_power_ui(active, plans, snapshot)
        self._refresh_target_dropdown_items(plans)
        if self._power_refresh_pending:
            self._power_refresh_pending = False
            self._refresh_power_status()


    def _refresh_target_dropdown_items(self, plans=None):
        if plans is None:
            plans = self._power_plans_cache
        values = self._build_target_labels(plans)
        target_guid = self.power_monitor.target_guid or ""
        if target_guid and target_guid not in self._label_by_guid:
            # Keep the dead target visible so the user must re-choose.
            values.append(self._missing_target_label(target_guid))
        self._target_dropdown.configure(values=values)
        self._set_target_selection()


    def _update_power_ui(self, active, plans=None, snapshot=None):
        s = self._style
        if snapshot is None and active is None:
            self._report("读取电源方案失败，请重试。", "error", persistent=True)
        if snapshot is not None and snapshot.error:
            self._set_status_badge(
                self._i18n.t("power.read_failed", reason=self._power_error_text(snapshot)),
                s.error)
            self._set_active_plan_name(self._i18n.t("power.unable_detect"))
            self._report(self._i18n.t("power.read_failed",
                                      reason=self._power_error_text(snapshot)), "error",
                         persistent=True)
            self._rebuild_tray_menu(plans or [])
            return

        if active is None:
            self._set_active_plan_name(self._i18n.t("power.unable_detect"))
            self._set_status_badge(self._i18n.t("power.status_error"), s.error)
            return
        self._set_active_plan_name(active.name)

        target_guid = self.power_monitor.target_guid
        missing_target = bool(target_guid) and find_plan_by_guid(target_guid, plans or []) is None
        ok = is_plan_matching_target(active, target_guid, plans or [])

        if missing_target:
            self._set_status_badge(self._i18n.t("power.status_target_missing").format(
                guid=target_guid[:8].upper()), s.error)
            self._report(self._i18n.t("power.target_missing", guid=target_guid[:8].upper()),
                         "error", persistent=True)
        elif ok:
            self._set_status_badge("与监控目标一致", s.success)
        else:
            self._set_status_badge("与监控目标不同", s.warning)
        self._rebuild_tray_menu(plans)


    def _power_error_text(self, snapshot) -> str:
        key = f"power.error_{snapshot.error}"
        return self._i18n.t(key) if self._i18n.has(key) else self._i18n.t("power.error_other")


    def _sync_power_actions(self):
        modifying = self._switch_running or self._check_running or self._creating_schemes
        state = "disabled" if modifying else "normal"
        self._power_switch_btn.configure(state=state,
                                         text="切换中…" if self._switch_running else "切换方案")
        self._check_btn.configure(state=state, text="纠正中…" if self._check_running else "立即纠正")
        self._create_schemes_btn.configure(state=state)
        self._power_refresh_btn.configure(
            state="disabled" if self._power_refresh_running else "normal",
            text="读取中…" if self._power_refresh_running else "刷新状态")


    def _do_switch_plan(self, guid: str):
        if self._closing or self._switch_running or self._check_running or self._creating_schemes:
            return
        self._switch_running = True
        self._sync_power_actions()
        plan = find_plan_by_guid(guid, self._power_plans_cache)
        name = plan.name if plan else guid[:8].upper()
        self._show_check_result(f"正在切换至「{name}」…", "info", persistent=True)

        def work():
            try:
                result = self.power_monitor.switch_now(guid)
            except Exception:
                log.exception("power plan switch failed")
                result = None
            self._post_ui(lambda: done(result))

        def done(result):
            if self._closing:
                return
            self._switch_running = False
            self._sync_power_actions()
            if result and result.ok:
                self._show_check_result(f"已切换至「{name}」", "ok")
            elif result and result.error == "busy":
                self._show_check_result("电源方案正在处理中，请稍候重试。", "warning")
            else:
                self._show_check_result(self._i18n.t("power.switch_failed", name=name),
                                        "error", persistent=True)
            self._refresh_power_status()

        threading.Thread(target=work, name="PowerSwitch", daemon=True).start()


    def _check_now(self):
        if self._closing or self._check_running or self._switch_running or self._creating_schemes:
            return
        self._check_running = True
        self._sync_power_actions()
        self._show_check_result("正在检查并纠正电源方案…", "info", persistent=True)
        revision = self.power_monitor.revision

        def work():
            try:
                result = self.power_monitor.check_now()
            except Exception as exc:
                log.exception("manual power check failed")
                result = {"status": "error", "error_detail": str(exc)}
            self._post_ui(lambda: done(result))

        def done(result):
            if self._closing:
                return
            self._check_running = False
            self._sync_power_actions()
            if revision == self.power_monitor.revision:
                self._recover_unusable_target(result)
                self._show_result_persistent(result)
            else:
                self._show_check_result("监控设置已更改，已刷新当前方案。", "info")
            self._refresh_power_status()

        threading.Thread(target=work, name="PowerCheckNow", daemon=True).start()


    def _recover_unusable_target(self, result: dict) -> None:
        """Tell the user their saved target is dead and refresh the target list.

        The target itself is not changed silently: the dropdown drops the dead
        plan and the next selection works. The check itself now falls back to the
        best usable plan instead of failing.
        """
        if result.get("status") not in ("target_blocked", "fix_failed", "target_missing"):
            return
        self._persist_config()          # store the newly blocked guid
        plan = find_plan_by_guid(result.get("target_guid") or "", self._power_plans_cache)
        name = result.get("target_name") or (plan.name if plan else "")
        guid = (result.get("target_guid") or "")[:8].upper()
        if not name:
            return
        self._report(self._i18n.t("power.target_unusable", name=name, guid=guid),
                     "error", persistent=True)


    def _show_result_persistent(self, result: dict, notify: bool = True):
        status = result.get("status", "")
        ts = time.strftime("%H:%M:%S")
        title = self._i18n.t("power.title")
        if status == "ok":
            msg = f"[{ts}] {self._i18n.t('power.already_ok', name=result.get('plan_name', ''))}"
            self._show_check_result(msg, "ok", persistent=True)
            if notify:
                self._tray_notify(title, result.get('plan_name', '') + " — " + self._i18n.t("power.status_ok"))
        elif status == "fixed":
            msg = f"[{ts}] {self._i18n.t('power.switched', from_=result.get('plan_name', ''), to=result.get('target_name', ''))}"
            skipped = [entry for entry in (result.get("skipped") or [])]
            if skipped:
                # Explain why a higher-priority plan was not used.
                msg += " " + self._i18n.t("power.skipped_plans", names=", ".join(skipped))
            self._show_check_result(msg, "ok", persistent=True)
            if notify:
                self._tray_notify(title, result.get('plan_name', '') + " → " + result.get('target_name', ''))
        elif status == "busy":
            # A scheduled check was already running; the result will arrive.
            self._show_check_result(self._i18n.t("power.check_busy"), "info", persistent=True)
        elif status == "fix_failed":
            msg = f"[{ts}] {self._i18n.t('power.switch_failed', name=result.get('plan_name', ''))}"
            skipped = result.get("skipped") or []
            if skipped:
                msg += " " + self._i18n.t("power.skipped_plans",
                                          names=", ".join(str(entry) for entry in skipped))
            elif result.get("error") == "not_supported":
                msg += " " + self._i18n.t("power.error_not_supported")
            self._show_check_result(msg, "error", persistent=True)
            if notify:
                self._tray_notify(title, self._i18n.t('power.switch_failed', name=result.get('plan_name', '')))
        elif status == "no_target":
            msg = f"[{ts}] {self._i18n.t('power.no_target')}"
            self._show_check_result(msg, "error", persistent=True)
            if notify:
                self._tray_notify(title, self._i18n.t('power.no_target'))
        elif status == "target_missing":
            guid = (result.get("target_guid") or "")[:8].upper()
            msg = f"[{ts}] {self._i18n.t('power.target_missing', guid=guid)}"
            self._show_check_result(msg, "error", persistent=True)
            if notify:
                self._tray_notify(title, self._i18n.t('power.target_missing', guid=guid))
        elif status == "target_blocked":
            guid = (result.get("target_guid") or "")[:8].upper()
            name = result.get("target_name", "")
            msg = f"[{ts}] {self._i18n.t('power.target_unusable', name=name, guid=guid)}"
            self._show_check_result(msg, "error", persistent=True)
            if notify:
                self._tray_notify(title, self._i18n.t('power.target_unusable',
                                                      name=name, guid=guid))
        elif status == "cancelled":
            self._show_check_result("监控设置已更改，本次检查结束。", "info")
        elif status == "error":
            reason = result.get("error_detail") or result.get("message") or ""
            msg = f"[{ts}] {self._i18n.t('power.read_failed', reason=reason or 'error')}"
            self._show_check_result(msg, "error", persistent=True)
            if notify:
                self._tray_notify(title, msg)
        else:
            msg = f"[{ts}] {status}: {result.get('plan_name', '')}"
            self._show_check_result(msg, "error", persistent=True)
            if notify:
                self._tray_notify(title, msg)


    def _on_power_status_change(self, result: dict):
        """Called from the monitor worker thread — hands the result to the UI queue."""
        if self._closing:
            return
        revision = self.power_monitor.revision
        self._post_ui(lambda: self._handle_power_status(result)
                      if revision == self.power_monitor.revision else None)


    def _handle_power_status(self, result: dict):
        if self._closing or not self.winfo_exists():
            return
        if self._window_visible:
            self._refresh_power_status()
            self._show_result_persistent(result, notify=False)


    def _on_monitor_state_change(self, running: bool):
        """Called from the monitor worker thread — keeps the UI honest."""
        if self._closing:
            return
        self._post_ui(lambda: self._apply_monitor_state(running)
                      if running == self.power_monitor.running else None)


    def _apply_monitor_state(self, running: bool):
        if self._closing or not self.winfo_exists():
            return
        was_running = self._monitor_running
        self._monitor_running = bool(running)
        self._sync_monitor_switch()
        if was_running and not running and self.cfg.get("monitor_enabled"):
            # The worker died on its own while monitoring was still wanted.
            self._report(self._i18n.t("power.monitor_stopped_unexpectedly"), "warning")


    def _sync_monitor_switch(self):
        switch = getattr(self, "_monitor_switch", None)
        if switch is None or not switch.winfo_exists():
            return
        self._syncing_monitor_switch = True
        try:
            if self._monitor_running:
                switch.select()
            else:
                switch.deselect()
        finally:
            self._syncing_monitor_switch = False
        self._sync_monitor_feedback()


    def _apply_interval(self):
        entry = self._interval_entry
        try:
            secs = int(entry.get().strip())
            secs = max(10, min(3600, secs))
            entry.delete(0, "end")
            entry.insert(0, str(secs))
            self.power_monitor.interval = secs
            self.cfg["check_interval"] = secs
            self._persist_config()
            self._show_check_result(
                f"[{time.strftime('%H:%M:%S')}] {self._i18n.t('startup.interval_set', secs=secs)}", "ok")
        except ValueError:
            self._show_check_result(self._i18n.t("startup.interval_invalid"), "error")


    def _toggle_monitor(self):
        if getattr(self, '_syncing_monitor_switch', False):
            return
        if not self.cfg["setup_completed"]:
            self._sync_monitor_switch()
            self._show_check_result("请先完成首次设置。", "info")
            return
        if self._monitor_switch.get():
            self._start_monitor()
        else:
            self._stop_monitor()
        self._sync_monitor_switch()


    def _toggle_monitor_switch_for_test(self, enabled: bool):
        """Test seam: set the switch then run the real toggle handler."""
        if enabled:
            self._monitor_switch.select()
        else:
            self._monitor_switch.deselect()
        self._toggle_monitor()


    def _start_monitor(self, save: bool = True):
        """Start monitoring and record the user's preference."""
        if not self.cfg["setup_completed"]:
            return
        if not self.power_monitor.running:
            try:
                self.power_monitor.start()
            except Exception:
                log.exception("could not start power monitor")
                self._report(self._i18n.t("power.monitor_start_failed"), "error", persistent=True)
                return
            self._monitor_running = self.power_monitor.running
            if save and self._monitor_running:
                self._report(self._i18n.t("power.monitor_started"), "ok")
        if save:
            self.cfg["monitor_enabled"] = self._monitor_running
            self._persist_config()


    def _stop_monitor(self, save: bool = True):
        """Stop monitoring. ``save=False`` (app exit) keeps the user preference."""
        self.power_monitor.stop()
        self._monitor_running = False
        if save:
            self.cfg["monitor_enabled"] = False
            self._persist_config()
            self._report(self._i18n.t("power.monitor_stopped"), "ok")


    def _show_plan_menu(self, button):
        plans = self._power_plans_cache
        if self._switch_running or self._check_running:
            return
        if not plans:
            self._refresh_power_status()
            return
        labels = unique_plan_labels(plans, mark_active=True)
        old_menu = getattr(self, "_plan_menu", None)
        if old_menu is not None:
            old_menu.destroy()
        s = self._style
        scale = ctk.ScalingTracker.get_widget_scaling(button)
        menu = self._plan_menu = Menu(
            self, tearoff=False, relief="flat",
            font=(_ui_font_family(), -round(12 * scale)),
            background=s.card, foreground=s.text_primary,
            activebackground=s.card_elevated, activeforeground=s.text_primary)
        _compact_popup(menu)
        for plan in plans:
            menu.add_command(label=labels[plan.guid], command=lambda guid=plan.guid: self._do_switch_plan(guid))
        try:
            menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        finally:
            menu.grab_release()
