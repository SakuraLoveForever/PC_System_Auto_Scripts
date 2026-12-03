# Independent motion acceptance

## Round 1 — FAIL

Fresh read-only reviewer `review_motion_v1`, baseline `2c1977c91acc01655a1d9263e095409b060c077e`.

Candidate main.py SHA-256 `F6E4F22047D2C096EB1252503D5496D2E7B4E60A62C7FE2B187F7739CA18C4D4`; ui_motion.py SHA-256 `0EAC1344AF31355788AD769C25AAB93B194E3DDE2BAAE8C09128FCEDBB94BD4A`.

Confirmed defect at candidate main.py:938 (and related page motion at :933): inherited Tk `place_configure` bypasses CustomTkinter's logical-coordinate scaling and geometry cache. At 150%/200%, the settings navigation indicator uses unscaled x=171 instead of expected x=258/x=342, visibly pointing at the wrong tab. At 100%, expected and actual x=171 agree.

Independent reproduction used private-desktop real Tk, mocked system operations, `ui_motion='on'`, `ctk.set_widget_scaling(scale)` and `ctk.set_window_scaling(scale)`, a 510x270 window, three pages at each of 100%/150%/200%, waiting for completion. No Tk callback exceptions occurred. Rework requested: use the CTk positioning/scaling path, preserve its geometry cache, and add multi-DPI plus live-rescaling regression tests.

Independent commands:

- `py -3.12 tests/run_tests.py`: 156 tests, 186.894s, OK, exit 0.
- `py -3.12 -m compileall -q main.py ui_motion.py tools/capture_ui.py tools/measure_motion.py tests/test_motion.py`: exit 0.
- `git diff --check`: exit 0.

The full suite did not cover the reproduced DPI defect. Existing original GUI assertions were preserved with explicit motion-off fixtures; new motion tests ran. The reviewer did not edit any implementation, tests, configuration or system state. Running old executable PID 29532 remained untouched.

Viewed static screenshots were clear. `rem-motion-01.png` has old text/indicator remnants; whether these are capture composition artifacts or real transient drawing remains unproven. Not counted as a second confirmed code defect. Reviewer did not repeat performance measurements or packaging. Timing evidence does not establish comprehensive speed improvement or the cause of every long gap.

Round 1 was returned to the original implementer for focused repair. The earlier built executable is superseded by that repair and must be rebuilt before delivery.

## Coordinator visible-window check (round-1 rendering)

Launched a separate source-app fixture on the visible desktop using the existing GUI test mocks, temporary data, `ui_motion='on'`, theme Rem and title `PC Motion Visual Check - Mock Data`. No single-instance IPC, real monitor, tray, registry mutation or config save was used. Via the Computer Use plugin, observed the power page, clicked the startup tab, expanded the add form and collapsed it via a temporary fixture shortcut. Captured visible-window states were clean, with no duplicated labels in the settled form, and input focus appeared in the name entry after expansion. The mock window was closed after checking; the real running program was not touched.

The plugin's coordinate call using its returned screenshot ID failed once with `unknown screenshotId screenshot-0`; it was re-observed before using the supported coordinate call without that optional ID. No unverified retry was made against stale state. These snapshots check visible end states, not every transient animation frame, so they do not prove the cause of the private-desktop GIF artifact or establish smooth frame cadence.

## Repaired candidate visible-window check (200% scaling)

After the two CTk positioning fixes, the coordinator launched another mock-only source fixture with both widget/window scaling explicitly set to 2.0, logical size 510x270, System theme and app-only motion enabled. The source SHA-256 was `F6DF62600FA167AB1BFA254A89F690873077A55F11C2B48A5474434CB96FD906`. Computer Use captured the visible window after navigating to settings. The single indicator was correctly centered under settings (approximately x=343 in the screenshot including the 1-pixel window frame, width=96); no lingering line under startup was visible. The right card edge was also clean, unlike the inactive-desktop capture artifacts. The fixture was closed afterward.

This directly supports a clean, correctly positioned 200% visible-desktop final state. It does not measure every intermediate frame or prove the root cause of every inactive-desktop snapshot artifact. No redraw workaround was added based only on those captures, and no Windows animation setting or actual application configuration was changed.

## Round 2 — PASS

Fresh read-only reviewer `review_motion_v2`. All seven source/test/tool hashes matched the frozen repaired candidate and were rechecked without drift. Main SHA-256: `F6DF62600FA167AB1BFA254A89F690873077A55F11C2B48A5474434CB96FD906`. The reviewer inspected the complete diff and new files, not only the two-line repair.

Independent verification:

- `py -3.12 -m unittest tests.test_motion tests.test_gui_regressions tests.test_config -v`: **67 tests, 66.476s, OK, exit 0**.
- Expanded `compileall` and `git diff --check`: exit 0.
- Independent inline real-Tk probe, private desktop and mocked OS operations: exit 0, zero callback exceptions. Three pages at 100%/150%/200% entered at 12/18/24 physical pixels and finished at x=0 filling the host. The settings indicator settled at x=171/257/342; the one-pixel difference from the 150% grid-derived center is ordinary independent rounding, not the prior wrong-tab defect.
- Mid-transition live rescaling 150%→200%→100% preserved logical x=4 as physical 6→8→4, updated the marker cache and settled correctly. Native Tk y=52.5 independently rounds to 53, validating the new test expectation.
- Seven themes, hidden root and destruction passed. Hidden/destroyed cases left zero animation tasks and timers.

The reviewer found no blocking defect and closed the round-1 DPI finding. This round independently ran the relevant 67 tests rather than repeating all business tests; the implementer ran the repaired full suite with **158/158 PASS**, and round 1 independently ran the prior 156-test full suite. No production/test changes were made after this PASS.

Limits retained: no claim of universal performance improvement, guaranteed 60fps or every transient frame being artifact-free. The reviewer did not repeat measurements or package checks. The coordinator separately rebuilt the exact repaired source and obtained a successful direct `--check-runtime` exit 0; see `2026-12-03-packaging.md`. The old executable remained running and unchanged.
