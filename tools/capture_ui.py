"""Dev-only visual check: capture a real Tk window on a private desktop.

Usage:
    python tools/capture_ui.py [output.png] [--page power|startup|settings]
    python tools/capture_ui.py [output.png] [--dialog setup|confirm|target]

Uses sample power plans and startup entries, so captures never include user data
or start a monitor or tray icon. The interactive Windows desktop stays put.
"""

from __future__ import annotations

import argparse
import _tkinter
import ctypes
from ctypes import wintypes
import logging
import os
import sys
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

import customtkinter as ctk

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))


class RenderNotReady(RuntimeError):
    """An owned window printed, but its themed/native content is not ready."""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", nargs="?", default=str(PROJECT / "shot" / "ui.png"))
    parser.add_argument("--dialog", choices=["setup", "confirm", "target"], default=None)
    parser.add_argument("--page", choices=["power", "startup", "settings"], default="power")
    parser.add_argument("--size", help="override the default full window size")
    parser.add_argument("--theme", choices=("System", "Rem"), default="System")
    parser.add_argument("--state", choices=("normal", "empty", "loading", "error", "disabled", "hover", "focus", "form"), default="normal")
    parser.add_argument("--animations", action="store_true", help="enable app-only motion; never changes Windows settings")
    parser.add_argument("--frames", type=int, default=1, help="capture PNG frames 50 ms apart (and a GIF) during page entry")
    args = parser.parse_args()

    from tests.isolated_desktop import enter_isolated_desktop

    enter_isolated_desktop()
    with tempfile.TemporaryDirectory(prefix="pc-auto-capture-") as temp:
        os.environ["PC_AUTO_SCRIPTS_DATA_DIR"] = temp
        try:
            return _capture(args)
        finally:
            logging.shutdown()


