"""Repeatable real-Tk response workload on the inactive desktop, with mocked OS."""
import argparse
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    parser.add_argument("--action-interval-ms", type=int, default=45,
                        help="pause between actions: 45 for stress, 300 for routine interaction")
    parser.add_argument("--baseline", action="store_true", help="load read-only git baseline 2c1977c without changing checkout")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pc-motion-") as temp:
        os.environ["PC_AUTO_SCRIPTS_DATA_DIR"] = temp
        from tests import test_gui_regressions as gui
        gui.setUpModule()
        if args.baseline:
            import subprocess
            import types
            module = types.ModuleType("motion_baseline")
            module.__file__ = str(Path(__file__).resolve().parents[1] / "main.py")
            source = subprocess.check_output(["git", "show", "2c1977c:main.py"])
            exec(compile(source, module.__file__, "exec"), module.__dict__)
            gui.main_module = module
        from unittest import mock
        preference = mock.patch.object(gui.main_module, "system_animations_enabled", return_value=False, create=True)
        preference.start()
        case = gui.GuiRegressionTestCase(methodName="runTest")
        load = case._load_config
        case._load_config = lambda: dict(load(), ui_motion="on")
        case.setUp()
        app = case.app
        intervals = []
        actions = []
        action_cpu = []
        tick_wall = []
        tick_cpu = []
        motion = getattr(app, "_motion", None)
        if motion:
            tick = motion._tick
            def measured_tick():
                wall, cpu = time.perf_counter(), time.thread_time()
                tick()
                tick_wall.append((time.perf_counter() - wall) * 1000)
                tick_cpu.append((time.thread_time() - cpu) * 1000)
            motion._tick = measured_tick
        previous = time.perf_counter()
        pages = ("startup", "settings", "power")

        def sample():
            nonlocal previous
            now = time.perf_counter()
            intervals.append((now - previous) * 1000)
            previous = now
            app.after(10, sample)

        def act(index=0):
            start = time.perf_counter()
            cpu = time.thread_time()
            app._show_page(pages[index % 3])
            button = {"power": app._check_btn, "startup": app._startup_add_toggle,
                      "settings": app._startup_self_btn}[pages[index % 3]]
            button._on_enter() if index % 2 else button._on_leave()
            if index % 3 == 0:
                app._toggle_startup_add_form()
            actions.append((time.perf_counter() - start) * 1000)
            action_cpu.append((time.thread_time() - cpu) * 1000)
            if index < 35:
                app.after(args.action_interval_ms, lambda: act(index + 1))
            else:
                app.after(600, finish)

        def finish():
            motion = getattr(app, "_motion", None)
            values = sorted(intervals)
            result = {
                "source": "2c1977c" if args.baseline else "working-tree",
                "action_interval_ms": args.action_interval_ms,
                "motion_requested": True, "system_preference_mocked_on": False,
                "samples": len(values), "actions": len(actions),
                "interval_ms_median": round(statistics.median(values), 3),
                "interval_ms_p95": round(values[int((len(values) - 1) * .95)], 3),
                "interval_ms_max": round(max(values), 3),
                "action_wall_ms_max": round(max(actions), 3),
                "action_cpu_ms_max": round(max(action_cpu), 3),
                "tick_samples": len(tick_wall),
                "tick_wall_ms_max": round(max(tick_wall, default=0), 3),
                "tick_cpu_ms_max": round(max(tick_cpu, default=0), 3),
                "tick_wall_ms_p95": round(sorted(tick_wall)[int((len(tick_wall) - 1) * .95)], 3) if tick_wall else 0,
                "action_ms_p95": round(sorted(actions)[int((len(actions) - 1) * .95)], 3),
                "settled_animation_count": motion.active_count if motion else 0,
                "settled_animation_timer_count": int(motion.timer_id is not None) if motion else 0,
                "settled_total_tk_timers": len(app.tk.splitlist(app.tk.call("after", "info"))),
                "final_page": app._page,
            }
            Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
            print(json.dumps(result))
            app.quit()

        app.after(10, sample)
        app.after(100, act)
        try:
            app.mainloop()
        finally:
            case.tearDown()
            case.doCleanups()
            preference.stop()


if __name__ == "__main__":
    main()
