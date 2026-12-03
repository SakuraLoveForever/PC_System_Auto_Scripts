"""Finite motion contracts and real-Tk boundaries, with OS calls mocked."""
import importlib.util
import unittest
from unittest import mock

from tests import test_gui_regressions as gui

if importlib.util.find_spec("ui_motion"):
    from ui_motion import MotionScheduler, system_animations_enabled
else:
    MotionScheduler = None
    system_animations_enabled = None


def setUpModule():
    gui.setUpModule()


class ClockTk:
    def __init__(self):
        self.now = 0.0
        self.jobs = {}
        self.serial = 0

    def after(self, delay, callback):
        self.serial += 1
        self.jobs[self.serial] = callback
        return self.serial

    def after_cancel(self, token):
        del self.jobs[token]

    def step(self, seconds):
        self.now += seconds
        callbacks = list(self.jobs.values())
        self.jobs.clear()
        for callback in callbacks:
            callback()


class MotionSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(MotionScheduler, "finite motion scheduler is missing")
        self.tk = ClockTk()
        self.enabled = True
        self.motion = MotionScheduler(self.tk, lambda: self.enabled, clock=lambda: self.tk.now)

    def test_elapsed_time_finishes_exactly_and_leaves_no_timer(self):
        values = []
        done = []
        self.motion.animate("page", 200, values.append, lambda: done.append(True))
        self.tk.step(.1)
        self.assertGreater(values[-1], .5)
        self.assertLess(values[-1], 1)
        self.tk.step(.3)
        self.assertEqual(values[-1], 1)
        self.assertEqual(done, [True])
        self.assertEqual(self.tk.jobs, {})
        self.assertEqual(self.motion.active_count, 0)

    def test_replacement_never_runs_stale_finish(self):
        done = []
        self.motion.animate("page", 200, lambda t: None, lambda: done.append("old"))
        self.tk.step(.05)
        self.motion.animate("page", 100, lambda t: None, lambda: done.append("new"))
        self.tk.step(.2)
        self.assertEqual(done, ["new"])
        self.assertEqual(self.tk.jobs, {})

    def test_finish_all_settles_and_cancels(self):
        values = []
        self.motion.animate("page", 200, values.append)
        self.motion.finish_all()
        self.assertEqual(values[-1], 1)
        self.assertEqual(self.tk.jobs, {})
        self.assertIsNone(self.motion.timer_id)

    def test_cancel_does_not_finish_and_disabled_is_immediate(self):
        values = []
        self.motion.animate("page", 200, values.append)
        self.motion.cancel("page")
        self.assertNotEqual(values[-1], 1)
        self.enabled = False
        self.motion.animate("page", 200, values.append)
        self.assertEqual(values[-1], 1)
        self.assertEqual(self.tk.jobs, {})


