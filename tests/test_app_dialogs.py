"""Modal keyboard regressions on the inactive desktop with mocked OS services."""
import sys
import time
import unittest

import customtkinter as ctk

from app_dialogs import AppDialogs
from tests import test_gui_regressions as gui


def setUpModule():
    if sys.platform == "win32":
        from tests.isolated_desktop import enter_isolated_desktop
        enter_isolated_desktop()


class DialogKeyboardTests(unittest.TestCase):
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

    def _confirm_with_key(self, caption=None, key="<Return>"):
        errors = []
        observed = []
        deadline = time.monotonic() + 15

        def timeout():
            errors.append(AssertionError("modal keyboard test did not finish within 15 seconds"))
            for child in self.app.winfo_children():
                if isinstance(child, ctk.CTkToplevel):
                    self.app._close_modal(child, False)

        def send_key():
            window = self.app.grab_current()
            try:
                self.assertIsInstance(window, ctk.CTkToplevel)
                buttons = [child for parent in window.winfo_children()
                           for child in parent.winfo_children()
                           if isinstance(child, ctk.CTkButton)]
                if not window.winfo_viewable() or not all(button.winfo_ismapped() for button in buttons):
                    self.assertLess(time.monotonic(), deadline, "dialog controls did not map")
                    self.app.after(50, send_key)
                    return
                cancel = next(b for b in buttons if b.cget("text") == self.app._i18n.t("general.cancel"))
                if caption is None:
                    window.focus_force()
                    window.event_generate(key)
                else:
                    button = next(b for b in buttons if b.cget("text") == caption)
                    button.focus_force()
                    self.app.update()
                    self.assertIs(self.app.focus_get(), button)
                    self.assertEqual(button.cget("border_color"), self.app._style.accent)
                    observed.append(button)
                    button.event_generate(key)
                if window.winfo_exists():
                    # A no-op on the dialog body must not become confirmation.
                    cancel.invoke()
            except Exception as exc:
                errors.append(exc)
                if window is not None and window.winfo_exists():
                    self.app._close_modal(window, False)

        before = len(self.app._stylables)
        timeout_id = self.app.after(15000, timeout)
        self.app.after(450, send_key)
        try:
            result = AppDialogs._ask_confirm(self.app, "删除启动项？", "确认前先备份。", danger=True)
        finally:
            self.app.after_cancel(timeout_id)
        if errors:
            raise errors[0]
        self.assertEqual(len(self.app._stylables), before)
        if observed:
            self.assertFalse(observed[0].winfo_exists())
        self.app._switch_style("Rem")
        self.app._switch_style("System")
        return result

    def test_cancel_focus_enter_cancels_instead_of_confirming(self):
        self.assertFalse(self._confirm_with_key(self.app._i18n.t("general.cancel")))

    def test_confirm_focus_enter_confirms(self):
        self.assertTrue(self._confirm_with_key(self.app._i18n.t("general.ok")))

    def test_escape_cancels(self):
        self.assertFalse(self._confirm_with_key(key="<Escape>"))

    def test_unfocused_return_is_not_a_destructive_default(self):
        self.assertFalse(self._confirm_with_key())

    def test_space_activates_only_the_focused_button(self):
        self.assertFalse(self._confirm_with_key(self.app._i18n.t("general.cancel"), "<space>"))

    def test_target_picker_escape_cancels_and_keeps_monitor_off(self):
        errors = []

        def escape():
            window = self.app.grab_current()
            if window is not None:
                window.event_generate("<Escape>")

        def timeout():
            errors.append(AssertionError("target picker did not respond to Escape"))
            for child in self.app.winfo_children():
                if isinstance(child, ctk.CTkToplevel):
                    self.app._close_modal(child, None)

        timeout_id = self.app.after(15000, timeout)
        self.app.after(450, escape)
        try:
            self.app._pick_target_from_setup(enable=True)
        finally:
            self.app.after_cancel(timeout_id)
        self.assertEqual(errors, [])
        self.assertFalse(self.app.cfg["monitor_enabled"])
        self.assertFalse(self.app.power_monitor.running)

    def test_dialog_buttons_remain_keyboard_reachable_without_theme_registry(self):
        window = self.app._modal("键盘测试", width=260, height=100)
        calls = []
        try:
            first = self.app._dialog_button(window, "第一个", lambda: calls.append("first"))
            second = self.app._dialog_button(window, "第二个", lambda: calls.append("second"))
            first.pack(side="left")
            second.pack(side="left")
            self.assertTrue(self.fixture._wait_for(
                lambda: first.winfo_ismapped() and second.winfo_ismapped(), 5))
            self.assertIs(first.tk_focusNext(), second)
            first.focus_force()
            self.app.update()
            first.event_generate("<Tab>")
            self.app.update()
            self.assertIs(self.app.focus_get(), second)
            second.event_generate("<space>")
            self.assertEqual(calls, ["second"])
            self.assertFalse(any(widget in (first, second) for widget, _ in self.app._stylables))
        finally:
            self.app._close_modal(window, False)

    def test_real_default_focus_centering_and_button_height_at_supported_scales(self):
        def inspect_dialog(invoke, expected_focus, scale):
            errors = []
            inspected = []

            def close_on_timeout():
                errors.append(AssertionError("modal inspection did not complete within 15 seconds"))
                for child in self.app.winfo_children():
                    if isinstance(child, ctk.CTkToplevel):
                        self.app._close_modal(child, False)

            def inspect():
                window = self.app.grab_current()
                if not isinstance(window, ctk.CTkToplevel) or not window.winfo_viewable():
                    self.app.after(50, inspect)
                    return
                queue = list(window.winfo_children())
                buttons = []
                while queue:
                    child = queue.pop()
                    queue.extend(child.winfo_children())
                    if isinstance(child, ctk.CTkButton):
                        buttons.append(child)
                if not buttons or not all(button.winfo_ismapped() for button in buttons):
                    self.app.after(50, inspect)
                    return
                try:
                    default = next(button for button in buttons if button.cget("text") == expected_focus)
                    self.assertIs(self.app.focus_get(), default)
                    dx = (window.winfo_rootx() - self.app.winfo_rootx()
                          + (window.winfo_width() - self.app.winfo_width()) / 2)
                    dy = (window.winfo_rooty() - self.app.winfo_rooty()
                          + (window.winfo_height() - self.app.winfo_height()) / 2)
                    # Native title bar/border offsets are not CTk-scaled content.
                    self.assertLessEqual(abs(dx), 18)
                    self.assertLessEqual(abs(dy), 50)
                    for button in buttons:
                        self.assertGreaterEqual(button.winfo_height(), round(28 * scale))
                    inspected.append(True)
                except Exception as exc:
                    errors.append(exc)
                finally:
                    self.app._close_modal(window, False)

            watchdog = self.app.after(15000, close_on_timeout)
            self.app.after(550, inspect)
            try:
                invoke()
            finally:
                self.app.after_cancel(watchdog)
            if errors:
                raise errors[0]
            self.assertEqual(inspected, [True])

        try:
            for scale in (1.0, 1.5, 2.0):
                ctk.set_widget_scaling(scale)
                ctk.set_window_scaling(scale)
                self.app.geometry("580x290+40+40")
                self.app.update()
                with self.subTest(scale=scale, dialog="confirm"):
                    inspect_dialog(lambda: AppDialogs._ask_confirm(
                        self.app, "删除启动项？", "示例正文，不执行系统操作。", danger=True),
                        self.app._i18n.t("general.cancel"), scale)
                with self.subTest(scale=scale, dialog="setup"):
                    self.app.cfg["setup_completed"] = False
                    inspect_dialog(lambda: AppDialogs._show_first_run_setup(self.app),
                                   self.app._i18n.t("setup.skip"), scale)
                with self.subTest(scale=scale, dialog="target"):
                    inspect_dialog(lambda: self.app._pick_target_from_setup(enable=False),
                                   self.app._i18n.t("general.cancel"), scale)
        finally:
            ctk.set_widget_scaling(1.0)
            ctk.set_window_scaling(1.0)
            self.app.update()

    def test_initial_focus_does_not_override_user_selection_on_later_mapping(self):
        window = self.app._modal("焦点只初始化一次", width=280, height=100)
        try:
            frame = ctk.CTkFrame(window)
            frame.pack()
            first = self.app._dialog_button(frame, "默认", lambda: None)
            second = self.app._dialog_button(frame, "用户选择", lambda: None)
            first.pack(side="left")
            second.pack(side="left")
            window.grab_set()
            self.app._focus_modal_control(window, first)
            self.assertTrue(self.fixture._wait_for(
                lambda: first.winfo_ismapped() and self.app.focus_get() is first, 5))
            second.focus_force()
            self.app.update()
            first.pack_forget()
            first.pack(side="left")
            self.app.update()
            self.assertIs(self.app.focus_get(), second)
        finally:
            self.app._close_modal(window, False)
