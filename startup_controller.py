"""Startup list controller; filtering, selection and backup-aware operations."""
from __future__ import annotations

import logging
import threading
from typing import Dict, List, Optional
import customtkinter as ctk
from tkinter import filedialog

from config_store import DATA_DIR, COL_MIN_VALUE
from desktop_ui import COL_KEYS, COL_MIN_WIDTHS
from startup_manager import (StartupItem, StartupReadError, add_registry_startup,
    build_self_startup_parts, get_all_items, get_registry_startup_command,
    is_known_source, list_backups, open_startup_location, normalize_key,
    remove_with_backup, restore_backup)
from view_models import filter_startup_items

SELF_STARTUP_NAME = "PC_System_Auto_Scripts"
log = logging.getLogger("pc_auto_scripts")


class StartupController:
    def _size_startup_columns(self, event):
        if ctk.ScalingTracker.get_widget_scaling(self._startup_card) != self._tree_scale:
            self._style_startup_table()
        self._layout_startup_columns(event.width)


    def _layout_startup_columns(self, viewport):
        width = viewport - 2
        min_name, min_path, min_source = (round(n * self._tree_scale) for n in COL_MIN_WIDTHS)
        if width < min_name + min_path + min_source:
            return
        weights = self._col_widths[:3]
        total = sum(weights)
        name = min(width - min_path - min_source, max(min_name, round(width * weights[0] / total)))
        source = min(width - name - min_path, max(min_source, round(width * weights[2] / total)))
        for column, size in zip(COL_KEYS, (name, width - name - source, source)):
            self._startup_table.column(column, width=size)


    def _start_startup_column_drag(self, event):
        table = self._startup_table
        self._dragged_startup_column = table.identify_region(event.x, event.y) == "separator"


    def _save_startup_columns(self, _event):
        if not getattr(self, "_dragged_startup_column", False):
            return
        self._dragged_startup_column = False
        table = self._startup_table
        widths = [table.column(key, "width") for key in COL_KEYS]
        total = sum(widths)
        if total:
            # Preserve the retired fourth (action) slot for older configs.
            retained = self._col_widths[3]
            self._col_widths = [max(COL_MIN_VALUE, (1 - retained) * w / total)
                                for w in widths] + [retained]
            self.cfg["col_widths"] = self._col_widths
            self._layout_startup_columns(table.winfo_width())
            self._persist_config()


    def _update_selected_startup(self, _event=None):
        selected = bool(self._startup_table.selection())
        state = "normal" if selected and not self._startup_busy and not self._startup_refresh_running else "disabled"
        self._startup_open_btn.configure(state=state)
        self._startup_delete_btn.configure(state=state)


    def _on_selected_startup(self, action):
        selected = self._startup_table.selection()
        if selected and selected[0] in self._startup_rows:
            action(self._startup_rows[selected[0]])


    def _schedule_startup_search(self, *_):
        if self._startup_search_job is not None:
            self.after_cancel(self._startup_search_job)
        self._startup_search_job = self.after(45, self._filter_startup_items)


    def _filter_startup_items(self):
        self._startup_search_job = None
        self._render_startup_items(self._sorted_startup_items())


    def _startup_source_labels(self) -> Dict[str, str]:
        return {
            "registry": self._i18n.t("startup.source_registry"),
            "registry_hklm": self._i18n.t("startup.source_registry_hklm"),
            "registry_hklm_wow6432": self._i18n.t("startup.source_registry_hklm_wow6432"),
            "startup_folder": self._i18n.t("startup.source_startup_folder"),
            "startup_folder_common": self._i18n.t("startup.source_startup_folder_common"),
        }


    def _format_startup_source(self, source: str) -> str:
        return self._startup_source_labels().get(source, source)


    def _update_source_filter_dropdown(self, sources=None):
        if not hasattr(self, "_source_filter_dropdown") or not self._source_filter_dropdown.winfo_exists():
            return
        source_labels = self._startup_source_labels()
        source_keys = list(sources or source_labels.keys())
        if self._startup_source_filter not in source_keys and self._startup_source_filter != "all":
            source_keys.append(self._startup_source_filter)
        source_keys = sorted(set(source_keys), key=lambda key: source_labels.get(key, key))
        labels = [self._i18n.t("startup.source_all")] + [source_labels.get(key, key) for key in source_keys]
        self._source_filter_label_to_key = {labels[0]: "all"}
        self._source_filter_label_to_key.update({
            source_labels.get(key, key): key for key in source_keys
        })
        self._source_filter_dropdown.configure(values=labels)
        selected = labels[0] if self._startup_source_filter == "all" else source_labels.get(
            self._startup_source_filter, self._startup_source_filter)
        self._source_filter_dropdown.set(selected if selected in labels else labels[0])


    def _on_source_filter_changed(self, label: str):
        self._startup_source_filter = self._source_filter_label_to_key.get(label, "all")
        self._filter_startup_items()


    def _source_tag(self, source: str) -> str:
        """Short source label for the narrow table column."""
        tag = f"startup.tag_{source}"
        if self._i18n.has(tag):
            return self._i18n.t(tag)
        return self._format_startup_source(source)


    def _sorted_startup_items(self, items: Optional[List[StartupItem]] = None) -> List[StartupItem]:
        base_items = self._startup_items_cache if items is None else items
        return filter_startup_items(
            base_items, query=self._startup_query.get(), source=self._startup_source_filter,
            sort_key=self._sort_key, ascending=self._sort_ascending,
            source_labels=self._startup_source_labels())


    def _toggle_sort(self, key: str):
        if self._sort_key == key:
            self._sort_ascending = not self._sort_ascending
        else:
            self._sort_key = key
            self._sort_ascending = True
        self._update_sort_indicator()
        self._filter_startup_items()


    def _update_sort_indicator(self):
        for key in COL_KEYS:
            title = self._i18n.t(f"startup.col_{key}")
            if key == self._sort_key:
                title += "  ↑" if self._sort_ascending else "  ↓"
            self._startup_table.heading(key, text=title)


    def _request_startup_refresh(self):
        if not self._startup_refresh_running and not self._startup_busy:
            self._refresh_startup_list(force=True)


    def _refresh_startup_list(self, force=False):
        if self._closing:
            return
        if self._startup_refresh_running or self._startup_busy:
            self._startup_refresh_pending |= force
            return
        if not force and self._startup_ready:
            self._filter_startup_items()
            return
        self._startup_refresh_running = True
        self._startup_count_label.configure(text="读取启动项…")
        self._sync_startup_controls()

        def read():
            error = ""
            read_failed = False
            backups = []
            try:
                backups = list_backups(DATA_DIR)
            except (ValueError, OSError) as exc:
                log.warning("startup backup ledger unavailable: %s", exc)
                error = f"备份台账无法读取：{exc}"
            try:
                items = get_all_items()
            except StartupReadError as exc:
                items = exc.items
                read_failed = True
                error = " · ".join(filter(None, (error, str(exc))))
            except Exception as exc:
                log.exception("startup item query failed")
                items = None
                read_failed = True
                error = " · ".join(filter(None, (error, str(exc))))
            self._post_ui(lambda: self._finish_startup_refresh(
                items, backups, error, read_failed=read_failed))

        threading.Thread(target=read, name="StartupQuery", daemon=True).start()


    def _finish_startup_refresh(self, items, backups, error="", *, read_failed=False):
        self._startup_refresh_running = False
        if self._closing:
            return
        previous_error = getattr(self, "_startup_refresh_error_message", "")
        if error or read_failed:
            message = self._i18n.t("startup.read_failed", reason=error) if read_failed else error
            self._report(message, "error", persistent=True)
            self._startup_refresh_error_message = message
        else:
            self._startup_refresh_error_message = ""
            if (previous_error and self._status_message == previous_error
                    and self._status_kind == "error"):
                self._show_check_result("", "info", persistent=True)
        if items is not None:
            self._startup_items_cache = list(items)
            self._startup_ready = True
            self._update_source_filter_dropdown(sorted({item.source for item in items}))
        if backups is not None:
            self._startup_backups = list(backups)
        self._startup_read_error = read_failed
        self._filter_startup_items()
        self._sync_startup_controls()
        if self._startup_refresh_pending:
            self._startup_refresh_pending = False
            self._refresh_startup_list(force=True)


    def _sync_startup_controls(self):
        working = self._startup_busy or self._startup_refresh_running
        ready = "disabled" if working else "normal"
        self._startup_refresh_btn.configure(
            state=ready, text="读取中…" if self._startup_refresh_running else "刷新")
        self._startup_restore_btn.configure(
            state=ready if self._startup_backups else "disabled",
            text=f"恢复 {len(self._startup_backups)}" if self._startup_backups else "恢复")
        self._startup_add_toggle.configure(state=ready)
        self._startup_add_btn.configure(state=ready)
        self._startup_self_btn.configure(
            state=ready, text="关闭自启" if self._self_item() else "启用自启")
        self._update_selected_startup()
        self._sync_startup_feedback()


    def _begin_startup_action(self, label):
        if self._closing or self._startup_busy or self._startup_refresh_running:
            return False
        self._startup_busy = True
        self._sync_startup_controls()
        self._show_check_result(label, "info", persistent=True)
        return True


    def _run_startup_step(self, work, done):
        def run():
            try:
                result = work()
            except Exception as exc:
                log.exception("startup action failed")
                self._post_ui(lambda reason=str(exc): self._finish_startup_action(
                    f"启动项操作失败：{reason}", "error"))
            else:
                self._post_ui(lambda: None if self._closing else done(result))

        threading.Thread(target=run, name="StartupAction", daemon=True).start()


    def _finish_startup_action(self, message, kind="ok", *, refresh=False):
        if self._closing:
            return
        self._startup_busy = False
        self._show_check_result(message, kind)
        if refresh or self._startup_refresh_pending:
            self._startup_refresh_pending = False
            self._refresh_startup_list(force=True)
        else:
            self._sync_startup_controls()


    def _browse_startup_path(self):
        path = filedialog.askopenfilename(title="选择要随 Windows 启动的程序")
        if path:
            self._startup_path_entry.delete(0, "end")
            self._startup_path_entry.insert(0, path)


    def _add_startup_item(self):
        name = self._startup_name_entry.get().strip()
        path = self._startup_path_entry.get().strip()
        if not name or not path:
            self._show_check_result(self._i18n.t("startup.fill_both"), "warning")
            return
        self._add_registry_item(name, path, clear_form=True)


    def _add_registry_item(self, name, path, arguments="", *, clear_form=False):
        if not self._begin_startup_action("正在添加启动项…"):
            return

        def complete(status):
            if status in ("created", "overwritten"):
                if clear_form:
                    # The user may have begun typing the next entry.
                    if self._startup_name_entry.get().strip() == name:
                        self._startup_name_entry.delete(0, "end")
                    if self._startup_path_entry.get().strip() == path:
                        self._startup_path_entry.delete(0, "end")
                    if not (self._startup_name_entry.get().strip()
                            or self._startup_path_entry.get().strip()):
                        self._hide_startup_add_form()
                key = "startup.added" if status == "created" else "startup.overwritten"
                self._finish_startup_action(self._i18n.t(key, name=name), refresh=True)
            elif status in ("stale", "exists"):
                self._finish_startup_action("条目已被更改。列表刷新后请重试。", "warning", refresh=True)
            else:
                self._finish_startup_action(self._i18n.t("startup.add_failed"), "error")

        def confirm(existing):
            if existing is None:
                complete("stale")
                return
            preview = f'"{path}" {arguments}' if arguments else path
            if not self._ask_confirm(
                    self._i18n.t("dialog.overwrite_title"),
                    self._i18n.t("dialog.overwrite_body", name=name, old=existing, new=preview)):
                self._finish_startup_action(
                    self._i18n.t("startup.overwrite_cancelled", name=name), "info")
                return
            if not self._closing:
                self._run_startup_step(lambda: add_registry_startup(
                    name, path, arguments=arguments, overwrite=True, expected_command=existing), complete)

        def after_add(status):
            if status == "exists":
                self._run_startup_step(lambda: get_registry_startup_command(name), confirm)
            else:
                complete(status)

        self._run_startup_step(lambda: add_registry_startup(name, path, arguments=arguments), after_add)


    def _self_item(self):
        key = normalize_key("registry", SELF_STARTUP_NAME)
        return next((item for item in self._startup_items_cache if item.identity() == key), None)


    def _toggle_self_startup(self):
        item = self._self_item()
        if item is not None:
            self._remove_startup_item(item)
            return
        try:
            path, arguments = build_self_startup_parts()
        except ValueError:
            self._show_check_result(self._i18n.t("startup.add_failed"), "error")
        else:
            self._add_registry_item(SELF_STARTUP_NAME, path, arguments)


    def _open_startup_location(self, item: StartupItem):
        if not self._begin_startup_action("正在打开位置…"):
            return

        def done(ok):
            key = "startup.opened_location" if ok else "startup.open_location_failed"
            self._finish_startup_action(self._i18n.t(key, name=item.name), "ok" if ok else "error")

        self._run_startup_step(lambda: open_startup_location(item), done)


    def _remove_startup_item(self, item: StartupItem):
        if not is_known_source(item.source):
            self._show_check_result(self._i18n.t("startup.unknown_source", source=item.source), "error")
            return
        if not self._begin_startup_action("等待确认删除…"):
            return
        if not self._ask_confirm(
                self._i18n.t("dialog.remove_title"),
                self._i18n.t("dialog.remove_body", name=item.name,
                             source=self._format_startup_source(item.source), target=item.path),
                danger=True):
            self._finish_startup_action("已取消删除", "info")
            return
        if self._closing:
            return
        self._show_check_result("正在备份并删除启动项…", "info", persistent=True)

        def done(status):
            if status == "removed":
                self._finish_startup_action(
                    self._i18n.t("startup.removed", name=item.name) + " "
                    + self._i18n.t("startup.backup_ready"), refresh=True)
            elif status == "backup_failed":
                self._finish_startup_action("备份失败，已取消删除。", "error")
            elif status == "stale":
                self._finish_startup_action("条目已被更改。列表刷新后请重试。", "warning", refresh=True)
            else:
                self._finish_startup_action(
                    self._i18n.t("startup.remove_failed", name=item.name), "error", refresh=True)

        self._run_startup_step(lambda: remove_with_backup(item, DATA_DIR), done)


    def _restore_last_removed(self):
        if not self._begin_startup_action("正在读取启动项备份…"):
            return

        def confirm(pending):
            if not pending:
                self._startup_backups = []
                self._finish_startup_action(self._i18n.t("startup.nothing_to_restore"), "info")
                return
            entry = pending[0]
            label = entry.get("name", "")
            if not self._ask_confirm(
                    self._i18n.t("dialog.restore_title"),
                    self._i18n.t("dialog.restore_body", name=label, target=entry.get("path", ""))):
                self._finish_startup_action("已取消恢复", "info")
                return
            if self._closing:
                return
            self._show_check_result("正在恢复启动项…", "info", persistent=True)

            def done(ok):
                key = "startup.restored" if ok else "startup.restore_failed"
                self._finish_startup_action(
                    self._i18n.t(key, name=label), "ok" if ok else "error", refresh=True)

            self._run_startup_step(lambda: restore_backup(entry, DATA_DIR), done)

        self._run_startup_step(lambda: list_backups(DATA_DIR), confirm)
