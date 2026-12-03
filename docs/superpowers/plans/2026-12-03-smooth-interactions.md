# Smooth Desktop Interactions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking. The root coordinates; the assigned implementer owns implementation, followed by a fresh independent reviewer. The user has delegated details and requested direct execution, so no further design approval gate is needed.

**Goal:** Add polished, interruptible desktop motion without altering system-management behavior.

**Architecture:** Keep the existing CustomTkinter UI. A small shared Tk animation scheduler drives only active, short transitions; main.py wires navigation, page entry, buttons, form expansion and status feedback. A three-state app preference (on/off/system) selects motion independently or follows Windows. The user explicitly requested app-only enabled motion after being told Windows has animations disabled; default is on, without changing Windows.

**Tech Stack:** Python 3.12, CustomTkinter 5.2.2, Tk, existing Pillow; no new dependencies.

**Spec:** `design-system/pc-system-auto-scripts/MASTER.md`

## Global Constraints

- Preserve current geometry, themes, keyboard access, business behavior and runtime data.
- Use current checkout; baseline main at `2c1977c`, initially clean. No commits or push requested.
- All automated GUI interaction uses the private test desktop and mocked system operations.
- No broad refactoring, persistent decorative loops, per-frame image rendering or framework migration.
- Root owns the design and plan; implementer owns `main.py`, new `ui_motion.py`, affected tests and a focused measurement/preview tool if needed. Do not change `power_manager.py` or `startup_manager.py`.
- Test baseline: `py -3.12 tests/run_tests.py`: 138 tests, PASS, 28.842 s on 2026-12-03.

## Review Focus

1. Rapid A/B/C navigation ends on C with one visible page and no stale transition.
2. Theme changes during hover/press/transition leave only the new palette.
3. Collapsing while focus is in the form moves focus to its toggle and releases table space.
4. Disabling motion or hiding/destroying the root cancels pending work and settles layout.
5. Buttons preserve disabled behavior, keyboard invocation and visible focus; no delayed business operation.

## Task 1: Motion lifecycle and preferences

Files: `ui_motion.py`, `main.py` configuration/settings/lifecycle, `tests/test_motion.py`, relevant config tests.

- [x] Record pre-change navigation/hover workload timings with an actual Tk event loop, mocked system functions and isolated config. Retain measurement instructions and raw summary.
- [x] Add failing unit tests for a keyed scheduler's replace/cancel/final state behavior, monotonic elapsed time, no active timers after completion, and immediate completion when motion is disabled.
- [x] Implement a compact scheduler using Tk `after`/`after_cancel`; expose an explicit cancel/finish operation. Read `SPI_GETCLIENTAREAANIMATION` without changing system settings.
- [x] Add the persisted default-on `ui_motion` setting (`on`, `off`, `system`), normalized through existing config handling, and the “界面动效” dropdown (开启 / 关闭 / 跟随系统). Disabling motion finishes active transitions immediately. This supersedes the earlier unpublished boolean draft; do not add compatibility code for that draft.
- [x] Verify focused unit/config tests. Record red/green results; do not weaken existing assertions to hide regressions.

## Task 2: Integrated interaction choreography

Files: `main.py` shared button factory, shell/navigation, page presentation, form and status handling; GUI tests.

- [x] Add failing tests for the five review-focus cases and native hidden/destroyed widget cleanup.
- [x] Add the thin sliding navigation indicator and short page entry using the shared scheduler. Selected page and command semantics update immediately; old page is not interactive under the new one.
- [x] Add hover/press color transitions without shifting hit targets, preserving current Return/Space bindings and focus borders.
- [x] Animate the form container's expand/collapse and settle exact final geometry; support rapid reversal and focus return.
- [x] Give state feedback a finite color transition while retaining message visibility/details, semantic colors and the existing timeout.
- [x] Keep all theme/lifecycle transitions coherent and idle after completion. Run focused GUI tests and the complete suite.

## Task 3: Evidence and independent acceptance

Files: a focused tool under `tools/` if needed; `docs/validation/2026-12-03-motion.md` and small preview assets.

- [x] Measure the same representative workload before/after: event-loop response intervals (including p95), settled idle timer count, rapid navigation and mouse-state changes. Report actual numbers, not guaranteed FPS.
- [x] Capture actual Tk rendering with mocked OS operations; inspect all three pages, two main themes and minimum size, including relevant empty/loading/error/disabled/hover/focus states.
- [x] Run `py -3.12 tests/run_tests.py`, `py -3.12 -m compileall -q main.py ui_motion.py`, and `git diff --check`.
- [x] Hand the exact candidate diff plus all new files to a fresh read-only reviewer. Deliver only after independent PASS; at most three rounds.
- [x] Root may then rebuild with the existing build.py after checking cleanup scope and runtime-data preservation, and validate the packaged candidate without enabling monitoring or changing OS state. Report packaged validation limits honestly.