def _capture(args) -> int:
    import application as m
    import power_controller
    import startup_controller
    import app_dialogs
    from power_manager import PlanSnapshot, PowerPlan
    from startup_manager import StartupItem

    plans = PlanSnapshot(plans=[
        PowerPlan("381b4222-f694-41f0-9685-ff5bb260df2e", "平衡", is_active=True),
        PowerPlan("8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", "高性能", is_acceptable=True),
        PowerPlan("a1841308-3541-4fab-bc81-f71556f20b4a", "节能"),
    ])
    items = [
        StartupItem("系统自动助手", r'"C:\Apps\SystemAssistant.exe" --startup', "registry"),
        StartupItem("同步工具", r'"C:\Program Files\Sync\Sync.exe" --background', "registry"),
        StartupItem("音频控制台", r"C:\Program Files\Audio\AudioConsole.exe", "registry_hklm"),
        StartupItem("桌面便签", r"C:\Users\Demo\Startup\桌面便签.lnk", "startup_folder"),
        StartupItem("备份提醒", r"C:\ProgramData\Startup\备份提醒.lnk", "startup_folder_common"),
    ]
    if args.state == "empty":
        items = []
    cfg = dict(m.CONFIG_DEFAULTS, style=args.theme, ui_motion="on" if args.animations else "off", monitor_enabled=False, setup_completed=True,
               start_to_tray=False)
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    with mock.patch.object(m.App, "_setup_tray", return_value=False), \
         mock.patch.object(m, "load_config", return_value=cfg), \
         mock.patch.object(m, "save_config", return_value=(True, "")), \
         mock.patch.object(startup_controller, "get_registry_startup_command", return_value=None), \
         mock.patch.object(startup_controller, "list_backups", return_value=[]), \
         mock.patch.object(m, "system_animations_enabled", return_value=False), \
         mock.patch.object(power_controller, "get_power_snapshot", return_value=plans), \
         mock.patch.object(app_dialogs, "get_power_snapshot", return_value=plans), \
         mock.patch.object(startup_controller, "get_all_items", return_value=items):
        app = m.App()
        if args.size:
            app.geometry(f"{args.size}+60+60")
        else:
            app.geometry("+60+60")
        app.deiconify()
        captured = False
        frame_paths = []
        release = threading.Event()
        pending = None
        capture_retries = 0
        sample_time = 0.0

        def prepare():
            nonlocal pending, sample_time
            if not app.winfo_ismapped():
                app.deiconify()
                app.after(200, prepare)
                return
            if args.frames > 1:
                # Screenshot drawing can block longer than the tween itself.
                # Sample real widget poses at controlled times, not a busy host's
                # wall clock; readiness waits must not consume the animation.
                app._motion.finish_all()
                app._motion.clock = lambda: sample_time
            if args.page != "power":
                app._show_page(args.page)
            if args.state == "form":
                app._toggle_startup_add_form()
                app._startup_add_toggle._on_enter()
                if args.frames > 1:
                    # A zero-height form cannot paint its native entry clients.
                    sample_time = .05
            elif args.state == "error":
                app._show_check_result("操作失败：示例错误；完整详情仍可查看。" * 8, "error", persistent=True)
            elif args.state == "disabled":
                app._check_btn.configure(state="disabled")
            elif args.state == "hover":
                app._check_btn._on_enter()
            elif args.state == "focus":
                app._check_btn.focus_force()
            elif args.state == "loading":
                # Keep a mocked read pending, never block Tk or touch the OS.
                pending = mock.patch.object(startup_controller, "get_all_items", side_effect=lambda: (release.wait(20), items)[1])
                pending.start()
                app._refresh_startup_list(force=True)
            if args.frames > 1 and not args.dialog:
                # Let Tk map and paint native entries before sampling begins.
                app.after_idle(lambda: app.after(16, lambda: app.after_idle(step_capture)))
            else:
                app.after(250, step_dialog if args.dialog else step_capture)

        def step_capture():
            nonlocal captured, capture_retries, sample_time
            if args.dialog and _modal(app) is None:
                # On a busy host the timer can fire before Tk maps the dialog.
                app.after(100, step_capture)
                return
            try:
                destination = output if args.frames == 1 else output.with_name(f"{output.stem}-{len(frame_paths):02d}.png")
                _grab(app, destination, dialog=bool(args.dialog))
                frame_paths.append(destination)
                if len(frame_paths) < args.frames:
                    sample_time += .05
                    app.after(50, lambda: app.after_idle(step_capture))
                    return
                if args.frames > 1:
                    _save_animation(frame_paths, output.with_suffix(".gif"))
                captured = True
            except RenderNotReady:
                if not frame_paths and capture_retries < 2:
                    capture_retries += 1
                    app.after(100, lambda: app.after_idle(step_capture))
                    return
                shutdown()
                raise
            except Exception:
                shutdown()
                raise
            if args.dialog:
                _close_modal(app)
            else:
                shutdown()

        def step_dialog():
            app.after(400, step_capture)
            if args.dialog == "setup":
                app.cfg["setup_completed"] = False
                app._show_first_run_setup()
            elif args.dialog == "target":
                app._pick_target_from_setup(enable=False)
            else:
                app._ask_confirm(
                    "删除启动项？",
                    "将从系统中移除以下启动项：\n\n名称：demo\n来源：用户启动文件夹\n"
                    "命令/文件：\nC:\\Users\\me\\Startup\\demo.cmd\n\n"
                    "删除前会自动保存备份，可用「恢复」撤销。",
                    danger=True)
            # wait_window has returned: the modal is gone, safe to tear down.
            shutdown()

        def shutdown():
            release.set()
            app._closing = True
            app._stop_monitor(save=False)
            _close_modal(app)
            app.quit()

        app.after(1800, prepare)
        app.after(30000, shutdown)
        app.mainloop()
        app.destroy()
        if pending is not None:
            pending.stop()

    if not captured:
        print("Window capture failed", file=sys.stderr)
        return 1
    print(f"saved {output.with_suffix('.gif') if args.frames > 1 else output}")
    return 0


def _save_animation(paths, destination):
    """Publish a complete GIF only after all input frames and writes succeed."""
    from PIL import Image

    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".gif", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with ExitStack() as stack:
            frames = [stack.enter_context(Image.open(path)) for path in paths]
            frames[0].save(temporary, format="GIF", save_all=True, append_images=frames[1:],
                           duration=50, loop=0, disposal=2)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def _modal(app):
    for child in app.winfo_children():
        try:
            if isinstance(child, ctk.CTkToplevel) and child.winfo_viewable():
                return child
        except Exception:
            continue
    return None


def _close_modal(app) -> None:
    window = _modal(app)
    if window is None:
        return
    try:
        app._close_modal(window, None)
    except Exception:
        pass


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
        ("planes", wintypes.WORD), ("bit_count", wintypes.WORD),
        ("compression", wintypes.DWORD), ("image_size", wintypes.DWORD),
        ("x_pixels_per_meter", wintypes.LONG), ("y_pixels_per_meter", wintypes.LONG),
        ("colors_used", wintypes.DWORD), ("colors_important", wintypes.DWORD),
    ]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("header", _BitmapInfoHeader), ("colors", wintypes.DWORD * 1)]


