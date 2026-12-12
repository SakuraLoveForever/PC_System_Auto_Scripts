"""Windows tray registration, menus and multi-resolution icon rendering."""
from __future__ import annotations

import ctypes
import io
import logging
import threading
from PIL import Image, ImageDraw
import rem_theme
from view_models import unique_plan_labels

log = logging.getLogger("pc_auto_scripts")

def _create_icon_image(size: int = 64, color: str = "#5e6ad2") -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    margin = 4
    draw.rounded_rectangle([margin, margin, size - margin, size - margin], radius=12, fill=color)
    cx, cy = size // 2, size // 2
    pts = [(cx + 8, cy - 16), (cx - 4, cy - 2), (cx + 2, cy - 2),
           (cx - 8, cy + 16), (cx + 4, cy + 2), (cx - 2, cy + 2)]
    draw.polygon(pts, fill="white")
    return img


TRAY_ICON_SIZES = [(16, 16), (32, 32), (48, 48), (256, 256)]



def _create_tray_icon(color_hex: str = "#5e6ad2", art: Image.Image | None = None):
    """Multi-resolution tray icon, built in memory.

    pystray serialises icon.icon to a temp file on every change, so the source
    must stay a PIL image; sharing app_icon.ico made a stale read invisible.
    """
    img = art.resize((256, 256), Image.LANCZOS) if art else _create_icon_image(256, color_hex)
    buf = io.BytesIO()
    img.save(buf, format="ICO", sizes=TRAY_ICON_SIZES)
    buf.seek(0)
    out = Image.open(buf)
    out.load()
    return out



class TrayController:
    def _setup_tray(self) -> bool:
        if self._tray_thread is not None and self._tray_thread.is_alive():
            return self._tray_icon is not None and self._tray_icon.registered
        self._tray_icon = None
        ready = threading.Event()
        decided = threading.Event()
        accepted = False
        try:
            from pystray._win32 import Icon, win32

            class TrayIcon(Icon):
                # pystray 0.19.5 discards the native result and uses uID=0.
                registered = False
                _icon_handle = None  # The backend destructor also runs after constructor failure.
                _menu_handle = None  # Message-loop cleanup can run before the menu is built.

                def _message(self, code, flags, **data):
                    ok = win32.Shell_NotifyIcon(code, win32.NOTIFYICONDATAW(
                        cbSize=ctypes.sizeof(win32.NOTIFYICONDATAW),
                        hWnd=self._hwnd, uID=0, uFlags=flags, **data))
                    if code == win32.NIM_ADD:
                        self.registered = bool(ok)
                        if not ok:
                            log.warning("tray registration rejected by Windows (Shell_NotifyIconW NIM_ADD)")

                def _mark_ready(self):
                    try:
                        if not decided.is_set():
                            self.update_menu()
                            self.visible = True
                    except Exception:
                        log.exception("tray registration failed")
                    finally:
                        ready.set()
                    decided.wait()
                    if not accepted:
                        win32.PostQuitMessage(0)

                def stop(self):
                    self._stop()

            image = self._tray_icon_image()
            menu = self._tray_menu()
            icon = None

            def run_tray():
                nonlocal icon
                try:
                    icon = TrayIcon("pc_auto_scripts_rem", image, "PC 系统自动脚本", menu=menu)
                    # Register on the Windows event loop thread. Icon.run starts
                    # a second setup thread that can be stranded before readiness.
                    icon._run()
                except Exception:
                    log.exception("tray backend failed")
                    if icon is not None and not ready.is_set():
                        # The backend's message loop has not taken ownership yet.
                        for hwnd in (icon._hwnd, icon._menu_hwnd):
                            if hwnd:
                                icon._HWND_TO_ICON.pop(hwnd, None)
                                win32.DestroyWindow(hwnd)
                        icon._unregister_class(icon._atom)
                finally:
                    ready.set()
                    if icon is not None:
                        icon._release_icon()

            self._tray_thread = threading.Thread(target=run_tray, daemon=True)
            self._tray_thread.start()
            if not ready.wait(timeout=1.0):
                log.warning("timed out waiting for Windows tray registration")
            elif icon is not None and icon.registered:
                self._tray_icon = icon
                accepted = True
            return accepted
        except Exception:
            log.exception("tray setup failed")
            return False
        finally:
            decided.set()


    def _tray_switch_plan(self, guid: str):
        """Tray plan handlers carry the GUID, so same-named plans stay distinct."""
        def _handle(icon, item):
            try:
                self._post_ui(lambda: self._do_switch_plan(guid))
            except Exception:
                log.debug("dropping tray action after window close")
        return _handle


    def _rebuild_tray_menu(self, plans=None):
        """Rebuild the tray menu to reflect current power plan state."""
        if self._tray_icon is not None:
            try:
                self._tray_icon.menu = self._tray_menu(plans)
            except Exception:
                log.exception("tray menu rebuild failed")


    def _tray_menu(self, plans=None):
        import pystray

        def on_show(icon, item):
            self._post_ui(self.deiconify)

        def on_exit(icon, item):
            self._post_ui(self._force_quit)

        if plans is None:
            plans = self._power_plans_cache
        plan_items = []
        labels = unique_plan_labels(plans, mark_active=True)
        for plan in plans:
            plan_items.append(
                pystray.MenuItem(labels[plan.guid], self._tray_switch_plan(plan.guid)))
        if not plan_items:
            plan_items.append(
                pystray.MenuItem(self._i18n.t("power.unable_detect"),
                                 lambda: None, enabled=False))

        return pystray.Menu(
            pystray.MenuItem(self._i18n.t("tray.show"), on_show, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self._i18n.t("power.title"),
                             pystray.Menu(*plan_items)),
            pystray.MenuItem(self._i18n.t("tray.check"),
                             lambda: self._post_ui(self._check_now)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self._i18n.t("tray.exit"), on_exit),
        )


    def _tray_icon_image(self):
        """Tray icon: Rem's face when the art theme is on, otherwise the plain bolt."""
        if not self._art_active():
            return _create_tray_icon(self._style.accent)
        art = rem_theme.rem_avatar(256, self._theme_palette(), self._style.char_ring)
        return _create_tray_icon(self._style.accent, art)


    def _update_tray_icon_color(self):
        if self._tray_icon is not None:
            try:
                self._tray_icon.icon = self._tray_icon_image()
            except Exception:
                log.debug("tray icon color update failed")


    def _tray_notify(self, title: str, message: str):
        """Show a balloon notification via the tray icon — non-intrusive, auto-dismiss."""
        if self._tray_icon is not None:
            try:
                self._tray_icon.notify(message, title)
            except Exception:
                pass
