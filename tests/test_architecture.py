"""Pure presentation data and module boundaries; no GUI or system mutation."""
from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from itertools import permutations
from types import SimpleNamespace
import unittest
from unittest import mock

from view_models import build_target_options, filter_startup_items, startup_sort_token, unique_plan_labels
import windows_runtime
import startup_controller
from startup_controller import StartupController
from startup_manager import StartupItem, StartupReadError
from desktop_ui.startup_page import StartupView
from i18n import I18n
from power_controller import PowerController
from tray_controller import TrayController
import power_controller
from styles import STYLES


ROOT = Path(__file__).resolve().parents[1]


def plan(guid, name, *, usable=True, acceptable=False, active=False):
    return SimpleNamespace(guid=guid, name=name, is_usable=usable, is_acceptable=acceptable, is_active=active)


def item(name, path, source="registry"):
    return SimpleNamespace(name=name, path=path, source=source)


class PresentationDataTests(unittest.TestCase):
    def test_options_exclude_unusable_and_keep_auto_policy(self):
        plans = [plan("a", "平衡"), plan("b", "高性能", acceptable=True),
                 plan("c", "不可用", usable=False)]
        options = build_target_options(plans, "b", "自动选择")
        self.assertEqual(options.values, ["自动选择", "平衡", "★ 高性能"])
        self.assertEqual(options.guid_by_label, {"自动选择": None, "平衡": "a", "★ 高性能": "b"})
        self.assertEqual(options.label_by_guid, {"a": "平衡", "b": "★ 高性能"})

    def test_duplicate_names_with_same_short_guid_remain_distinct(self):
        first = "12345678-1111-1111-1111-111111111111"
        second = "12345678-2222-2222-2222-222222222222"
        options = build_target_options([plan(first, "同名"), plan(second, "同名")], None, "自动选择")
        self.assertEqual(len(set(options.values)), 3)
        for guid in (first, second):
            self.assertEqual(options.guid_by_label[options.label_by_guid[guid]], guid)

    def test_plan_named_auto_does_not_overwrite_auto_choice(self):
        options = build_target_options([plan("a", "自动选择")], None, "自动选择")
        self.assertIsNone(options.guid_by_label["自动选择"])
        self.assertEqual(options.guid_by_label[options.label_by_guid["a"]], "a")

    def test_acceptable_marker_and_empty_snapshot(self):
        options = build_target_options([plan("a", "可用", acceptable=True)], None, "自动选择")
        self.assertEqual(options.values[1], "✓ 可用")
        self.assertEqual(build_target_options([], None, "自动选择").values, ["自动选择"])

    def test_generated_full_guid_labels_cannot_overwrite_other_original_names(self):
        a = "aaaaaaaa-1111-1111-1111-111111111111"
        b = "bbbbbbbb-2222-2222-2222-222222222222"
        c = "bbbbbbbb-3333-3333-3333-333333333333"
        rows = [plan(a, f"Foo ({c.upper()})"), plan(b, "Foo"), plan(c, "Foo")]
        expected = None
        for order in permutations(rows):
            with self.subTest(order=[row.guid for row in order]):
                options = build_target_options(order, None, "自动选择")
                self.assertEqual(len(set(options.values)), 4)
                for row in rows:
                    self.assertEqual(options.guid_by_label[options.label_by_guid[row.guid]], row.guid)
                if expected is None:
                    expected = options.label_by_guid
                self.assertEqual(options.label_by_guid, expected)
        rows.append(plan("dddddddd-4444-4444-4444-444444444444", f"Foo ({c.upper()} · 2)"))
        labels = unique_plan_labels(rows)
        self.assertEqual(len(set(labels.values())), 4)
        self.assertIn("· 3", labels[c])

    def test_stale_target_placeholder_is_never_bound_to_a_real_same_named_plan(self):
        class Host(PowerController):
            pass

        app = Host()
        missing = "deadbeef-4444-4444-4444-444444444444"
        app.power_monitor = SimpleNamespace(target_guid=missing)
        app._i18n = I18n()
        placeholder = app._missing_target_label(missing)
        app._target_dropdown = mock.Mock()
        choices = []
        app._target_dropdown.configure.side_effect = lambda values: choices.extend(values)
        app._target_dropdown.cget.side_effect = lambda _: choices
        app._refresh_target_dropdown_items([
            plan("aaaaaaaa-1111-1111-1111-111111111111", placeholder)])
        self.assertEqual(len(set(choices)), 3)
        self.assertNotIn(placeholder, app._target_guid_map)
        self.assertIsNone(app._target_guid_map["自动选择"])
        app._target_dropdown.set.assert_called_with(placeholder)

    def test_manual_and_tray_menus_share_unique_labels_and_full_guid_commands(self):
        class Host(PowerController, TrayController):
            pass

        app = Host()
        app._power_plans_cache = [
            plan("bbbbbbbb-2222-2222-2222-222222222222", "同名", active=True),
            plan("bbbbbbbb-3333-3333-3333-333333333333", "同名"),
            plan("bbbbbbbb-4444-4444-4444-444444444444", "同名")]
        app._style, app._i18n = STYLES["System"], I18n()
        app._switch_running = app._check_running = False
        app._do_switch_plan = mock.Mock()
        app._post_ui = mock.Mock()
        with mock.patch.object(power_controller, "Menu") as menu, \
             mock.patch.object(power_controller, "_compact_popup"), \
             mock.patch.object(power_controller, "_ui_font_family", return_value="Arial"), \
             mock.patch.object(power_controller.ctk.ScalingTracker, "get_widget_scaling", return_value=1):
            app._show_plan_menu(SimpleNamespace(winfo_rootx=lambda: 0, winfo_rooty=lambda: 0,
                                                winfo_height=lambda: 28))
            actions = menu.return_value.add_command.call_args_list
        labels = [action.kwargs["label"] for action in actions]
        self.assertEqual(len(set(labels)), 3)
        self.assertTrue(labels[0].endswith("  ✓"))
        for action in actions:
            action.kwargs["command"]()
        self.assertEqual([call.args[0] for call in app._do_switch_plan.call_args_list],
                         [row.guid for row in app._power_plans_cache])
        tray = app._tray_menu()
        self.assertEqual([entry.text for entry in tray.items[2].submenu.items], labels)
        app._post_ui.assert_not_called()

    def test_source_filter_intersects_case_insensitive_name_and_path_search(self):
        rows = [item("同步", r"C:\Apps\SYNC.exe"),
                item("Sync", r"C:\Tools\other.exe", "startup_folder"),
                item("其他", r"C:\Apps\Other.exe")]
        original = list(rows)
        self.assertEqual(filter_startup_items(rows, query=" sync ", source="registry"), [rows[0]])
        self.assertEqual(filter_startup_items(rows, query="不存在"), [])
        self.assertEqual(rows, original)

    def test_sort_is_chinese_aware_stable_and_reversible(self):
        rows = [item("桌面", "b"), item("备份", "a"), item("备份", "c")]
        self.assertEqual(filter_startup_items(rows), [rows[1], rows[2], rows[0]])
        self.assertEqual(filter_startup_items(rows, ascending=False), [rows[0], rows[1], rows[2]])
        self.assertEqual(filter_startup_items(rows, sort_key="path"), [rows[1], rows[0], rows[2]])
        self.assertEqual(startup_sort_token("ABC"), "abc")

    def test_source_sort_uses_localized_labels_and_preserves_unknown_sources(self):
        rows = [item("one", "", "registry"), item("two", "", "other")]
        self.assertEqual(filter_startup_items(rows, sort_key="source", source_labels={"registry": "A"}), rows)
        self.assertEqual(filter_startup_items(rows, source="other"), [rows[1]])