class MotionGuiTests(unittest.TestCase):
    def setUp(self):
        self.preference = mock.patch.object(gui.main_module, "system_animations_enabled", return_value=True, create=True)
        self.preference.start()
        self.fixture = gui.GuiRegressionTestCase(methodName="runTest")
        load = self.fixture._load_config
        self.fixture._load_config = lambda: dict(load(), ui_motion="on")
        try:
            self.fixture.setUp()
        except Exception:
            self.preference.stop()
            self.fixture.doCleanups()
            raise
        self.app = self.fixture.app

    def tearDown(self):
        self.fixture.tearDown()
        self.fixture.doCleanups()
        self.preference.stop()

    def settle(self):
        self.fixture._pump(.35)

    def test_rapid_navigation_last_page_and_idle(self):
        for key in ("startup", "power", "settings"):
            self.app._show_page(key)
        self.assertEqual(self.app._page, "settings")
        self.settle()
        self.assertEqual([key for key, page in self.app._pages.items() if page.winfo_ismapped()], ["settings"])
        self.assertEqual(self.app._pages["settings"].place_info()["x"], "0")
        self.assertEqual(self.app._motion.active_count, 0)
        self.assertIsNone(self.app._motion.timer_id)
        button = self.app._nav_buttons["settings"]
        self.assertAlmostEqual(self.app._nav_indicator.winfo_x(), button.winfo_x() + 12, delta=2)

    def test_reverse_form_and_focus_return_releases_space(self):
        self.app._show_page("startup")
        self.settle()
        table_height = self.app._startup_table.winfo_height()
        self.app._toggle_startup_add_form()
        self.fixture._pump(.06)
        self.app._hide_startup_add_form()
        self.app._toggle_startup_add_form()
        self.settle()
        self.assertTrue(self.app._startup_add_form.winfo_ismapped())
        self.app._startup_name_entry.focus_force()
        self.app.update()
        self.app._hide_startup_add_form()
        self.app.update()
        self.assertIs(self.app.focus_get(), self.app._startup_add_toggle)
        self.settle()
        self.assertFalse(self.app._startup_add_form.winfo_ismapped())
        self.assertEqual(self.app._startup_table.winfo_height(), table_height)

    def test_theme_change_during_hover_and_page_has_only_new_colors(self):
        self.app._show_page("settings")
        button = self.app._check_btn
        button._on_enter()
        self.fixture._pump(.04)
        self.app._switch_style("Rem")
        self.settle()
        self.assertEqual(button._display_color, self.app._style.accent_hover)
        self.assertEqual(self.app._nav_indicator.cget("fg_color"), self.app._style.accent)
        self.assertEqual(self.app._motion.active_count, 0)
        button._on_leave()
        self.settle()
        self.assertEqual(button._display_color, self.app._style.accent)

    def test_disabled_button_keyboard_and_no_business_delay(self):
        calls = []
        button = self.app._check_btn
        button.configure(command=lambda: calls.append("clicked"), state="disabled")
        button._on_enter()
        button._clicked()
        self.assertEqual(calls, [])
        self.assertEqual(button._display_color, button.cget("fg_color"))
        button.configure(state="normal")
        button.focus_force()
        self.app.update()
        button.event_generate("<Return>")
        self.app.update()
        self.assertEqual(calls, ["clicked"])
        self.assertEqual(button.cget("border_color"), self.app._style.accent)
        button._clicked()
        self.assertEqual(calls, ["clicked", "clicked"])

    def test_disable_and_hidden_destroy_cleanup(self):
        self.app._show_page("startup")
        self.app._toggle_startup_add_form()
        self.app._set_setting("ui_motion", "off")
        self.assertEqual(self.app._motion.active_count, 0)
        self.assertIsNone(self.app._motion.timer_id)
        self.app._set_setting("ui_motion", "on")
        self.app._show_page("settings")
        self.app.withdraw()
        self.app.update()
        self.assertEqual(self.app._motion.active_count, 0)
        self.assertIsNone(self.app._motion.timer_id)
        self.app.deiconify()
        self.app._show_page("power")
        motion = self.app._motion
        self.app.destroy()
        self.assertEqual(motion.active_count, 0)
        self.assertIsNone(motion.timer_id)

    def test_windows_preference_and_status_error_readability(self):
        with mock.patch.object(gui.main_module, "system_animations_enabled", return_value=False):
            self.app._set_setting("ui_motion", "on")
            self.app._show_page("settings")
            self.assertGreater(self.app._motion.active_count, 0)
            self.app._set_setting("ui_motion", "system")
            self.assertEqual(self.app._motion.active_count, 0)
            self.app._show_page("startup")
            self.assertEqual(self.app._motion.active_count, 0)
            self.app._set_setting("ui_motion", "on")
            self.app._show_page("power")
            self.assertGreater(self.app._motion.active_count, 0)
            self.app._set_setting("ui_motion", "off")
            self.assertEqual(self.app._motion.active_count, 0)
            self.assertEqual(self.fixture.saved[-1]["ui_motion"], "off")
        message = "操作失败：" + "完整详情" * 30
        self.app._show_check_result(message, "error", persistent=True)
        self.assertEqual(self.app._status_message, message)
        self.assertEqual(self.app._check_result_label.cget("text_color"), self.app._style.error)
        self.assertNotIn("status", self.app._motion.active_keys)

    def test_destroy_hovered_widget_cancels_its_transition(self):
        self.settle()
        button = self.app._check_btn
        button._on_enter()
        self.assertGreater(self.app._motion.active_count, 0)
        button.destroy()
        self.assertEqual(self.app._motion.active_count, 0)
        self.assertIsNone(self.app._motion.timer_id)


    def test_focus_border_survives_hover_and_theme_change(self):
        button = self.app._check_btn
        button.focus_force()
        self.app.update()
        button._on_enter()
        self.fixture._pump(.04)
        self.assertEqual(button.cget("border_color"), self.app._style.accent)
        self.app._switch_style("Rem")
        self.settle()
        self.assertEqual(button.cget("border_color"), self.app._style.accent)

    def test_page_hidden_button_settles_without_pending_work(self):
        self.settle()
        button = self.app._check_btn
        button._on_enter()
        self.app._show_page("startup")
        self.app.update()
        self.assertNotIn(button, self.app._motion.active_keys)
        self.assertEqual(button._display_color, button.cget("fg_color"))


    def test_minimum_size_animated_pages_and_form_fit_after_settling(self):
        self.app.geometry("510x270")
        for key, widgets in (
            ("power", (self.app._power_card, self.app._check_btn)),
            ("settings", (self.app._style_dropdown, self.app._startup_self_btn)),
            ("startup", (self.app._startup_table, self.app._startup_add_toggle)),
        ):
            self.app._show_page(key)
            self.settle()
            for widget in widgets:
                self.fixture._assert_inside_page(widget, self.app._pages[key])
        self.app._toggle_startup_add_form()
        self.settle()
        for widget in (self.app._startup_name_entry, self.app._startup_path_entry,
                       self.app._startup_add_btn, self.app._startup_table):
            self.fixture._assert_inside_page(widget, self.app._pages["startup"])
        self.app._hide_startup_add_form()
        self.settle()
        self.assertFalse(self.app._startup_name_entry.winfo_ismapped())
        self.assertEqual(self.app._motion.active_count, 0)


    def test_leaving_startup_settles_hidden_form(self):
        self.app._show_page("startup")
        self.app._toggle_startup_add_form()
        self.assertIn("form", self.app._motion.active_keys)
        self.app._show_page("power")
        self.assertNotIn("form", self.app._motion.active_keys)
        self.app._show_page("startup")
        self.settle()
        self.assertEqual(self.app._startup_form_height, 34)
        self.assertTrue(self.app._startup_add_btn.winfo_ismapped())

    def test_pointer_press_theme_change_and_space_keep_command_immediate(self):
        calls = []
        button = self.app._check_btn
        button.configure(command=lambda: calls.append("clicked"))
        button._canvas.event_generate("<Enter>")
        button._canvas.event_generate("<Button-1>")
        self.assertEqual(calls, ["clicked"])
        self.app._switch_style("Rem")
        button._canvas.event_generate("<ButtonRelease-1>")
        self.settle()
        self.assertEqual(button._display_color, self.app._style.accent_hover)
        button.focus_force()
        self.app.update()
        button.event_generate("<space>")
        self.assertEqual(calls, ["clicked", "clicked"])


    def test_navigation_keyboard_selection_keeps_focus_ring(self):
        button = self.app._nav_buttons["startup"]
        button.focus_force()
        self.app.update()
        button.event_generate("<Return>")
        self.assertEqual(self.app._page, "startup")
        self.assertEqual(button.cget("border_color"), self.app._style.accent)


    def test_scaled_navigation_and_page_entry_use_logical_coordinates(self):
        import customtkinter as ctk
        try:
            for scale in (1.0, 1.5, 2.0):
                ctk.set_widget_scaling(scale)
                ctk.set_window_scaling(scale)
                self.app.geometry("510x270")
                self.settle()
                for index, key in enumerate(("power", "startup", "settings")):
                    with self.subTest(scale=scale, page=key):
                        if self.app._page == key:
                            self.app._show_page("settings" if key != "settings" else "power")
                            self.settle()
                        self.app._show_page(key)
                        page = self.app._pages[key]
                        # animate(0) starts at 12 logical pixels, before an event-loop tick.
                        self.assertEqual(int(page.place_info()["x"]), round(12 * scale))
                        self.settle()
                        button = self.app._nav_buttons[key]
                        self.assertAlmostEqual(self.app._nav_indicator.winfo_x(),
                                               button.winfo_x() + round(12 * scale), delta=2)
                        self.assertEqual(int(page.place_info()["x"]), 0)
                        self.assertEqual(self.app._nav_indicator.winfo_y(), {1.0: 35, 1.5: 53, 2.0: 70}[scale])
                        self.assertEqual(page.winfo_width(), page.master.winfo_width())
                        self.assertEqual(page.winfo_height(), page.master.winfo_height())
                        self.assertEqual(self.app._motion.active_count, 0)
        finally:
            ctk.set_widget_scaling(1.0)
            ctk.set_window_scaling(1.0)
            self.settle()

    def test_runtime_scaling_preserves_settled_and_in_flight_positions(self):
        import customtkinter as ctk
        try:
            self.app._show_page("settings")
            self.settle()
            ctk.set_widget_scaling(1.5)
            ctk.set_window_scaling(1.5)
            self.settle()
            button = self.app._nav_buttons["settings"]
            self.assertAlmostEqual(self.app._nav_indicator.winfo_x(), button.winfo_x() + 18, delta=2)
            self.app._show_page("startup")
            ctk.set_widget_scaling(2.0)
            ctk.set_window_scaling(2.0)
            # CTk must replay the last complete logical geometry, not raw Tk coordinates.
            self.assertEqual(int(self.app._pages["startup"].place_info()["x"]), 24)
            self.settle()
            button = self.app._nav_buttons["startup"]
            self.assertAlmostEqual(self.app._nav_indicator.winfo_x(), button.winfo_x() + 24, delta=2)
            self.assertEqual(int(self.app._pages["startup"].place_info()["x"]), 0)
            self.assertEqual(self.app._nav_indicator.winfo_y(), 70)
            self.assertEqual(self.app._pages["startup"].winfo_width(), self.app._page_host.winfo_width())
            self.assertEqual(self.app._motion.active_count, 0)
            self.assertIsNone(self.app._motion.timer_id)
        finally:
            ctk.set_widget_scaling(1.0)
            ctk.set_window_scaling(1.0)
            self.settle()
