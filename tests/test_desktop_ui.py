"""Real-Tk presentation contracts, always using isolated desktop and OS doubles."""
import sys
import unittest
from contextlib import ExitStack
from unittest import mock
from tkinter import Frame as TkFrame

from tests import test_gui_regressions as gui
from desktop_ui.controls import KeyboardOptionMenu, KeyboardSwitch
from styles import STYLES


def setUpModule():
    if sys.platform == "win32":
        from tests.isolated_desktop import enter_isolated_desktop
        enter_isolated_desktop()


class DesktopUiTests(unittest.TestCase):
    def setUp(self):
        self.fixture = gui.GuiRegressionTestCase(methodName="runTest")
        try:
            self.fixture.setUp()
        except Exception:
            self.fixture.doCleanups()
            raise
        self.app = self.fixture.app

    def tearDown(self):
        self.fixture.tearDown()
        self.fixture.doCleanups()

    def test_all_navigation_icons_exist_on_first_display(self):
        self.assertEqual(len(self.app._nav_buttons), 3)
        for button in self.app._nav_buttons.values():
            self.assertIsNotNone(button._image_label)
            self.assertTrue(button._image_label.winfo_ismapped())

    def _walk_actual_tabs(self, page):
        origin = self.app._nav_buttons[page]
        origin.focus_force()
        self.app.update()
        stops = []
        for _ in range(80):
            focused = self.app.focus_get()
            self.assertIsNotNone(focused)
            if focused in stops:
                break
            self.assertTrue(focused.winfo_viewable())
            stops.append(focused)
            focused.event_generate("<Tab>")
            self.app.update()
        self.assertIs(self.app.focus_get(), origin)
        self.assertTrue(all(button in stops for button in self.app._nav_buttons.values()))
        return stops

    def test_tab_skips_disabled_startup_actions_and_restores_selected_actions(self):
        from startup_manager import StartupItem
        item = StartupItem("Tab示例", r"C:\Apps\Example.exe", "registry")
        self.app._show_page("startup")
        self.app._startup_items_cache = [item]
        self.app._render_startup_items([item])
        self.app.update()
        actions = (self.app._startup_details_btn, self.app._startup_open_btn,
                   self.app._startup_delete_btn)
        restore = self.app._startup_restore_btn
        callbacks = {button: TkFrame.cget(button, "takefocus") for button in (*actions, restore)}
        stops = self._walk_actual_tabs("startup")
        for button in (*actions, restore):
            self.assertEqual(button.cget("state"), "disabled")
            self.assertNotIn(button, stops)
        self.app._startup_table.selection_set(item.identity())
        self.app.update()
        stops = self._walk_actual_tabs("startup")
        for button in actions:
            self.assertEqual(button.cget("state"), "normal")
            self.assertIn(button, stops)
        self.app._startup_table.selection_remove(item.identity())
        self.app.update()
        stops = self._walk_actual_tabs("startup")
        for button in actions:
            self.assertEqual(button.cget("state"), "disabled")
            self.assertNotIn(button, stops)
        self.app._startup_backups = [{"backup_id": "example"}]
        self.app._sync_startup_controls()
        self.assertIn(restore, self._walk_actual_tabs("startup"))
        self.app._startup_backups = []
        self.app._sync_startup_controls()
        self.assertNotIn(restore, self._walk_actual_tabs("startup"))
        command = mock.Mock()
        restore.configure(command=command)
        restore.focus_force()
        self.app.update()
        restore.event_generate("<Return>")
        restore.event_generate("<space>")
        restore.invoke()
        self.app.update()
        command.assert_not_called()
        for button, callback in callbacks.items():
            self.assertEqual(TkFrame.cget(button, "takefocus"), callback)

    def test_tab_skips_disabled_keyboard_controls_without_reregistering_focus_callback(self):
        controls = (self.app._monitor_switch, self.app._target_dropdown)
        callbacks = {control: TkFrame.cget(control, "takefocus") for control in controls}
        for control in controls:
            control.configure(state="disabled")
        stops = self._walk_actual_tabs("power")
        for control in controls:
            self.assertNotIn(control, stops)
            control.configure(state="normal")
        stops = self._walk_actual_tabs("power")
        for control in controls:
            self.assertIn(control, stops)
            self.assertEqual(TkFrame.cget(control, "takefocus"), callbacks[control])

    def test_navigation_focus_outline_clears_when_focus_moves(self):
        buttons = tuple(self.app._nav_buttons.values())
        observed = []
        for target in (*buttons, self.app._check_btn):
            target.focus_force()
            self.app.update()
            observed.append([index for index, button in enumerate(buttons)
                             if button._canvas.find_withtag("keyboard_focus")])
        self.assertEqual(observed, [[0], [1], [2], []])
        for key, button in self.app._nav_buttons.items():
            self.assertEqual(button.cget("border_color"),
                             self.app._style.border_strong if key == self.app._page else self.app._style.surface)

    def test_navigation_merges_color_and_icon_updates_without_redrawing_unchanged_buttons(self):
        with ExitStack() as stack:
            updates = {
                key: stack.enter_context(mock.patch.object(button, "configure", wraps=button.configure))
                for key, button in self.app._nav_buttons.items()
            }
            self.app._show_page("startup")
            for key in ("power", "startup"):
                self.assertEqual(updates[key].call_count, 1)
                changes = updates[key].call_args.kwargs
                self.assertIn("image", changes)
                self.assertIn("fg_color", changes)
                self.assertTrue(changes["require_redraw"])
            updates["settings"].assert_not_called()
            for update in updates.values():
                update.reset_mock()
            self.app._update_nav_style()
            for update in updates.values():
                update.assert_not_called()

    def test_interval_value_is_visible_native_entry_content(self):
        entry = self.app._interval_entry
        self.assertEqual(entry.get(), "60")
        self.assertEqual(entry._entry.get(), "60")
        self.assertTrue(entry._entry.winfo_ismapped())
        self.assertNotEqual(entry.cget("text_color"), entry.cget("fg_color"))

    def test_disabled_palette_restores_each_theme_and_focus_does_not_move_layout(self):
        button = self.app._check_btn
        geometry = (button.winfo_x(), button.winfo_y(), button.winfo_width(), button.winfo_height())
        for name in STYLES:
            self.app._switch_style(name)
            button.configure(state="disabled")
            self.assertEqual(button.cget("fg_color"), self.app._style.surface)
            self.assertEqual(button._display_color, button.cget("fg_color"))
            self.assertEqual(button.cget("text_color_disabled"), self.app._style.text_secondary)
            button.configure(state="normal")
            self.assertEqual(button.cget("fg_color"), self.app._style.accent)
        button.focus_force()
        self.app.update()
        self.assertTrue(button._canvas.find_withtag("keyboard_focus"))
        self.assertEqual((button.winfo_x(), button.winfo_y(), button.winfo_width(), button.winfo_height()), geometry)

    def test_monitor_status_uses_real_state_and_messages_have_priority(self):
        self.app._monitor_running = False
        self.app._sync_monitor_feedback()
        self.assertEqual(self.app._check_result_label.cget("text"), "监控已暂停")
        self.app.cfg["monitor_enabled"] = False
        self.app._monitor_running = True
        self.app._sync_monitor_feedback()
        self.assertEqual(self.app._check_result_label.cget("text"), "自动监控中")
        self.app._show_check_result("示例错误", "error", persistent=True)
        self.app._monitor_running = False
        self.app._sync_monitor_feedback()
        self.assertEqual(self.app._check_result_label.cget("text"), "示例错误")
        self.assertEqual(self.app._check_result_label.cget("text_color"), self.app._style.error)

    def test_badge_semantic_color_survives_all_theme_changes(self):
        for role in ("error", "warning", "success"):
            self.app._set_status_badge("状态示例", getattr(self.app._style, role))
            for name in STYLES:
                self.app._switch_style(name)
                self.app.update()
                self.assertEqual(self.app._power_status_badge.cget("text_color"), getattr(self.app._style, role))
                self.assertTrue(all(button._image_label for button in self.app._nav_buttons.values()))

    def test_empty_filtered_loading_and_error_are_distinct(self):
        self.app._show_page("startup")
        self.app.update()
        self.app._sync_startup_feedback()
        self.assertIn("暂无启动项", self.app._startup_empty_label.cget("text"))
        self.app._startup_query.set("不存在")
        self.app._filter_startup_items()
        self.app.update()
        self.assertIn("没有匹配", self.app._startup_empty_label.cget("text"))
        self.assertTrue(self.app._startup_reset_btn.winfo_ismapped())
        self.app._startup_refresh_running = True
        self.app._sync_startup_feedback()
        self.assertIn("正在读取", self.app._startup_empty_label.cget("text"))
        self.assertEqual(self.app._startup_reset_btn.cget("state"), "disabled")
        self.app._startup_refresh_running = False
        self.app._startup_read_error = True
        self.app._sync_startup_feedback()
        self.assertIn("读取失败", self.app._startup_empty_label.cget("text"))
        self.app._startup_read_error = False
        self.app._reset_startup_filters()
        self.assertEqual(self.app._startup_query.get(), "")
        self.assertEqual(self.app._startup_source_filter, "all")
        self.assertIsNone(self.app._startup_search_job)

    def test_startup_shortcuts_are_page_and_modal_scoped(self):
        self.assertIsNone(self.app._focus_startup_search())
        self.app._show_page("startup")
        self.app.update()
        self.assertEqual(self.app._focus_startup_search(), "break")
        self.app._startup_query.set("demo")
        self.app._toggle_startup_add_form()
        self.assertEqual(self.app._escape_startup(), "break")
        self.assertFalse(self.app._startup_form_open)
        self.assertEqual(self.app._startup_query.get(), "demo")
        self.assertEqual(self.app._escape_startup(), "break")
        self.assertEqual(self.app._startup_query.get(), "")
        self.app._startup_query.set("keep")
        with mock.patch.object(self.app, "grab_current", return_value=object()):
            self.assertIsNone(self.app._escape_startup())
            self.assertIsNone(self.app._focus_startup_search())
        self.assertEqual(self.app._startup_query.get(), "keep")

    def _press_key(self, widget, sequence):
        widget.focus_force()
        self.app.update()
        widget.event_generate(sequence)
        self.fixture._pump(.08)

    def test_real_startup_shortcuts_return_focus_from_hidden_reset_to_search(self):
        self.app._show_page("startup")
        self.app._startup_query.set("demo")
        self.fixture._pump(.08)
        search = self.app._startup_search_entry._entry
        self._press_key(self.app._startup_table, "<Control-f>")
        self.assertIs(self.app.focus_get(), search)
        self.assertTrue(search.selection_present())
        self._press_key(self.app._startup_add_toggle, "<Return>")
        self.assertTrue(self.app._startup_form_open)
        self._press_key(self.app._startup_name_entry._entry, "<Escape>")
        self.assertFalse(self.app._startup_form_open)
        self.assertEqual(self.app._startup_query.get(), "demo")
        self._press_key(search, "<Escape>")
        self.assertEqual(self.app._startup_query.get(), "")
        self.assertFalse(self.app._startup_reset_btn.winfo_viewable())
        self.assertIs(self.app.focus_get(), search)
        self.app._startup_query.set("demo")
        self.fixture._pump(.08)
        self._press_key(self.app._startup_reset_btn, "<Return>")
        self.assertEqual(self.app._startup_query.get(), "")
        self.assertFalse(self.app._startup_reset_btn.winfo_viewable())
        self.assertIs(self.app.focus_get(), search)
        self.assertTrue(search.winfo_viewable())

    def test_hiding_reset_does_not_steal_other_control_or_other_page_focus(self):
        self.app._show_page("startup")
        self.app._startup_query.set("demo")
        self.fixture._pump(.08)
        self._press_key(self.app._startup_add_toggle, "<Escape>")
        self.assertEqual(self.app._startup_query.get(), "")
        self.assertFalse(self.app._startup_reset_btn.winfo_viewable())
        self.assertIs(self.app.focus_get(), self.app._startup_add_toggle)
        self.app._startup_query.set("demo")
        self.fixture._pump(.08)
        settings = self.app._nav_buttons["settings"]
        self._press_key(settings, "<space>")
        self.assertEqual(self.app._page, "settings")
        self._press_key(settings, "<Control-f>")
        self._press_key(settings, "<Escape>")
        self.assertEqual(self.app._startup_query.get(), "demo")
        self.assertIs(self.app.focus_get(), settings)
        self.app._reset_startup_filters()
        self.app.update()
        self.assertFalse(self.app._startup_reset_btn.winfo_viewable())
        self.assertIs(self.app.focus_get(), settings)
        self.assertEqual(self.app._page, "settings")

    def test_details_show_complete_command_without_system_operations(self):
        from startup_manager import StartupItem
        item = StartupItem("完整路径示例", r'"C:\Program Files\Example\example.exe" --long-argument="exact value"', "registry")
        self.app._show_page("startup")
        self.app._startup_items_cache = [item]
        self.app._render_startup_items([item])
        self.app._startup_table.selection_set(item.identity())
        self.app.update()
        self.assertEqual(self.app._startup_details_btn.cget("state"), "normal")
        seen = []
        button_sizes = []
        errors = []
        owned_windows = []
        poll_job = None
        finished = False
        original_modal = self.app._modal

        def record_modal(*args, **kwargs):
            window = original_modal(*args, **kwargs)
            owned_windows.append(window)
            return window

        def close_owned():
            for window in owned_windows:
                if window.winfo_exists():
                    self.app._close_modal(window, None)

        def inspect_and_close():
            import customtkinter as ctk
            nonlocal poll_job, finished
            poll_job = None
            if finished:
                return
            try:
                window = self.app.grab_current()
                if window in owned_windows and window.winfo_viewable():
                    descendants = list(window.winfo_children())
                    for child in descendants:
                        descendants.extend(child.winfo_children())
                    textboxes = [child for child in descendants
                                 if isinstance(child, ctk.CTkTextbox)]
                    buttons = [child for child in descendants
                               if isinstance(child, ctk.CTkButton)
                               and child.cget("text") in ("关闭", "复制命令")]
                    if (textboxes and {button.cget("text") for button in buttons} == {"关闭", "复制命令"}
                            and all(button.winfo_viewable() for button in buttons)):
                        for child in textboxes:
                            seen.append((child.get("1.0", "end"), child._textbox.cget("state")))
                        for button in buttons:
                            button_sizes.append((
                                button.winfo_viewable(), button.winfo_height(),
                                round(28 * ctk.ScalingTracker.get_widget_scaling(button))))
                        finished = True
                        close_owned()
                        return
            except Exception as exc:
                errors.append(exc)
                finished = True
                close_owned()
                return
            poll_job = self.app.after(20, inspect_and_close)

        def timeout():
            nonlocal finished
            errors.append(AssertionError("Details modal did not complete within 4 seconds"))
            finished = True
            close_owned()

        watchdog = self.app.after(4000, timeout)
        poll_job = self.app.after(20, inspect_and_close)
        try:
            with mock.patch.object(self.app, "_modal", side_effect=record_modal):
                self.app._show_startup_details(item)
        finally:
            self.app.after_cancel(watchdog)
            if poll_job is not None:
                self.app.after_cancel(poll_job)
        if errors:
            raise errors[0]
        self.assertEqual(len(seen), 1)
        self.assertIn(item.path, seen[0][0])
        self.assertEqual(seen[0][1], "disabled")
        self.assertEqual(len(button_sizes), 2)
        for visible, height, minimum in button_sizes:
            self.assertTrue(visible)
            self.assertGreaterEqual(height, minimum)
        self.assertEqual(self.fixture.switched, [])
        self.assertEqual(self.fixture.created, [])
        # Closing a transient dialog must not leave dead widgets in theme replay.
        self.app._switch_style("Rem")

    def test_keyboard_controls_focus_and_activate_without_mouse(self):
        self.app._show_page("settings")
        self.app.update()
        dropdown = self.app._style_dropdown
        self.assertIsInstance(dropdown, KeyboardOptionMenu)
        dropdown.focus_force()
        self.app.update()
        self.assertIs(self.app.focus_get(), dropdown)
        self.assertEqual(TkFrame.cget(dropdown, "highlightcolor"), self.app._style.accent)
        # Do not open an OS popup during a test: intercept its native post call.
        with mock.patch.object(dropdown._dropdown_menu, "open") as opened:
            dropdown.event_generate("<Return>")
            self.app.update()
            opened.assert_called_once()
            dropdown.configure(state="disabled")
            dropdown.event_generate("<space>")
            self.app.update()
            opened.assert_called_once()
        switches = [widget for widget, _ in self.app._stylables if isinstance(widget, KeyboardSwitch)]
        switch = next(widget for widget in switches if widget is not self.app._monitor_switch)
        switch.focus_force()
        self.app.update()
        self.assertIs(self.app.focus_get(), switch)
        before = switch.get()
        switch.event_generate("<space>")
        self.app.update()
        self.assertNotEqual(switch.get(), before)
        switch.configure(state="disabled")
        switch.event_generate("<Return>")
        self.app.update()
        self.assertNotEqual(switch.get(), before)

    def test_grouped_settings_and_power_controls_fit_all_supported_scales(self):
        import customtkinter as ctk
        try:
            self.app._switch_style("Rem")
            self.app._switch_style("System")
            self.app._show_page("startup")
            self.app._toggle_startup_add_form()
            self.app._hide_startup_add_form()
            self.app._startup_query.set("temporary")
            self.app._reset_startup_filters()
            for scale in (1.0, 1.5, 2.0):
                ctk.set_widget_scaling(scale)
                ctk.set_window_scaling(scale)
                self.app.geometry("510x270")
                for page in ("power", "settings", "startup"):
                    self.app._show_page(page)
                    self.fixture._pump(.12)
                    widgets = {
                        "power": (self.app._check_btn, self.app._target_dropdown, self.app._apply_interval_btn),
                        "settings": (self.app._style_dropdown, self.app._motion_dropdown, self.app._startup_self_btn),
                        "startup": (self.app._startup_table, self.app._startup_delete_btn),
                    }[page]
                    for widget in widgets:
                        self.fixture._assert_inside_page(widget, self.app._pages[page])
                    self.assertFalse(self.app._brand_icon.winfo_ismapped())
                    self.assertFalse(self.app._startup_form_clip.winfo_ismapped())
                    self.assertFalse(self.app._startup_reset_btn.winfo_ismapped())
        finally:
            ctk.set_widget_scaling(1.0)
            ctk.set_window_scaling(1.0)
            self.app.update()


class PaletteTests(unittest.TestCase):
    def test_all_themes_keep_readable_text_on_cards_and_primary_buttons(self):
        def luminance(color):
            values = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
            values = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in values]
            return sum(channel * weight for channel, weight in zip(values, (.2126, .7152, .0722)))
        for name, style in STYLES.items():
            for foreground, background in (
                (style.text_primary, style.card),
                (style.text_secondary, style.card),
                (style.text_muted, style.card),
                (style.accent_text, style.accent),
                (style.accent_text, style.accent_hover),
            ):
                light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
                with self.subTest(theme=name, foreground=foreground, background=background):
                    self.assertGreaterEqual((light + .05) / (dark + .05), 4.5)
