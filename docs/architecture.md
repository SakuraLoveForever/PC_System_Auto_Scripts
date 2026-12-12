# Desktop application architecture

## Dependency direction

`main` assembles the application and the Windows process lifetime. `application.App`
combines the focused power, startup, dialog and tray controllers with `DesktopView`.
Controllers call the existing system services; views render state and forward user
intent. Lower modules never import `application` or `main`.

The existing Windows integrations remain authoritative. There is no second power
policy implementation, persistence format, plugin framework or alternate UI stack.
The refactor introduces no runtime dependency.

## Ownership and thread boundary

- `App` initializes the per-window state, owns the configuration, closing flag and
  `_ui_queue`, and schedules its drain on the Tk thread.
- `PowerController` owns the meaning and transitions of the power-operation flags,
  cached plans, selected target and monitor state.
- `StartupController` owns list snapshots, filtering/sorting choices, selected
  identities, backup availability and serialized startup operations.
- `AppDialogs` owns modal presentation/workflows; `TrayController` owns Explorer
  registration, tray menus and icon rendering.
- `desktop_ui` owns widgets, geometry, theme application, keyboard affordances and
  animation. It uses the controller methods already assembled into `App`; it does
  not import controllers or services.

The small controller classes intentionally share this one application state. They
are not independent applications or reusable service objects. Keep shared fields
initialized in `App`, keep operation transitions within their owner, and do not
add more inheritance layers for unrelated features. New reusable transformations
belong in pure functions; external operations belong in explicit service modules.

Worker threads never invoke Tk. They enqueue callbacks through `_post_ui`; the
main thread checks closing/revision state before rendering. This also applies to
the IPC wake-up listener, which previously scheduled Tk directly from its worker.
The existing monitor revision and startup busy guards retain their semantics.

## Testable data and platform modules

`view_models` accepts snapshots and filter arguments and returns choices/rows.
It needs neither Tk nor Windows reads. Target labels map back to full GUIDs;
same-name plans with identical short GUID prefixes remain distinct. Search and
source filters intersect; sorting remains stable and Chinese-aware.

`config_store` imports no Tk and retains the prior portable/profile resolution,
legacy normalization, corrupt-file quarantine and atomic replacement. Its functions
are independently tested with temporary directories. `windows_runtime` owns DPI,
mutex and IPC APIs, independently from the window and tray implementation.

## Verification and safe development

```powershell
py -3.12 -m unittest tests.test_config tests.test_architecture -v
py -3.12 tests/run_tests.py
py -3.12 main.py --check-runtime
```

Real-Tk tests attach their thread to an inactive private desktop and patch each
actual controller's system-call boundary. The capture tool uses sample snapshots
and temporary data. Neither facility should alter the user's power plan, startup
entries, configuration or live tray icon. Historical motion baselines patch their
own monolithic module rather than the current controllers.

This source upgrade does not replace `dist`, stop the existing process, change
Windows preferences or write the startup registry. A packaged candidate must be
staged separately and pass `build.finalize_executable` before delivery; a source
runtime check alone is not proof of Explorer tray registration.
