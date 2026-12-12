"""Windows DPI and per-session single-instance ownership/wake-up transport."""
from __future__ import annotations

import ctypes
import logging
import socket
import threading

log = logging.getLogger("pc_auto_scripts")

def _enable_dpi_awareness() -> str:
    """Make the process DPI-aware before Tk starts.

    Without this, Windows virtualizes coordinates for an unaware process while
    CustomTkinter still applies its own DPI scaling, so every widget is drawn at
    the wrong size, the window is inflated past the screen and large blank areas
    appear. Must run before the Tk root window is created.
    """
    try:
        # PER_MONITOR_AWARE_V2 = -4
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except (AttributeError, OSError):
        pass
    try:
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:   # PROCESS_PER_MONITOR_DPI_AWARE
            return "per-monitor"
    except (AttributeError, OSError):
        pass
    try:
        if ctypes.windll.user32.SetProcessDPIAware():
            return "system"
    except (AttributeError, OSError):
        pass
    return "none"


# ---------------------------------------------------------------------------
# Single-instance enforcement
#
# Ownership is an atomic per-session Windows named mutex taken before the GUI
# exists; the TCP socket is only the wake-up channel, so an unrelated service
# holding the port can never terminate this app or swallow a launch.
# ---------------------------------------------------------------------------
_SINGLE_INSTANCE_PORT = 53942
_INSTANCE_MUTEX_NAME = "Local\\PC_System_Auto_Scripts_SingleInstance"
_IPC_PROTOCOL = b"PCAS/1 show\n"
_ERROR_ALREADY_EXISTS = 183

_instance_mutex_handle = None
_ipc_server_socket = None


def _acquire_instance_mutex() -> bool:
    """True when this process owns the single-instance lock."""
    global _instance_mutex_handle
    if _instance_mutex_handle is not None:
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        handle = kernel32.CreateMutexW(None, True, _INSTANCE_MUTEX_NAME)
        if not handle:
            return False
        if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
            return False
        _instance_mutex_handle = handle
        return True
    except (AttributeError, OSError):
        # Non-Windows or API unavailable: fall back to the socket probe.
        return not _is_already_running()


def _release_instance_mutex() -> None:
    global _instance_mutex_handle
    handle = _instance_mutex_handle
    if handle is None:
        return
    _instance_mutex_handle = None
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.ReleaseMutex(ctypes.c_void_p(handle))
        kernel32.CloseHandle(ctypes.c_void_p(handle))
    except (AttributeError, OSError):
        pass


def _wake_existing_instance() -> bool:
    """Ask a running instance to show its window. True when it answered."""
    try:
        with socket.create_connection(("127.0.0.1", _SINGLE_INSTANCE_PORT), timeout=1.0) as sock:
            sock.settimeout(2.0)
            sock.sendall(_IPC_PROTOCOL)
            try:
                ack = sock.recv(64)
            except (socket.timeout, OSError):
                ack = b""
            return ack.startswith(b"PCAS/1 ok")
    except (OSError, TimeoutError):
        return False


def _is_already_running() -> bool:
    """Probe the IPC port. Only used when the named mutex is unavailable."""
    return _wake_existing_instance()


def _start_ipc_server(app) -> bool:
    """Listen for wake-up messages from other instance attempts."""
    global _ipc_server_socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", _SINGLE_INSTANCE_PORT))
        s.listen(2)
        s.settimeout(1.0)
    except OSError as exc:
        log.warning("IPC listen failed on port %s: %s", _SINGLE_INSTANCE_PORT, exc)
        s.close()
        return False
    _ipc_server_socket = s

    def _serve():
        while getattr(app, "_running", True):
            try:
                conn, _ = s.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(2.0)  # a silent client must not block wake-ups
                try:
                    data = conn.recv(128)
                except (socket.timeout, OSError):
                    data = b""
                if data.startswith(_IPC_PROTOCOL) or data.strip() == b"show":
                    try:
                        conn.sendall(b"PCAS/1 ok\n")
                    except OSError:
                        pass
                    app._post_ui(app._restore_from_ipc)
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
        try:
            s.close()
        except OSError:
            pass

    threading.Thread(target=_serve, name="IPC", daemon=True).start()
    return True


def _stop_ipc_server() -> None:
    global _ipc_server_socket
    s = _ipc_server_socket
    _ipc_server_socket = None
    if s is None:
        return
    try:
        s.close()
    except OSError:
        pass
