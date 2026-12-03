# Motion candidate packaging — 2026-12-03

The coordinator built a separate candidate without stopping or overwriting the running `dist/PC_System_Auto_Scripts.exe` (observed PID 29532).

## Initial build (superseded by the DPI repair below)

Reused `build.py::CMD`, changing only PyInstaller output/work/spec directories:

```powershell
py -3.12 -c "import build, subprocess, sys; cmd=list(build.CMD); cmd[cmd.index('--distpath')+1]=str(build.BUILD_DIR/'motion-preview'); cmd.extend(['--workpath',str(build.BUILD_DIR/'motion-work'),'--specpath',str(build.BUILD_DIR/'motion-spec')]); sys.exit(subprocess.call(cmd,cwd=build.BASE_DIR))"
```

Resolved targets were verified inside this checkout, without reparse points. Exit 0; PyInstaller reported completion in approximately 62 seconds. Local raw log: `shot/build-motion.log` (ignored build evidence).

Output: `build/motion-preview/PC_System_Auto_Scripts/PC_System_Auto_Scripts.exe`, together with its sibling `_internal` directory. Do not move the executable alone.

- Executable SHA-256: `1AB8106198F70783B020D7E2A499AE994B669FEF14BAB2221F5F877742DED953`
- `main.py` SHA-256: `F6E4F22047D2C096EB1252503D5496D2E7B4E60A62C7FE2B187F7739CA18C4D4`
- `ui_motion.py` SHA-256: `0EAC1344AF31355788AD769C25AAB93B194E3DDE2BAAE8C09128FCEDBB94BD4A`

## Runtime smoke check

Ran the executable with `--check-runtime`, a temporary `PC_AUTO_SCRIPTS_DATA_DIR`, and a hidden process window. Exit 0. This exercises imports, packaged Tcl initialization and character assets, without creating a GUI, activating the existing instance, enabling monitoring or changing Windows settings.

This is **not** a packaged GUI interaction test. GUI coverage comes from the source application's real Tk instances on a private desktop, with mocked system operations and inspected HWND screenshots. The running old executable and its configuration remain unchanged. A normal launch while that instance remains running will wake it due to the existing single-instance behavior; quit the old application before trying this separate candidate.

## Final repaired build and runtime check

Rebuilt the same independent output directory after the DPI fix, with resolved output/work/spec directories checked inside the checkout and not reparse points. The original running `dist` executable was never replaced. The same build command exited 0; PyInstaller finished in approximately 29 seconds. Raw log: `shot/build-motion-v2.log`.

- Final executable SHA-256: `D13C4CE3EC7E7F27F1F1D8C4D95FB6846D9884F338DFF611D0DE18F1A4968414`.
- Final main.py SHA-256: `F6DF62600FA167AB1BFA254A89F690873077A55F11C2B48A5474434CB96FD906`.
- ui_motion.py remains `0EAC1344AF31355788AD769C25AAB93B194E3DDE2BAAE8C09128FCEDBB94BD4A`.

An initial PowerShell `Start-Process -Wait` wrapper did not return, despite no new app process remaining visible in the process inventory. The coordinator stopped only that uniquely identified, task-owned waiting PowerShell process; the cause of the wrapper stall was not established. No OS protection/settings were changed. A direct Python `subprocess.run([exe, '--check-runtime'], timeout=60, creationflags=CREATE_NO_WINDOW)` with temporary data then returned **exit 0**. This is the recorded final runtime result, rather than treating the stalled wrapper as successful.

The final artifact passed its import/Tcl/asset smoke check and corresponds to the independently accepted source. Full packaged GUI/real system mutation testing remains outside this task. Retain the sibling `_internal` folder when copying or launching the candidate.