def _capture_api():
    """Only window printing and independent memory surfaces; no screen DC."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    signatures = (
        (user32.IsWindow, [wintypes.HWND], wintypes.BOOL),
        (user32.GetWindowThreadProcessId, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
        (user32.GetClientRect, [wintypes.HWND, ctypes.POINTER(wintypes.RECT)], wintypes.BOOL),
        (user32.PrintWindow, [wintypes.HWND, wintypes.HDC, wintypes.UINT], wintypes.BOOL),
        (user32.RedrawWindow, [wintypes.HWND, ctypes.POINTER(wintypes.RECT),
                               wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
        (gdi32.CreateCompatibleDC, [wintypes.HDC], wintypes.HDC),
        (gdi32.CreateDIBSection, [wintypes.HDC, ctypes.POINTER(_BitmapInfo), wintypes.UINT,
                                ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD], wintypes.HANDLE),
        (gdi32.SelectObject, [wintypes.HDC, wintypes.HANDLE], wintypes.HANDLE),
        (gdi32.DeleteObject, [wintypes.HANDLE], wintypes.BOOL),
        (gdi32.DeleteDC, [wintypes.HDC], wintypes.BOOL),
        (gdi32.GdiFlush, [], wintypes.BOOL),
    )
    for function, arguments, result in signatures:
        function.argtypes = arguments
        function.restype = result
    return user32, gdi32


def _owned_client_size(user32, hwnd):
    if not isinstance(hwnd, int) or hwnd <= 0 or not user32.IsWindow(hwnd):
        raise RuntimeError("Capture refused: invalid window handle")
    owner = wintypes.DWORD()
    if not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) or owner.value != os.getpid():
        raise RuntimeError("Capture refused: window is not owned by this process")
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        raise RuntimeError("Capture refused: cannot query the owned window client")
    size = rect.right - rect.left, rect.bottom - rect.top
    if min(size) <= 0:
        raise RuntimeError("Capture refused: empty window client")
    return size


def _capture_owned_client(hwnd, *, flags=1):
    """Ask this process to paint into a fresh DIB; never read desktop pixels.

    ImageGrab(window=...) uses BitBlt on Windows and is unsafe on an inactive
    desktop. PrintWindow failure or an untouched surface is a hard error, not a
    reason to fall back to a screen/window DC.
    """
    from PIL import Image

    user32, gdi32 = _capture_api()
    width, height = _owned_client_size(user32, hwnd)
    dc = bitmap = previous = None
    try:
        dc = gdi32.CreateCompatibleDC(None)
        if not dc:
            raise RuntimeError("Cannot allocate capture memory DC")
        info = _BitmapInfo()
        info.header.size = ctypes.sizeof(_BitmapInfoHeader)
        info.header.width, info.header.height = width, -height
        info.header.planes, info.header.bit_count = 1, 32
        bits = ctypes.c_void_p()
        bitmap = gdi32.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        if not bitmap or not bits.value:
            raise RuntimeError("Cannot allocate capture bitmap")
        previous = gdi32.SelectObject(dc, bitmap)
        if not previous or previous == ctypes.c_void_p(-1).value:
            previous = None
            raise RuntimeError("Cannot select capture bitmap")
        byte_count = width * height * 4
        ctypes.memset(bits, 0xA5, byte_count)
        # Client-only owner painting; flags=3 also requests full window content.
        if not user32.PrintWindow(hwnd, dc, flags):
            raise RuntimeError("Owned window refused PrintWindow rendering")
        if not gdi32.GdiFlush():
            raise RuntimeError("Capture drawing did not complete")
        if _owned_client_size(user32, hwnd) != (width, height):
            raise RuntimeError("Owned window changed during capture")
        pixels = ctypes.string_at(bits, byte_count)
        if pixels == b"\xA5" * byte_count:
            raise RuntimeError("Owned window did not paint the capture surface")
        return Image.frombytes("RGB", (width, height), pixels, "raw", "BGRX")
    finally:
        if previous:
            gdi32.SelectObject(dc, previous)
        if dc:
            gdi32.DeleteDC(dc)
        if bitmap:
            gdi32.DeleteObject(bitmap)


def _redraw_owned_client(hwnd):
    user32, _ = _capture_api()
    _owned_client_size(user32, hwnd)
    # Invalidate/erase/update the owner's client and its children. This asks Tk
    # to discard stale native backing pixels; it does not read a window/screen DC.
    if not user32.RedrawWindow(hwnd, None, None, 0x0185):
        raise RuntimeError("Owned window refused native redraw")


def _drain_paint_events(window):
    """Finish layout/Expose painting without dispatching application timers.

    Tk's Windows WM_PAINT handler queues an X/Expose event. update_idletasks()
    alone cannot service that window event, leaving moved controls' old pixels.
    """
    flags = _tkinter.WINDOW_EVENTS | _tkinter.IDLE_EVENTS | _tkinter.DONT_WAIT
    for _ in range(4096):
        if not window.tk.dooneevent(flags):
            return
    raise RuntimeError("Capture refused: window paint events did not settle")


def _require_theme_render(image, style):
    from PIL import ImageColor

    backgrounds = {ImageColor.getrgb(getattr(style, role)) for role in ("canvas", "surface", "card")}
    colors = image.getcolors(image.width * image.height)
    painted = sum(count for count, color in colors if color in backgrounds)
    if painted < image.width * image.height // 4:
        raise RenderNotReady("Capture refused: themed window surfaces were not rendered")


def _require_widget_render(image, widget, content):
    def color(option):
        return tuple(value // 257 for value in widget.winfo_rgb(widget.cget(option)))

    background, foreground = color("bg"), color("fg")
    colors = image.getcolors(image.width * image.height)
    if sum(count for count, rgb in colors if rgb == background) < image.width * image.height // 4:
        raise RenderNotReady("Capture refused: native text widget background was not rendered")
    if content.strip() and sum(count for count, rgb in colors
                               if max(abs(a - b) for a, b in zip(rgb, foreground)) <= 48) < 3:
        raise RenderNotReady("Capture refused: native text widget content was not rendered")


def _require_treeview_render(image, widget, window):
    """Validate the composited table without painting over sibling empty states."""
    from tkinter import ttk

    style_name = widget.cget("style") or "Treeview"
    style = ttk.Style(widget)
    left = widget.winfo_rootx() - window.winfo_rootx()
    top = widget.winfo_rooty() - window.winfo_rooty()
    width, height = widget.winfo_width(), widget.winfo_height()

    def contains_text(box, foreground):
        x, y, w, h = box
        bounds = (max(0, left, left + x), max(0, top, top + y),
                  min(image.width, left + width, left + x + w),
                  min(image.height, top + height, top + y + h))
        if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
            return False
        color = tuple(value // 257 for value in widget.winfo_rgb(foreground))
        region = image.crop(bounds)
        colors = region.getcolors(region.width * region.height)
        return sum(count for count, rgb in colors if rgb == color) >= 3

    if "headings" in widget.cget("show"):
        heading_rows = []
        for y in range(height):
            if widget.identify_region(width // 2, y) in ("heading", "separator"):
                heading_rows.append(y)
            elif heading_rows:
                break
        if not heading_rows or not contains_text(
                (0, heading_rows[0], width, len(heading_rows)),
                style.lookup(f"{style_name}.Heading", "foreground")):
            raise RenderNotReady("Capture refused: table headings were not rendered")
    selected = set(widget.selection())
    for item in widget.get_children():
        box = widget.bbox(item)
        # A clipped row need not expose any text; complete visible rows do.
        if not box or box[1] < 0 or box[1] + box[3] > height:
            continue
        if not any(str(value).strip() for value in widget.item(item, "values")):
            continue
        state = ("selected",) if item in selected else ()
        if not contains_text(box, style.lookup(style_name, "foreground", state)):
            raise RenderNotReady("Capture refused: visible table row content was not rendered")


def _grab(app, output: Path, dialog: bool = False) -> None:
    from tkinter import Entry, Text, ttk

    window = _modal(app) if dialog else app
    if window is None or not window.winfo_viewable():
        raise RuntimeError("No mapped Tk window to capture")
    hwnd = int(window.wm_frame(), 0)
    _drain_paint_events(window)
    if not dialog and app._page == "startup" and not app._startup_table.winfo_viewable():
        raise RenderNotReady("Capture refused: startup table has not mapped")
    _redraw_owned_client(hwnd)
    _drain_paint_events(window)
    result = _capture_owned_client(hwnd, flags=3)
    widgets = list(window.winfo_children())
    while widgets:
        widget = widgets.pop()
        if not widget.winfo_viewable() or widget.winfo_toplevel() is not window:
            continue
        if isinstance(widget, (Entry, Text)):
            _redraw_owned_client(widget.winfo_id())
            _drain_paint_events(window)
            native = _capture_owned_client(widget.winfo_id(), flags=3)
            content = widget.get() if isinstance(widget, Entry) else widget.get("1.0", "end-1c")
            _require_widget_render(native, widget, content)
            result.paste(native,
                         (widget.winfo_rootx() - window.winfo_rootx(),
                          widget.winfo_rooty() - window.winfo_rooty()))
        elif isinstance(widget, ttk.Treeview):
            _require_treeview_render(result, widget, window)
        widgets.extend(widget.winfo_children())
    _require_theme_render(result, app._style)
    result.save(output)


if __name__ == "__main__":
    sys.exit(main())
