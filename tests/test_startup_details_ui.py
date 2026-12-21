"""Exercise the read-only startup details dialog without Windows adapters."""
from types import SimpleNamespace
import sys
import tkinter as tk
from tkinter import ttk
import unittest

import customtkinter as ctk

from desktop_ui.startup_page import StartupView


def setUpModule():
    if sys.platform == "win32":
        from tests.isolated_desktop import enter_isolated_desktop
        enter_isolated_desktop()


class DetailsHarness(StartupView):
    def __init__(self, root):
        self.root = root
        self._style = SimpleNamespace(card="#202020", text_primary="#ffffff", border="#424242")
        self.buttons = {}
        self.clipboard = ["previous clipboard content"]

    def _modal(self, *args, **kwargs):
        window = ctk.CTkToplevel(self.root)
        window.clipboard_clear = self.clipboard.clear
        window.clipboard_append = self.clipboard.append
        return window

    def _button(self, window, label, command, **kwargs):
        button = self.buttons[label] = ttk.Button(window, text=label, command=command)
        return button

    def _close_modal(self, window, _result):
        window.destroy()

    def _format_startup_source(self, _source):
        return "测试来源"

    def _focus_modal_control(self, _window, _control):
        pass

    def _flush_pending_wake(self):
        pass

    def wait_window(self, window):
        # Simulate the real button callback without leaving a blocking modal open.
        try:
            self.buttons["复制命令"].invoke()
            self.copied = "".join(self.clipboard)
            self.feedback = self.buttons["复制命令"].cget("text")
            self.dialog_stayed_open = bool(window.winfo_exists())
        finally:
            window.destroy()


class StartupDetailsUiTests(unittest.TestCase):
    def test_copy_button_copies_full_command_without_closing_details(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        harness = DetailsHarness(root)
        path = r'"C:\Program Files\示例\demo.exe" --flag="arg with spaces"'
        harness._show_startup_details(SimpleNamespace(name="示例", path=path, source="test"))
        self.assertEqual(harness.copied, path)
        self.assertEqual(harness.feedback, "已复制")
        self.assertTrue(harness.dialog_stayed_open)