class ArchitectureBoundaryTests(unittest.TestCase):
    def test_config_and_presentation_models_import_without_tk(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, PC_AUTO_SCRIPTS_DATA_DIR=temp)
            result = subprocess.run(
                [sys.executable, "-c", "import sys; import config_store, view_models; "
                 "assert 'tkinter' not in sys.modules; print('independent imports OK')"],
                cwd=ROOT, env=env, text=True, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("independent imports OK", result.stdout)

    def test_lower_layers_do_not_import_application_or_entrypoint(self):
        paths = [ROOT / name for name in (
            "config_store.py", "windows_runtime.py", "view_models.py", "power_controller.py",
            "startup_controller.py", "tray_controller.py", "app_dialogs.py")]
        paths += list((ROOT / "desktop_ui").glob("*.py"))
        for path in paths:
            with self.subTest(path=path.name):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                imports = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
                imports += [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                            for alias in node.names]
                self.assertFalse({"application", "main"}.intersection(imports))

    def test_ipc_worker_queues_wake_without_calling_tk(self):
        queued = []
        app = SimpleNamespace(_running=True, _restore_from_ipc=mock.Mock(), after=mock.Mock())

        def post(callback):
            queued.append(callback)
            app._running = False

        app._post_ui = post
        connection = mock.Mock()
        connection.recv.return_value = b"PCAS/1 show\n"
        server = mock.Mock()
        server.accept.return_value = (connection, ("127.0.0.1", 1))
        thread = mock.Mock()
        thread.start.side_effect = lambda: thread.target()

        def make_thread(**kwargs):
            thread.target = kwargs["target"]
            return thread

        with mock.patch.object(windows_runtime.socket, "socket", return_value=server), \
             mock.patch.object(windows_runtime.threading, "Thread", side_effect=make_thread), \
             mock.patch.object(windows_runtime, "_ipc_server_socket", None):
            self.assertTrue(windows_runtime._start_ipc_server(app))
            windows_runtime._stop_ipc_server()

        app.after.assert_not_called()
        app._restore_from_ipc.assert_not_called()
        connection.sendall.assert_called_once_with(b"PCAS/1 ok\n")
        self.assertEqual(queued, [app._restore_from_ipc])
        queued[0]()
        app._restore_from_ipc.assert_called_once_with()


class StartupReadFeedbackTests(unittest.TestCase):
    """Exercise the real refresh/finish/render path with inert widget doubles."""

    def setUp(self):
        class Host(StartupController, StartupView):
            pass

        self.app = app = Host()
        app._closing = False
        app._startup_busy = False
        app._startup_refresh_running = False
        app._startup_refresh_pending = False
        app._startup_ready = False
        app._startup_read_error = False
        app._startup_items_cache = []
        app._startup_backups = []
        app._startup_rows = {}
        app._startup_query = SimpleNamespace(get=lambda: "")
        app._startup_source_filter = "all"
        app._sort_key = "name"
        app._sort_ascending = True
        app._i18n = I18n()
        app._status_message = ""
        app._status_kind = "info"
        for name in ("_startup_count_label", "_startup_empty_label", "_startup_reset_btn",
                     "_startup_details_btn", "_startup_refresh_btn", "_startup_restore_btn",
                     "_startup_add_toggle", "_startup_add_btn", "_startup_self_btn",
                     "_startup_open_btn", "_startup_delete_btn"):
            setattr(app, name, mock.Mock())
        app._startup_table = mock.Mock()
        app._startup_table.selection.return_value = ()
        app._startup_table.get_children.return_value = ()
        app._startup_table.yview.return_value = (0.0, 1.0)
        self.callbacks = []
        app._post_ui = self.callbacks.append

        def report(message, kind="info", persistent=False):
            app._status_message = message
            app._status_kind = kind

        app._report = report
        app._show_check_result = mock.Mock(side_effect=report)

    def _read(self, items=(), *, read_error=None, backup_error=None):
        def worker(*, target, **kwargs):
            return SimpleNamespace(start=target)

        with mock.patch.object(startup_controller, "get_all_items", return_value=list(items),
                               side_effect=read_error) as read, \
             mock.patch.object(startup_controller, "list_backups", return_value=[],
                               side_effect=backup_error) as backups, \
             mock.patch.object(startup_controller.threading, "Thread", side_effect=worker):
            self.app._request_startup_refresh()
            read.assert_called_once_with()
            backups.assert_called_once_with(startup_controller.DATA_DIR)
        self.assertTrue(self.app._startup_refresh_running)
        self.assertEqual(len(self.callbacks), 1)
        return self.callbacks.pop()

    def _empty_text(self):
        return self.app._startup_empty_label.configure.call_args.kwargs["text"]

    def test_unavailable_sources_with_empty_partial_result_show_read_failure(self):
        self._read(read_error=StartupReadError([], ["unavailable"]))()
        self.assertTrue(self.app._startup_read_error)
        self.assertIn("读取失败", self._empty_text())
        self.assertIn("刷新", self._empty_text())
        self.assertNotIn("可使用", self._empty_text())
        self.assertIn("unavailable", self.app._status_message)
        self.assertFalse(self.app._startup_refresh_running)
        self.assertEqual(self.app._startup_refresh_btn.configure.call_args.kwargs["state"], "normal")

    def test_partial_read_failure_keeps_successfully_read_rows(self):
        entry = StartupItem("同步", r"C:\Apps\Sync.exe", "registry")
        self._read(read_error=StartupReadError([entry], ["other source unavailable"]))()
        self.assertTrue(self.app._startup_read_error)
        self.assertEqual(self.app._startup_items_cache, [entry])
        self.assertEqual(self.app._startup_rows, {entry.identity(): entry})
        self.app._startup_table.insert.assert_called_once()
        self.app._startup_empty_label.place_forget.assert_called()

    def test_backup_ledger_error_does_not_turn_empty_list_into_read_failure(self):
        self._read(backup_error=ValueError("invalid ledger"))()
        self.assertFalse(self.app._startup_read_error)
        self.assertIn("暂无启动项", self._empty_text())
        self.assertTrue(self.app._status_message.startswith("备份台账无法读取："))

    def test_successful_empty_read_is_not_an_error(self):
        self._read()()
        self.assertFalse(self.app._startup_read_error)
        self.assertTrue(self.app._startup_ready)
        self.assertIn("暂无启动项", self._empty_text())
        self.assertEqual(self.app._status_message, "")

    def test_successful_retry_clears_only_the_owned_persistent_error(self):
        self._read(read_error=StartupReadError([], ["unavailable"]))()
        self.assertEqual(self.app._status_kind, "error")
        self._read()()
        self.assertFalse(self.app._startup_read_error)
        self.assertIn("暂无启动项", self._empty_text())
        self.assertEqual(self.app._status_message, "")
        self.app._show_check_result.assert_called_once_with("", "info", persistent=True)

    def test_successful_retry_does_not_clear_a_newer_unrelated_message(self):
        self._read(read_error=StartupReadError([], ["unavailable"]))()
        finish = self._read()
        self.app._show_check_result("电源操作失败", "error", persistent=True)
        self.app._show_check_result.reset_mock()
        finish()
        self.assertFalse(self.app._startup_read_error)
        self.assertEqual(self.app._status_message, "电源操作失败")
        self.app._show_check_result.assert_not_called()

    def test_backup_only_retry_replaces_list_error_without_a_false_failure_overlay(self):
        self._read(read_error=StartupReadError([], ["unavailable"]))()
        self._read(backup_error=ValueError("invalid ledger"))()
        self.assertFalse(self.app._startup_read_error)
        self.assertIn("暂无启动项", self._empty_text())
        self.assertTrue(self.app._status_message.startswith("备份台账无法读取："))
        self.assertNotIn("unavailable", self.app._status_message)


if __name__ == "__main__":
    unittest.main()
