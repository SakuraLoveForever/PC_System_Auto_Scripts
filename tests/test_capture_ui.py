"""Capture safety without GUI, native drawing or access to any screen pixels."""
import ast
import _tkinter
import ctypes
import heapq
import io
import os
import sys
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout

from PIL import Image

from tools import capture_ui


class OwnedCaptureTests(unittest.TestCase):
    def setUp(self):
        self.buffer = ctypes.create_string_buffer(16)
        self.user32 = mock.Mock()
        self.gdi32 = mock.Mock()
        self.user32.IsWindow.return_value = True

        def owner(hwnd, output):
            output._obj.value = os.getpid()
            return 7

        def rect(hwnd, output):
            output._obj.right, output._obj.bottom = 2, 2
            return True

        def dib(dc, info, usage, output, section, offset):
            self.assertEqual((info._obj.header.width, info._obj.header.height), (2, -2))
            output._obj.value = ctypes.addressof(self.buffer)
            return 202

        def render(hwnd, dc, flags):
            self.assertEqual((hwnd, dc, flags), (404, 101, 1))
            ctypes.memmove(self.buffer, b"\x01\x02\x03\x00" * 4, 16)
            return True

        self.user32.GetWindowThreadProcessId.side_effect = owner
        self.user32.GetClientRect.side_effect = rect
        self.user32.PrintWindow.side_effect = render
        self.gdi32.CreateCompatibleDC.return_value = 101
        self.gdi32.CreateDIBSection.side_effect = dib
        self.gdi32.SelectObject.return_value = 303
        self.gdi32.GdiFlush.return_value = True
        patch = mock.patch.object(capture_ui, "_capture_api", return_value=(self.user32, self.gdi32))
        patch.start()
        self.addCleanup(patch.stop)

    def _assert_released(self):
        self.gdi32.SelectObject.assert_any_call(101, 303)
        self.gdi32.DeleteObject.assert_called_once_with(202)
        self.gdi32.DeleteDC.assert_called_once_with(101)

    def test_owned_client_is_painted_into_an_independent_initialized_bitmap(self):
        result = capture_ui._capture_owned_client(404)
        self.assertEqual(result.size, (2, 2))
        self.assertEqual(result.getpixel((0, 0)), (3, 2, 1))
        self.gdi32.CreateCompatibleDC.assert_called_once_with(None)
        self.user32.PrintWindow.assert_called_once_with(404, 101, 1)
        self._assert_released()

    def test_invalid_handles_are_rejected_before_allocation_or_drawing(self):
        for handle in (None, 0, -1):
            with self.subTest(handle=handle), self.assertRaisesRegex(RuntimeError, "invalid window"):
                capture_ui._capture_owned_client(handle)
        self.gdi32.CreateCompatibleDC.assert_not_called()
        self.user32.PrintWindow.assert_not_called()

    def test_non_window_handle_is_rejected(self):
        self.user32.IsWindow.return_value = False
        with self.assertRaisesRegex(RuntimeError, "invalid window"):
            capture_ui._capture_owned_client(404)
        self.user32.PrintWindow.assert_not_called()

    def test_foreign_process_window_is_rejected_before_drawing(self):
        def foreign(hwnd, output):
            output._obj.value = os.getpid() + 1
            return 7

        self.user32.GetWindowThreadProcessId.side_effect = foreign
        with self.assertRaisesRegex(RuntimeError, "not owned"):
            capture_ui._capture_owned_client(404)
        self.gdi32.CreateCompatibleDC.assert_not_called()
        self.user32.PrintWindow.assert_not_called()

    def test_window_ownership_is_rechecked_before_publishing_pixels(self):
        calls = []

        def owner(hwnd, output):
            output._obj.value = os.getpid() + int(bool(calls))
            calls.append(hwnd)
            return 7

        self.user32.GetWindowThreadProcessId.side_effect = owner
        with self.assertRaisesRegex(RuntimeError, "not owned"):
            capture_ui._capture_owned_client(404)
        self._assert_released()

    def test_refused_print_is_a_hard_failure_and_releases_resources(self):
        self.user32.PrintWindow.side_effect = None
        self.user32.PrintWindow.return_value = False
        with self.assertRaisesRegex(RuntimeError, "refused PrintWindow"):
            capture_ui._capture_owned_client(404)
        self._assert_released()

    def test_success_without_any_paint_is_rejected(self):
        self.user32.PrintWindow.side_effect = None
        self.user32.PrintWindow.return_value = True
        with self.assertRaisesRegex(RuntimeError, "did not paint"):
            capture_ui._capture_owned_client(404)
        self._assert_released()

    def test_drawing_flush_failure_releases_resources(self):
        self.gdi32.GdiFlush.return_value = False
        with self.assertRaisesRegex(RuntimeError, "did not complete"):
            capture_ui._capture_owned_client(404)
        self._assert_released()

    def test_bitmap_allocation_failure_releases_memory_dc(self):
        self.gdi32.CreateDIBSection.side_effect = None
        self.gdi32.CreateDIBSection.return_value = None
        with self.assertRaisesRegex(RuntimeError, "allocate capture bitmap"):
            capture_ui._capture_owned_client(404)
        self.gdi32.DeleteDC.assert_called_once_with(101)
        self.user32.PrintWindow.assert_not_called()

    def test_bitmap_selection_failure_releases_both_allocations(self):
        self.gdi32.SelectObject.return_value = None
        with self.assertRaisesRegex(RuntimeError, "select capture bitmap"):
            capture_ui._capture_owned_client(404)
        self.gdi32.DeleteObject.assert_called_once_with(202)
        self.gdi32.DeleteDC.assert_called_once_with(101)
        self.user32.PrintWindow.assert_not_called()

    def test_capture_path_contains_no_screen_or_window_dc_copy(self):
        tree = ast.parse(Path(capture_ui.__file__).read_text(encoding="utf-8"))
        called = {node.func.attr for node in ast.walk(tree)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
        self.assertFalse({"GetDC", "GetWindowDC", "BitBlt", "grab"}.intersection(called))

    def test_failed_child_render_does_not_write_a_partially_valid_capture(self):
        from tkinter import Entry

        app = mock.Mock()
        app.winfo_viewable.return_value = True
        app.winfo_id.return_value = 404
        app.wm_frame.return_value = "0x194"
        app.tk.dooneevent.return_value = 0
        entry = Entry.__new__(Entry)
        entry.winfo_viewable = lambda: True
        entry.winfo_toplevel = lambda: app
        entry.winfo_id = lambda: 505
        entry.winfo_children = lambda: []
        entry.update_idletasks = lambda: None
        app.winfo_children.return_value = [entry]
        with tempfile.TemporaryDirectory() as temp, \
             mock.patch.object(capture_ui, "_redraw_owned_client"), \
             mock.patch.object(capture_ui, "_capture_owned_client", side_effect=[
                 Image.new("RGB", (2, 2)), RuntimeError("child not owned")]) as capture:
            path = Path(temp) / "rejected.png"
            with self.assertRaisesRegex(RuntimeError, "child not owned"):
                capture_ui._grab(app, path)
            self.assertFalse(path.exists())
            self.assertEqual(capture.call_args_list, [mock.call(404, flags=3), mock.call(505, flags=3)])

    def test_black_unrendered_window_is_rejected(self):
        from styles import STYLES

        with self.assertRaisesRegex(RuntimeError, "themed window surfaces"):
            capture_ui._require_theme_render(Image.new("RGB", (20, 20)), STYLES["System"])
        capture_ui._require_theme_render(Image.new("RGB", (20, 20), STYLES["System"].card), STYLES["System"])

    def test_text_widget_requires_its_real_background_and_nonempty_text_ink(self):
        widget = mock.Mock()
        widget.cget.side_effect = lambda role: role
        widget.winfo_rgb.side_effect = lambda role: {"bg": (2570, 5140, 7710),
                                                    "fg": (65535, 65535, 65535)}[role]
        with self.assertRaisesRegex(RuntimeError, "background"):
            capture_ui._require_widget_render(Image.new("RGB", (20, 20)), widget, "60")
        rendered = Image.new("RGB", (20, 20), (10, 20, 30))
        with self.assertRaisesRegex(RuntimeError, "content"):
            capture_ui._require_widget_render(rendered, widget, "60")
        capture_ui._require_widget_render(rendered, widget, "")
        for x in range(3):
            rendered.putpixel((x, 0), (255, 255, 255))
        capture_ui._require_widget_render(rendered, widget, "60")

    def test_native_redraw_validates_ownership_and_never_uses_a_copy_dc(self):
        capture_ui._redraw_owned_client(404)
        self.user32.RedrawWindow.assert_called_once_with(404, None, None, 0x0185)
        self.gdi32.CreateCompatibleDC.assert_not_called()

    def test_foreign_native_redraw_is_rejected(self):
        def foreign(hwnd, output):
            output._obj.value = os.getpid() + 1
            return 7

        self.user32.GetWindowThreadProcessId.side_effect = foreign
        with self.assertRaisesRegex(RuntimeError, "not owned"):
            capture_ui._redraw_owned_client(404)
        self.user32.RedrawWindow.assert_not_called()


class CaptureRetryTests(unittest.TestCase):
    def _capture(self, failures, *, frames=1, stall_after_first=False):
        import application

        instances = []

        class App:
            def __init__(self):
                instances.append(self)
                self.events, self.delays, self.errors = [], [], []
                self.now = self.sequence = 0
                self.stopped = False
                self._motion = SimpleNamespace(finish_all=lambda: None, clock=lambda: 0)
                self.sample_times = []

            def _setup_tray(self):
                return False

            def geometry(self, value):
                pass

            def deiconify(self):
                pass

            def winfo_ismapped(self):
                return True

            def winfo_children(self):
                return []

            def _stop_monitor(self, **kwargs):
                pass

            def after(self, delay, callback):
                self.sequence += 1
                self.delays.append(delay)
                if stall_after_first and delay == 50:
                    return
                heapq.heappush(self.events, (self.now + delay, self.sequence, callback))

            def after_idle(self, callback):
                self.after(0, callback)

            def mainloop(self):
                while self.events and not self.stopped:
                    self.now, _, callback = heapq.heappop(self.events)
                    try:
                        callback()
                    except Exception as exc:
                        # Tk reports callback exceptions after shutdown requests.
                        self.errors.append(exc)

            def quit(self):
                self.stopped = True

            def destroy(self):
                pass

        effects = iter(failures)

        def grab_frame(app, path, **kwargs):
            app.sample_times.append(app._motion.clock())
            effect = next(effects)
            if isinstance(effect, Exception):
                raise effect
            Image.new("RGB", (2, 2), (app.now % 255, 40, 90)).save(path)

        output = io.StringIO()
        with tempfile.TemporaryDirectory() as temp, \
             mock.patch.object(application, "App", App), \
             mock.patch.object(capture_ui, "_grab", side_effect=grab_frame) as grab, \
             redirect_stdout(output), redirect_stderr(io.StringIO()):
            args = SimpleNamespace(theme="System", animations=False, state="normal", size=None,
                                   output=str(Path(temp) / "sample.png"), frames=frames,
                                   page="power", dialog=None)
            result = capture_ui._capture(args)
            instances[0].output = output.getvalue()
            instances[0].files = [path.name for path in Path(temp).iterdir()]
            if result == 0 and frames > 1:
                with Image.open(Path(temp) / "sample.gif") as gif:
                    self.assertEqual(gif.n_frames, frames)
        return result, grab.call_count, instances[0]

    def test_single_frame_retries_only_render_not_ready_twice(self):
        result, calls, app = self._capture([
            capture_ui.RenderNotReady("background"), capture_ui.RenderNotReady("content"), None])
        self.assertEqual((result, calls), (0, 3))
        self.assertEqual(app.delays.count(100), 2)
        self.assertEqual(app.errors, [])

    def test_unpainted_content_still_fails_after_two_retries(self):
        result, calls, app = self._capture([capture_ui.RenderNotReady("content")] * 3)
        self.assertEqual((result, calls), (1, 3))
        self.assertEqual(app.delays.count(100), 2)
        self.assertIsInstance(app.errors[0], capture_ui.RenderNotReady)

    def test_invalid_or_foreign_window_failure_is_not_retried(self):
        result, calls, app = self._capture([RuntimeError("window not owned by this process")])
        self.assertEqual((result, calls), (1, 1))
        self.assertNotIn(100, app.delays)

    def test_native_print_failure_is_not_retried(self):
        result, calls, app = self._capture([RuntimeError("PrintWindow refused")])
        self.assertEqual((result, calls), (1, 1))
        self.assertNotIn(100, app.delays)

    def test_multi_frame_can_wait_for_readiness_only_before_the_first_sample(self):
        result, calls, app = self._capture([capture_ui.RenderNotReady("content"), None, None], frames=2)
        self.assertEqual((result, calls), (0, 3))
        self.assertEqual(app.delays.count(100), 1)
        self.assertEqual(app.delays.count(50), 1)
        self.assertIn(16, app.delays)
        self.assertIn("sample.gif", app.files)
        self.assertEqual(app.sample_times, [0, 0, .05])

    def test_later_frame_failure_is_not_retried_or_reported_as_success(self):
        result, calls, app = self._capture([None, capture_ui.RenderNotReady("content")], frames=3)
        self.assertEqual((result, calls), (1, 2))
        self.assertNotIn(100, app.delays)
        self.assertNotIn("saved", app.output)
        self.assertNotIn("sample.gif", app.files)

    def test_timeout_after_one_frame_is_not_reported_as_success(self):
        result, calls, app = self._capture([None], frames=3, stall_after_first=True)
        self.assertEqual((result, calls), (1, 1))
        self.assertNotIn("saved", app.output)
        self.assertNotIn("sample.gif", app.files)

    def test_gif_write_failure_is_not_reported_as_success(self):
        with mock.patch.object(capture_ui, "_save_animation", side_effect=OSError("disk full")):
            result, calls, app = self._capture([None, None], frames=2)
        self.assertEqual((result, calls), (1, 2))
        self.assertNotIn("saved", app.output)
        self.assertNotIn("sample.gif", app.files)

    def test_gif_write_failure_closes_input_images_and_removes_temporary_output(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = [Path(temp) / f"frame-{n}.png" for n in range(2)]
            for path in paths:
                Image.new("RGB", (2, 2)).save(path)
            original_open, opened = Image.open, []

            def open_frame(path):
                frame = original_open(path)
                opened.append(frame)
                return frame

            with mock.patch.object(Image, "open", side_effect=open_frame), \
                 mock.patch.object(Image.Image, "save", autospec=True, side_effect=OSError("disk full")), \
                 self.assertRaisesRegex(OSError, "disk full"):
                capture_ui._save_animation(paths, Path(temp) / "sample.gif")
            self.assertTrue(all(frame.fp is None for frame in opened))
            self.assertEqual(sorted(Path(temp).iterdir()), paths)

    def test_opening_a_later_frame_failure_closes_earlier_frames(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "first.png"
            Image.new("RGB", (2, 2)).save(path)
            first = Image.open(path)
            with mock.patch.object(Image, "open", side_effect=[first, OSError("missing frame")]), \
                 self.assertRaisesRegex(OSError, "missing frame"):
                capture_ui._save_animation([path, Path(temp) / "missing.png"], Path(temp) / "sample.gif")
            self.assertIsNone(first.fp)
            self.assertEqual(list(Path(temp).iterdir()), [path])


class CapturePaintSynchronizationTests(unittest.TestCase):
    def test_paint_barrier_drains_window_and_idle_events_but_not_timers(self):
        window = mock.Mock()
        window.tk.dooneevent.side_effect = [1, 1, 0]
        capture_ui._drain_paint_events(window)
        flags = _tkinter.WINDOW_EVENTS | _tkinter.IDLE_EVENTS | _tkinter.DONT_WAIT
        self.assertEqual(window.tk.dooneevent.call_args_list, [mock.call(flags)] * 3)
        self.assertEqual(flags & (_tkinter.TIMER_EVENTS | _tkinter.FILE_EVENTS), 0)

    def test_unsettled_paint_queue_fails_with_a_finite_event_budget(self):
        window = mock.Mock()
        window.tk.dooneevent.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "paint events did not settle"):
            capture_ui._drain_paint_events(window)
        self.assertEqual(window.tk.dooneevent.call_count, 4096)

    def test_layout_then_native_redraw_then_expose_paint_precedes_capture(self):
        from styles import STYLES

        app = mock.Mock()
        app.winfo_viewable.return_value = True
        app.wm_frame.return_value = "0x194"
        app.winfo_children.return_value = []
        app._style = STYLES["System"]
        stages = []
        app.tk.dooneevent.side_effect = lambda flags: (stages.append("paint-drain"), 0)[1]
        with tempfile.TemporaryDirectory() as temp, \
             mock.patch.object(capture_ui, "_redraw_owned_client", side_effect=lambda hwnd: stages.append("redraw")), \
             mock.patch.object(capture_ui, "_capture_owned_client", side_effect=lambda *a, **k: (
                 stages.append("capture"), Image.new("RGB", (2, 2), app._style.card))[1]):
            capture_ui._grab(app, Path(temp) / "sample.png")
        self.assertEqual(stages, ["paint-drain", "redraw", "paint-drain", "capture"])
        app.update.assert_not_called()


class TreeviewPaintValidationTests(unittest.TestCase):
    def setUp(self):
        from PIL import ImageColor

        self.widget, self.window = mock.Mock(), mock.Mock()
        self.window.winfo_rootx.return_value = self.window.winfo_rooty.return_value = 0
        self.widget.winfo_rootx.return_value = self.widget.winfo_rooty.return_value = 10
        self.widget.winfo_width.return_value, self.widget.winfo_height.return_value = 100, 60
        self.widget.cget.side_effect = lambda option: {"style": "Startup.Treeview", "show": ("headings",)}[option]
        self.widget.winfo_rgb.side_effect = lambda color: tuple(value * 257 for value in ImageColor.getrgb(color))
        self.widget.identify_region.side_effect = lambda x, y: "heading" if y < 20 else "cell"
        self.widget.selection.return_value = ()
        self.widget.get_children.return_value = ("a", "b")
        self.widget.bbox.side_effect = lambda item: {"a": (0, 20, 100, 20), "b": (0, 40, 100, 20)}[item]
        self.widget.item.side_effect = lambda item, option: (f"row {item}",)
        style = mock.Mock()
        style.lookup.side_effect = lambda name, option, state=(): (
            "#aabbcc" if name.endswith("Heading") else "#ffffff" if state else "#eeeeee")
        patch = mock.patch("tkinter.ttk.Style", return_value=style)
        patch.start()
        self.addCleanup(patch.stop)
        self.image = Image.new("RGB", (120, 80), (10, 20, 30))
        self.addCleanup(self.image.close)

    def _ink(self, y, color):
        for x in range(15, 18):
            self.image.putpixel((x, y), color)

    def _header(self):
        self._ink(15, (170, 187, 204))

    def _validate(self):
        capture_ui._require_treeview_render(self.image, self.widget, self.window)

    def test_missing_header_is_render_not_ready_even_with_row_pixels(self):
        self._ink(35, (238, 238, 238))
        self._ink(55, (238, 238, 238))
        with self.assertRaisesRegex(capture_ui.RenderNotReady, "headings"):
            self._validate()

    def test_missing_complete_visible_row_is_render_not_ready(self):
        self._header()
        self._ink(35, (238, 238, 238))
        with self.assertRaisesRegex(capture_ui.RenderNotReady, "row content"):
            self._validate()

    def test_painted_header_and_all_visible_rows_are_accepted(self):
        self._header()
        self._ink(35, (238, 238, 238))
        self._ink(55, (238, 238, 238))
        self._validate()

    def test_empty_list_needs_its_header_but_not_imaginary_rows(self):
        self.widget.get_children.return_value = ()
        self._header()
        self._validate()

    def test_partially_clipped_last_row_does_not_require_invisible_text(self):
        self.widget.bbox.side_effect = lambda item: {"a": (0, 20, 100, 20), "b": (0, 55, 100, 20)}[item]
        self._header()
        self._ink(35, (238, 238, 238))
        self._validate()

    def test_selected_row_uses_its_actual_style_foreground(self):
        self.widget.selection.return_value = ("a",)
        self._header()
        self._ink(35, (255, 255, 255))
        self._ink(55, (238, 238, 238))
        self._validate()

    def test_startup_page_cannot_skip_an_unmapped_required_table(self):
        app = mock.Mock()
        app.winfo_viewable.return_value = True
        app.wm_frame.return_value = "0x194"
        app.tk.dooneevent.return_value = 0
        app._page = "startup"
        app._startup_table.winfo_viewable.return_value = False
        with tempfile.TemporaryDirectory() as temp, \
             mock.patch.object(capture_ui, "_redraw_owned_client") as redraw, \
             mock.patch.object(capture_ui, "_capture_owned_client") as capture:
            path = Path(temp) / "not-ready.png"
            with self.assertRaisesRegex(capture_ui.RenderNotReady, "has not mapped"):
                capture_ui._grab(app, path)
            self.assertFalse(path.exists())
            redraw.assert_not_called()
            capture.assert_not_called()


@unittest.skipUnless(sys.platform == "win32", "Native painting is a Windows-only capture path")
class CaptureRealPaintRegressionTests(unittest.TestCase):
    def setUp(self):
        from tests import test_gui_regressions as gui

        gui.setUpModule()
        self.fixture = gui.GuiRegressionTestCase(methodName="runTest")
        load = self.fixture._load_config
        self.fixture._load_config = lambda: dict(load(), style="Rem", ui_motion="on")
        try:
            self.fixture.setUp()
        except Exception:
            self.fixture.doCleanups()
            raise
        self.app = self.fixture.app

    def tearDown(self):
        self.fixture.tearDown()
        self.fixture.doCleanups()

    def test_moving_real_footer_keeps_single_line_text_and_settled_pixels(self):
        from PIL import ImageChops
        from startup_manager import StartupItem
        from tkinter import font as tkfont

        app = self.app
        rows = [StartupItem(f"测试条目{i}", rf"C:\Apps\sample{i}.exe", "registry") for i in range(5)]
        self.fixture.registry = {row.identity(): row for row in rows}
        app._refresh_startup_list(force=True)
        self.assertTrue(self.fixture._wait_for(lambda: len(app._startup_rows) == 5, 5))
        app._motion.finish_all()
        sample_time = 0.0
        app._motion.clock = lambda: sample_time
        app._show_page("startup")
        app._toggle_startup_add_form()
        app._startup_add_toggle._on_enter()
        widgets = [app._startup_count_label._label, app._startup_details_btn._text_label]
        frames, rectangles = [], []
        try:
            with tempfile.TemporaryDirectory() as temp:
                for index in range(6):
                    sample_time = (index + 1) * .05
                    if app._motion.timer_id is not None:
                        app.after_cancel(app._motion.timer_id)
                        app._motion.timer_id = None
                    app._motion._tick()
                    path = Path(temp) / f"frame-{index}.png"
                    capture_ui._grab(app, path)
                    with Image.open(path) as image:
                        frames.append(image.copy())
                    rectangles.append([
                        (widget.winfo_rootx() - app.winfo_rootx(), widget.winfo_rooty() - app.winfo_rooty(),
                         widget.winfo_width(), widget.winfo_height()) for widget in widgets])

            for column, widget in enumerate(widgets):
                positions = [row[column] for row in rectangles]
                self.assertNotEqual(rectangles[0][column][1], rectangles[2][column][1],
                                    "The regression must exercise a moving footer")
                left = min(x for x, y, w, h in positions)
                top = min(y for x, y, w, h in positions)
                right = max(x + w for x, y, w, h in positions)
                bottom = max(y + h for x, y, w, h in positions)
                foreground = tuple(value // 257 for value in widget.winfo_rgb(widget.cget("fg")))
                line_height = tkfont.Font(root=app, font=widget.cget("font")).metrics("linespace")
                for index, frame in enumerate(frames):
                    with self.subTest(role=widget.cget("text"), frame=index):
                        ink_rows = [y for y in range(top, bottom)
                                    if any(frame.getpixel((x, y)) == foreground for x in range(left, right))]
                        self.assertTrue(ink_rows, "Real footer text was not painted")
                        self.assertLessEqual(max(ink_rows) - min(ink_rows) + 1, line_height)
                settled = frames[2].crop((left, top, right, bottom))
                for index in range(3, 6):
                    self.assertEqual(rectangles[index][column], rectangles[2][column])
                    self.assertIsNone(ImageChops.difference(
                        settled, frames[index].crop((left, top, right, bottom))).getbbox())
        finally:
            for frame in frames:
                frame.close()


if __name__ == "__main__":
    unittest.main()
