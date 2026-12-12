"""PC System Auto Scripts: Windows desktop entry point and runtime probe."""
from __future__ import annotations

import logging
import sys

import customtkinter as ctk
import rem_theme
from application import App
from config_store import setup_logging
from windows_runtime import (_enable_dpi_awareness, _acquire_instance_mutex,
    _wake_existing_instance, _start_ipc_server, _stop_ipc_server,
    _release_instance_mutex)

log = logging.getLogger("pc_auto_scripts")


def main():
    if "--check-runtime" in sys.argv:
        # Validate the packaged runtime without creating a window or touching system settings.
        from tkinter import Tcl
        Tcl().eval("info patchlevel")
        rem_theme.draw_rem(32).load()
        return
    mode = _enable_dpi_awareness()
    setup_logging()
    log.info("starting: DPI awareness=%s", mode)
    ctk.set_appearance_mode("dark")
    if not _acquire_instance_mutex():
        _wake_existing_instance()
        sys.exit(0)

    ipc_ready = False
    try:
        app = App()
        ipc_ready = _start_ipc_server(app)
        if not ipc_ready:
            log.warning("IPC wake-up channel unavailable; single instance still enforced by mutex")
        app.mainloop()
    finally:
        _stop_ipc_server()
        _release_instance_mutex()


if __name__ == "__main__":
    main()
