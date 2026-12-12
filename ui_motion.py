"""Short, interruptible Tk transitions; no work is scheduled while idle."""
from __future__ import annotations

import ctypes
from time import monotonic
from tkinter import Frame as TkFrame

import customtkinter as ctk


def system_animations_enabled() -> bool:
    """Read (never change) Windows' client-area animation preference."""
    enabled = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    return bool(enabled.value)


def mix_color(start: str, end: str, progress: float) -> str:
    if progress == 0:
        return start
    if progress == 1:
        return end
    channels = [round(int(start[i:i + 2], 16) +
                      (int(end[i:i + 2], 16) - int(start[i:i + 2], 16)) * progress)
                for i in (1, 3, 5)]
    return "#" + "".join(f"{value:02x}" for value in channels)


class MotionScheduler:
    """One Tk timer for all active keyed tweens, measured by elapsed time."""
    def __init__(self, owner, enabled, *, clock=monotonic):
        self.owner = owner
        self.enabled = enabled
        self.clock = clock
        self._active = {}
        self.timer_id = None

    @property
    def active_count(self):
        return len(self._active)

    @property
    def active_keys(self):
        return tuple(self._active)

    def animate(self, key, duration_ms, update, finish=None):
        self.cancel(key)
        if not self.enabled():
            update(1)
            if finish:
                finish()
            return
        self._active[key] = (self.clock(), duration_ms / 1000, update, finish)
        update(0)
        self._schedule()

    def _schedule(self):
        if self._active and self.timer_id is None:
            self.timer_id = self.owner.after(16, self._tick)

    def _tick(self):
        self.timer_id = None
        now = self.clock()
        for key, tween in list(self._active.items()):
            if self._active.get(key) is not tween:
                continue
            start, duration, update, finish = tween
            fraction = min(1, (now - start) / duration)
            update(1 - (1 - fraction) ** 3)
            if fraction == 1 and self._active.get(key) is tween:
                del self._active[key]
                if finish:
                    finish()
        self._schedule()

    def cancel(self, key):
        self._active.pop(key, None)
        if not self._active and self.timer_id is not None:
            self.owner.after_cancel(self.timer_id)
            self.timer_id = None

    def finish(self, key):
        tween = self._active.get(key)
        self.cancel(key)
        if tween is not None:
            tween[2](1)
            if tween[3]:
                tween[3]()

    def finish_all(self):
        active = list(self._active.values())
        self._active.clear()
        if self.timer_id is not None:
            self.owner.after_cancel(self.timer_id)
            self.timer_id = None
        for _, _, update, finish in active:
            update(1)
            if finish:
                finish()


class MotionButton(ctk.CTkButton):
    """Keep CTk's drawing/click contract, replacing its jump and click timer."""
    def __init__(self, *args, motion, **kwargs):
        self._motion = motion
        self._hovered = False
        self._pressed = False
        self._display_color = None
        self._configuring = False
        self._keyboard_focus = False
        self._focus_color = None
        self._normal_fg_color = None
        self._disabled_fg_color = None
        super().__init__(*args, **kwargs)
        self._normal_fg_color = self._fg_color
        self._display_color = self._apply_appearance_mode(self._fg_color)
        self.bind("<ButtonRelease-1>", self._released)
        TkFrame.bind(self, "<Unmap>", self._unmapped, add="+")
        TkFrame.bind(self, "<Destroy>", lambda event: self._motion.cancel(self)
                     if event.widget is self else None, add="+")

    # CTkButton normally focuses its label, but this app's keyboard bindings and
    # takefocus live on the outer frame.
    def focus_set(self):
        return TkFrame.focus_set(self)

    def focus_force(self):
        return TkFrame.focus_force(self)

    def focus(self):
        return self.focus_set()

    def _paint(self, color):
        self._display_color = color
        self._canvas.itemconfig("inner_parts", outline=color, fill=color)
        if self._text_label is not None:
            self._text_label.configure(bg=color)
        if self._image_label is not None:
            self._image_label.configure(bg=color)

    def _draw(self, no_color_updates=False):
        super()._draw(no_color_updates)
        if self._display_color is not None and not self._configuring:
            self._paint(self._display_color)
        self._draw_keyboard_focus()

    def set_keyboard_focus(self, focused, color=None):
        self._keyboard_focus = focused
        if color is not None:
            self._focus_color = color
        self._draw_keyboard_focus()

    def _draw_keyboard_focus(self):
        self._canvas.delete("keyboard_focus")
        if self._keyboard_focus and self._focus_color:
            inset = self._apply_widget_scaling(3)
            self._canvas.create_rectangle(
                inset, inset,
                self._apply_widget_scaling(self._current_width) - inset,
                self._apply_widget_scaling(self._current_height) - inset,
                outline=self._focus_color, width=max(1, self._apply_widget_scaling(1)),
                dash=(2, 2), tags="keyboard_focus")

    def _target_color(self):
        if self._state == "disabled":
            return self._fg_color
        if self._pressed:
            return mix_color(self._hover_color, self._text_color, .16)
        return self._hover_color if self._hovered else self._fg_color

    def _unmapped(self, event):
        if event.widget is self:
            self._motion.cancel(self)
            self._hovered = self._pressed = False
            self._paint(self._target_color())

    def _transition(self, duration=120):
        start = self._display_color
        end = self._target_color()
        if start == end or self._state == "disabled":
            self._motion.cancel(self)
            self._paint(end)
            return
        self._motion.animate(self, duration, lambda t: self._paint(mix_color(start, end, t)))

    def configure(self, require_redraw=False, **kwargs):
        if "disabled_fg_color" in kwargs:
            self._disabled_fg_color = kwargs.pop("disabled_fg_color")
        if "fg_color" in kwargs:
            self._normal_fg_color = kwargs["fg_color"]
        state = kwargs.get("state", self._state)
        if state == "disabled" and self._disabled_fg_color is not None:
            kwargs["fg_color"] = self._disabled_fg_color
        elif kwargs.get("state") == "normal" and self._normal_fg_color is not None:
            kwargs["fg_color"] = self._normal_fg_color
        self._configuring = True
        super().configure(require_redraw=require_redraw, **kwargs)
        self._configuring = False
        if self._display_color is not None:
            if any(key in kwargs for key in ("fg_color", "hover_color", "state", "text_color")):
                self._motion.cancel(self)
                self._display_color = self._target_color()
            self._paint(self._display_color)

    def _on_enter(self, event=None):
        self._hovered = True
        if self._state != "disabled":
            self._transition()

    def _on_leave(self, event=None):
        self._hovered = False
        self._pressed = False
        self._transition()

    def _clicked(self, event=None):
        if self._state != "disabled":
            self._pressed = True
            self._transition(80)
            if self._command is not None:
                self._command()

    def _released(self, event=None):
        self._pressed = False
        self._transition(100)
